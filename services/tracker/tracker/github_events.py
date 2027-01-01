"""Apply authenticated GitHub PR events inside Tracker's own database."""

import re
from uuid import UUID, uuid4

from django.db import transaction
from django.utils.dateparse import parse_datetime

from forge.events.v1.events_pb2 import EventEnvelope, GithubPullRequestEvent, TaskEvent
from tracker.github_links import extract_task_key, find_project_by_repository
from tracker.github_results import reconcile_pending_results
from tracker.models import OutboxEvent, ProcessedEvent, PullRequestLink, Task


def decode_github_pull_request(body):
    envelope = EventEnvelope.FromString(body)
    event = GithubPullRequestEvent()
    if envelope.event_type != "github.pull_request" or envelope.schema_version != 1:
        raise ValueError("Expected a version 1 github.pull_request event.")
    if not envelope.payload.Unpack(event):
        raise ValueError("Expected GitHub pull request metadata.")
    updated_at = parse_datetime(event.updated_at)
    if not (
        re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", event.repo)
        and len(event.repo) <= 255
        and 0 < event.pr_number <= 2147483647
        and re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", event.head_sha)
        and event.url.lower() == f"https://github.com/{event.repo}/pull/{event.pr_number}".lower()
        and event.state in ("draft", "open", "closed", "merged")
        and updated_at is not None and updated_at.utcoffset() is not None
        and envelope.subject_id == f"{event.repo}#{event.pr_number}"
    ):
        raise ValueError("Invalid GitHub pull request metadata.")
    return UUID(envelope.event_id), event, updated_at


@transaction.atomic
def apply_github_pull_request(delivery_id, event, updated_at):
    # A committed marker makes retries harmless; any database failure rolls it back.
    _, created = ProcessedEvent.objects.get_or_create(event_id=delivery_id)
    if not created:
        return "duplicate"

    project = find_project_by_repository(event.repo)
    if project is None:
        return "unknown repository"

    repo = project.github_repo.lower()
    existing = PullRequestLink.objects.filter(repo__iexact=repo, number=event.pr_number).first()
    key = extract_task_key(event.title, event.branch, project.key)
    if not key:
        return "missing or ambiguous task key"

    task_number = int(key.rsplit("-", 1)[1])
    if task_number > 2147483647:
        return "unknown task"
    task = Task.objects.select_for_update().filter(project=project, number=task_number).first()
    if task is None:
        return "unknown task"

    # An existing PR must not silently change its associated task, and a task
    # may only have one PR under our current model.
    if existing is not None and existing.task_id != task.id:
        return "conflicting PR link"
    link = PullRequestLink.objects.select_for_update().filter(task=task).first()
    if link is not None and (link.repo.lower() != repo or link.number != event.pr_number):
        return "task already linked"
    # Distinct deliveries can arrive out of order; don't overwrite newer data.
    if link is not None and link.github_updated_at and updated_at < link.github_updated_at:
        return "stale delivery"

    values = {
        "repo": repo, "number": event.pr_number, "url": event.url,
        "head_sha": event.head_sha, "state": event.state,
        "github_updated_at": updated_at,
    }
    saved_link, _ = PullRequestLink.objects.update_or_create(task=task, defaults=values)
    reconcile_pending_results(saved_link)
    # This second trigger handles a PR arriving after the task entered In Review.
    # Commit the notification alongside the link and delivery marker.
    payload = TaskEvent(
        task_id=str(task.id), project_id=str(task.project_id),
        key=f"{project.key}-{task.number}",
    )
    notification = EventEnvelope(
        event_id=str(uuid4()), event_type="task.pull_request_changed", schema_version=1,
        subject_id=str(task.id), correlation_id=str(delivery_id),
    )
    notification.occurred_at.GetCurrentTime()
    notification.payload.Pack(payload)
    OutboxEvent.objects.create(
        event_id=notification.event_id, event_type=notification.event_type,
        envelope=notification.SerializeToString(),
    )
    return "updated" if link is not None else "linked"
