# Keep task history and outgoing events in the same transaction as the change.

import os
from uuid import uuid4

from forge.events.v1.events_pb2 import EventEnvelope, TaskEvent
from tracker.models import OutboxEvent, TimelineEntry


def task_url(task):
    base = os.environ.get("FORGE_PUBLIC_URL", "http://127.0.0.1:3000").rstrip("/")
    return f"{base}/tasks/{task.project.key}-{task.number}"


def record_activity(task, claims, kind, details):
    correlation_id = claims.get("correlation_id") or str(uuid4())
    entry = TimelineEntry.objects.create(
        task=task, actor_id=claims["sub"], kind=kind, details=details,
        source_url=task_url(task), correlation_id=correlation_id,
    )
    # Only publish the event types that have consumers in the shared contract.
    if kind not in ("task.created", "task.handed_off", "task.submitted_for_review", "task.approved"):
        return
    payload = TaskEvent(
        task_id=str(task.id), project_id=str(task.project_id),
        key=f"{task.project.key}-{task.number}", actor_id=claims["sub"],
    )
    if kind == "task.handed_off":
        payload.assignee_id = str(task.assignee_id)
        payload.handoff_id = details["handoff_id"]
    if kind == "task.submitted_for_review":
        payload.review_submission_id = str(entry.id)
    event = EventEnvelope(
        event_id=str(uuid4()), event_type=kind, schema_version=1,
        subject_id=str(task.id), correlation_id=correlation_id,
    )
    event.occurred_at.FromDatetime(entry.occurred_at)
    event.payload.Pack(payload)
    OutboxEvent.objects.create(event_id=event.event_id, event_type=kind, envelope=event.SerializeToString())
