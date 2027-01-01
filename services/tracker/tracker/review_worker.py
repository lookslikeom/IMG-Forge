"""Reconcile Forge's review intent with the linked GitHub pull request."""

import os
from uuid import UUID

from forge.events.v1.events_pb2 import EventEnvelope, TaskEvent
from tracker.github_app import GithubAppClient
from tracker.models import ProcessedEvent, Task


REVIEW_QUEUE = "forge.tracker.review"
REVIEW_EVENT_TYPES = ("task.submitted_for_review", "task.pull_request_changed", "task.approved")


def decode_review_event(body, routing_key):
    envelope = EventEnvelope.FromString(body)
    task = TaskEvent()
    if (envelope.event_type not in REVIEW_EVENT_TYPES or envelope.event_type != routing_key
            or envelope.schema_version != 1 or not envelope.payload.Unpack(task)
            or envelope.subject_id != task.task_id):
        raise ValueError("Invalid review event envelope.")
    return UUID(envelope.event_id), envelope.event_type, UUID(task.task_id), UUID(task.project_id)


def process_review_event(event_id, event_type, task_id, project_id, client_factory=None):
    if ProcessedEvent.objects.filter(event_id=event_id).exists():
        return "duplicate"
    if event_type == "task.approved":
        # Human approval in Tracker is already authoritative. An advisory bot
        # must not submit an APPROVE review or merge. GitHub approval stays human.
        outcome = "approval not enabled"
    elif event_type in ("task.submitted_for_review", "task.pull_request_changed"):
        # Read the current persisted state rather than trusting an old event snapshot.
        task = Task.objects.select_related("project", "pull_request").filter(
            id=task_id, project_id=project_id,
        ).first()
        if task is None or task.state != Task.State.IN_REVIEW:
            outcome = "task not in review"
        else:
            link = getattr(task, "pull_request", None)
            if link is None:
                outcome = "waiting for PR"
            elif link.state in ("closed", "merged"):
                outcome = "PR closed"
            elif link.repo.lower() != (task.project.github_repo or "").lower():
                outcome = "repository no longer associated"
            else:
                # Don't hold a database transaction open during a remote API call.
                client = (client_factory or GithubAppClient.from_environment)()
                outcome = client.mark_ready(link.repo, link.number, link.head_sha)
                # Normal draft -> ready triggers CI automatically. If a ready PR
                # finished CI before submission, optionally dispatch the trusted
                # review workflow for that existing CI attempt. It deduplicates.
                if outcome == "already ready" and os.environ.get("FORGE_REVIEW_DISPATCH_READY") == "1":
                    outcome = client.dispatch_ready_review(link.repo, link.number, link.head_sha)
    else:
        raise ValueError("Unsupported review event.")

    # Store the marker only after the operation completes. If the worker crashes
    # after GitHub succeeds, a retry reads the live draft status before mutating.
    ProcessedEvent.objects.get_or_create(event_id=event_id)
    return outcome
