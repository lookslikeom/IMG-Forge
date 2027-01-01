"""Persist signed CI and advisory review evidence, without changing task state."""

import hashlib
import hmac
import os
import re
from uuid import UUID
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from forge.events.v1.events_pb2 import EventEnvelope, GithubReviewResultEvent
from tracker.models import PendingGithubResult, ProcessedEvent, Project, PullRequestLink, Task, TimelineEntry

RESULT_TYPE = "github.review_result"
CI_CONCLUSIONS = {"success", "failure", "cancelled", "skipped", "neutral", "timed_out",
                  "action_required", "stale", "startup_failure"}


def decode_github_result(body):
    envelope = EventEnvelope.FromString(body)
    event = GithubReviewResultEvent()
    if not (envelope.event_type == RESULT_TYPE and envelope.schema_version == 1
            and envelope.payload.Unpack(event)
            and re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", event.repo)
            and len(event.repo) <= 255 and event.pr_number <= 2147483647
            and re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", event.head_sha)
            and envelope.subject_id == f"{event.repo}#{event.pr_number}"
            and re.fullmatch(r"[1-9][0-9]{0,18}", event.external_id)
            and re.fullmatch(r"[1-9][0-9]{0,18}", event.ci_run_id)
            and 0 < event.run_attempt <= 2147483647):
        raise ValueError("Invalid GitHub result metadata.")
    if event.kind == "ci":
        expected = f"https://github.com/{event.repo}/actions/runs/{event.external_id}/attempts/{event.run_attempt}"
        valid = (event.conclusion in CI_CONCLUSIONS and not event.summary
                 and event.ci_run_id == event.external_id and not event.proof)
    elif event.kind == "review":
        expected = f"https://github.com/{event.repo}/pull/{event.pr_number}#pullrequestreview-{event.external_id}"
        valid = (event.pr_number > 0 and event.conclusion == "commented"
                 and 0 < len(event.summary) <= 12000 and "\x00" not in event.summary
                 and re.fullmatch(r"[0-9a-f]{64}", event.proof))
    else:
        raise ValueError("Unknown GitHub result kind.")
    if not valid or event.url.lower() != expected.lower():
        raise ValueError("Invalid GitHub result fields.")
    return UUID(envelope.event_id), event


def verify_review_proof(event):
    # GitHub authenticates the delivery; this second signature proves that the
    # review body came from Forge's trusted workflow, not merely any Actions bot.
    secret = os.environ.get("FORGE_REVIEW_TOKEN", "")
    repo = os.environ.get("FORGE_REVIEW_REPOSITORY", "").lower()
    if len(secret) < 32 or repo != event.repo.lower():
        return False
    message = "\n".join([repo, str(event.pr_number), event.head_sha,
                         event.ci_run_id, str(event.run_attempt), event.summary])
    expected = hmac.new(secret.encode(), message.encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, event.proof)


@transaction.atomic
def apply_github_result(delivery_id, event):
    _, created = ProcessedEvent.objects.get_or_create(event_id=delivery_id)
    if not created:
        return "duplicate"
    if event.kind == "review" and not verify_review_proof(event):
        return "untrusted review proof"

    # Match known repository + PR; when GitHub omits PRs, require a unique
    # current SHA. Never guess from the title, task key or a bare commit alone.
    links = PullRequestLink.objects.filter(
        repo__iexact=event.repo, task__project__github_repo__iexact=event.repo,
    )
    links = links.filter(number=event.pr_number) if event.pr_number else links.filter(head_sha=event.head_sha)
    candidates = list(links.values_list("task_id", flat=True)[:2])
    if len(candidates) != 1:
        if not Project.objects.filter(github_repo__iexact=event.repo).exists():
            return "unknown repository"
        # Keep known-project evidence durably until a link arrives. An exact
        # duplicate or a concurrent PR transaction is safe to replay.
        PendingGithubResult.objects.filter(created_at__lt=timezone.now() - timedelta(days=7)).delete()
        PendingGithubResult.objects.get_or_create(delivery_id=delivery_id, defaults={
            "repo": event.repo.lower(), "pr_number": event.pr_number, "head_sha": event.head_sha,
            "payload": event.SerializeToString(),
        })
        ProcessedEvent.objects.filter(event_id=delivery_id).delete()
        return "waiting for unique PR link"
    task = Task.objects.select_for_update().get(id=candidates[0])
    link = links.filter(task=task).first()
    if link is None:
        PendingGithubResult.objects.get_or_create(delivery_id=delivery_id, defaults={
            "repo": event.repo.lower(), "pr_number": event.pr_number, "head_sha": event.head_sha,
            "payload": event.SerializeToString(),
        })
        ProcessedEvent.objects.filter(event_id=delivery_id).delete()
        return "waiting for PR link"

    # Separate GitHub delivery IDs can describe the very same result; use
    # a second, stable logical identity. Evidence never changes task state.
    kind = "github.ci_completed" if event.kind == "ci" else "github.ai_review"
    identity = f"ci:{event.external_id}:{event.run_attempt}" if event.kind == "ci" else f"review:{event.external_id}"
    _, inserted = TimelineEntry.objects.get_or_create(
        task=task, kind=kind, correlation_id=identity,
        defaults={
            "actor_id": None, "source_url": event.url,
            "details": {"repo": event.repo.lower(), "pr_number": link.number,
                        "head_sha": event.head_sha, "conclusion": event.conclusion,
                        "summary": event.summary, "external_id": event.external_id,
                        "ci_run_id": event.ci_run_id, "run_attempt": event.run_attempt},
        },
    )
    PendingGithubResult.objects.filter(delivery_id=delivery_id).delete()
    return "recorded" if inserted else "duplicate result"


def reconcile_pending_results(link):
    # PR ingestion already holds the task row lock and its current link.
    pending = PendingGithubResult.objects.filter(
        repo=link.repo.lower(), created_at__gte=timezone.now() - timedelta(days=7),
    ).filter(
        Q(pr_number=link.number) | Q(pr_number=0, head_sha=link.head_sha)
    )
    for row in pending.order_by("created_at"):
        event = GithubReviewResultEvent.FromString(bytes(row.payload))
        outcome = apply_github_result(row.delivery_id, event)
        if outcome in ("duplicate", "untrusted review proof", "unknown repository"):
            row.delete()
