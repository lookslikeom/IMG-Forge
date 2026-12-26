# Reads and changes tasks for both HTTP and gRPC callers, enforcing permissions, workflow rules and version checks.

from datetime import date
from uuid import UUID, uuid4

from django.db import transaction
from django.db.models import Max, Q

from forge.identity.v1.identity_pb2 import MEMBER_STATUS_ACTIVE
from tracker.membership_service import MembershipError, lookup_member_cards
from tracker.models import Comment, Handoff, InboxNotice, Label, Project, ProjectMembership, Task
from tracker.task_events import record_activity
from tracker.permissions import can_change_task_state, can_manage_tasks, can_view_project, get_project_roles


class TaskError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


# Each state lists the allowed next steps. Done and Cancelled end the workflow.
STATE_TRANSITIONS = {
    Task.State.BACKLOG: {Task.State.TODO, Task.State.CANCELLED},
    Task.State.TODO: {Task.State.IN_PROGRESS, Task.State.CANCELLED},
    Task.State.IN_PROGRESS: {Task.State.IN_REVIEW, Task.State.BLOCKED, Task.State.CANCELLED},
    Task.State.BLOCKED: {Task.State.IN_PROGRESS, Task.State.CANCELLED},
    Task.State.IN_REVIEW: {Task.State.IN_PROGRESS, Task.State.DONE, Task.State.CANCELLED},
    Task.State.DONE: set(),
    Task.State.CANCELLED: set(),
}


def _require_editable(task):
    # Check the stored state while holding the row lock, before any writes or notifications.
    if task.state in (Task.State.DONE, Task.State.CANCELLED):
        raise TaskError("FAILED_PRECONDITION", f"Cannot edit a {task.state} task.")


def _parse_due_date(value):
    try:
        parsed_date = date.fromisoformat(value)
        if parsed_date.isoformat() != value:
            raise ValueError
        return parsed_date
    except (TypeError, ValueError) as error:
        raise TaskError("INVALID_ARGUMENT", "due_date must be a valid YYYY-MM-DD date.") from error


def _get_project(project_key=None, project_id=None, *, lock=False):
    projects = Project.objects.select_for_update() if lock else Project.objects
    try:
        if project_id is not None:
            return projects.get(id=UUID(str(project_id)))
        if project_key:
            return projects.get(key=project_key)
    except Project.DoesNotExist as error:
        raise TaskError("NOT_FOUND", "Project not found") from error
    except ValueError as error:
        raise TaskError("INVALID_ARGUMENT", "Invalid project UUID.") from error
    raise TaskError("INVALID_ARGUMENT", "A project ID or key is required.")


def _require_project_access(claims, project):
    if not can_view_project(claims, project):
        raise TaskError("PERMISSION_DENIED", "Active project membership or Admin access is required.")


def get_task(claims, task_key=None, task_id=None, *, lock=False):
    tasks = Task.objects.select_related("project")
    if lock:
        tasks = tasks.select_for_update(of=("self",))
    try:
        if task_id is not None:
            task = tasks.get(id=UUID(str(task_id)))
        elif task_key:
            # Split at the last dash so project keys can contain dashes.
            project_key, number = task_key.rsplit("-", 1)
            if not project_key or not number.isdecimal() or not 1 <= int(number) <= 2147483647:
                raise ValueError
            task = tasks.get(project__key=project_key, number=int(number))
        else:
            raise TaskError("INVALID_ARGUMENT", "A task ID or key is required.")
    except Task.DoesNotExist as error:
        raise TaskError("NOT_FOUND", "Task not found") from error
    except ValueError as error:
        raise TaskError("INVALID_ARGUMENT", "Invalid task ID or key.") from error

    _require_project_access(claims, task.project)
    return task


def manageable_projects(claims):
    if "ADMIN" in claims["platform_roles"]:
        return Project.objects.all()
    roles = ProjectMembership.objects.filter(
        member_id=claims["sub"], active=True, role=ProjectMembership.Role.MENTOR
    )
    return Project.objects.filter(id__in=roles.values("project_id"))


def list_tasks(claims, project_key=None, project_id=None, state=None, *, mine=False,
               assignee_id=None, label_id=None, query=None, paged=False):
    if project_key is not None or project_id is not None:
        project = _get_project(project_key, project_id)
        _require_project_access(claims, project)
        tasks = Task.objects.filter(project=project)
    elif mine or query is not None:
        tasks = Task.objects.filter(project__in=manageable_projects(claims))
    else:
        raise TaskError("INVALID_ARGUMENT", "A project ID or key is required.")
    tasks = tasks.select_related("project").prefetch_related("labels").order_by("number")
    if state is not None:
        if state not in Task.State.values:
            raise TaskError("INVALID_ARGUMENT", "Unknown state.")
        tasks = tasks.filter(state=state)
    if mine:
        tasks = tasks.filter(assignee_id=claims["sub"])
    try:
        if assignee_id is not None:
            tasks = tasks.filter(assignee_id=UUID(assignee_id))
        if label_id is not None:
            tasks = tasks.filter(labels__id=UUID(label_id))
    except ValueError as error:
        raise TaskError("INVALID_ARGUMENT", "Invalid assignee or label UUID.") from error
    if query is not None:
        query = query.strip()
        if not query or len(query) > 200 or "\x00" in query:
            raise TaskError("INVALID_ARGUMENT", "Enter a search query of 1 to 200 characters.")
        matches = Q(title__icontains=query) | Q(description_md__icontains=query)
        key, _, number = query.rpartition("-")
        if key and number.isdecimal() and len(number) <= 10 and int(number) <= 2147483647:
            matches |= Q(project__key__iexact=key, number=int(number))
        tasks = tasks.filter(matches)
    return tasks if paged else list(tasks)


def _labels(project, ids):
    if not isinstance(ids, list) or len(ids) > 100 or not all(isinstance(value, str) for value in ids):
        raise TaskError("INVALID_ARGUMENT", "Provide a list of up to 100 label UUIDs.")
    try:
        wanted = {UUID(value) for value in ids}
    except ValueError as error:
        raise TaskError("INVALID_ARGUMENT", "Invalid label UUID.") from error
    labels = list(Label.objects.filter(project=project, id__in=wanted))
    if len(labels) != len(wanted):
        raise TaskError("INVALID_ARGUMENT", "All labels must belong to this project.")
    return labels


def _text(value, field, required=False):
    if not isinstance(value, str) or len(value) > 20000 or "\x00" in value or (required and not value.strip()):
        raise TaskError("INVALID_ARGUMENT", f"Invalid {field}.")
    return value


@transaction.atomic
def create_task(claims, payload, project_key=None, project_id=None):
    # Lock the project while allocating the next number so concurrent requests cannot pick the same number.
    project = _get_project(project_key, project_id, lock=True)
    if not can_manage_tasks(claims, project):
        raise TaskError("PERMISSION_DENIED", "Only a project Mentor or Admin may create tasks.")

    if not isinstance(payload, dict) or payload.keys() - {
        "title", "type", "due_date", "priority", "label_ids", "description_md", "acceptance_criteria_md"
    }:
        raise TaskError("INVALID_ARGUMENT", "Unexpected task fields.")
    raw_title = payload.get("title")
    title = raw_title.strip() if isinstance(raw_title, str) else ""
    max_length = Task._meta.get_field("title").max_length
    if not title or len(title) > max_length or "\x00" in title:
        raise TaskError("INVALID_ARGUMENT", f"title must be text with 1 to {max_length} characters.")

    task_type = payload.get("type")
    if task_type not in Task.Type.values:
        raise TaskError("INVALID_ARGUMENT", "type must be Feature, Bug, Chore, or Docs.")
    raw_due_date = payload.get("due_date")
    due_date = _parse_due_date(raw_due_date) if raw_due_date is not None else None
    priority = payload.get("priority", Task.Priority.MEDIUM)
    if priority not in Task.Priority.values:
        raise TaskError("INVALID_ARGUMENT", "Unknown priority.")
    labels = _labels(project, payload.get("label_ids", []))
    last_number = Task.objects.filter(project=project).aggregate(last=Max("number", default=0))["last"]
    task = Task.objects.create(
        project=project, number=last_number + 1, title=title, type=task_type, due_date=due_date,
        creator_id=claims["sub"], priority=priority,
        description_md=_text(payload.get("description_md", ""), "description"),
        acceptance_criteria_md=_text(payload.get("acceptance_criteria_md", ""), "acceptance criteria"),
    )
    task.labels.set(labels)
    record_activity(task, claims, "task.created", {"title": title})
    return task


def _validate_assignee(task, value, *, developer_only=False):
    if value is None:
        return None
    try:
        member_id = UUID(str(value))
    except ValueError as error:
        raise TaskError("INVALID_ARGUMENT", "assignee_id must be a valid member UUID or null.") from error
    # Check project membership locally before asking Identity whether the account is active.
    roles = get_project_roles(member_id, task.project)
    if developer_only and ProjectMembership.Role.DEVELOPER not in roles:
        raise TaskError("INVALID_ARGUMENT", "A handoff requires an active project Developer.")
    if not roles:
        raise TaskError("INVALID_ARGUMENT", "Assignee must be an active project member.")
    try:
        response = lookup_member_cards([member_id])
    except MembershipError as error:
        raise TaskError("UNAVAILABLE", "Identity lookup is temporarily unavailable.") from error
    card = next((card for card in response.cards if card.member_id == str(member_id)), None)
    if card is None or card.status != MEMBER_STATUS_ACTIVE:
        raise TaskError("INVALID_ARGUMENT", "Assignee must have an active Identity account.")
    return member_id


@transaction.atomic
def update_task(claims, payload, task_key=None, task_id=None, expected_version=None):
    # Hold the task row until the permission check and the write finish.
    task = get_task(claims, task_key, task_id, lock=True)
    if not isinstance(payload, dict) or not payload:
        raise TaskError("INVALID_ARGUMENT", "Send one of due_date, assignee_id, or state.")
    if payload.keys() - {"due_date", "assignee_id", "state", "priority", "label_ids", "handoff_note"}:
        raise TaskError("INVALID_ARGUMENT", "Send one of due_date, assignee_id, or state.")
    if payload.keys() != {"state"} and not can_manage_tasks(claims, task.project):
        raise TaskError("PERMISSION_DENIED", "Only a project Mentor or Admin may edit task details.")
    _require_editable(task)
    if expected_version is not None and expected_version != task.version:
        raise TaskError("ABORTED", "Task version has changed. Read it again before updating.")
    if "handoff_note" in payload and "assignee_id" not in payload:
        raise TaskError("INVALID_ARGUMENT", "A handoff needs an assignee.")
    # Every new assignment is a handoff, regardless of the caller's transport.
    if payload.get("assignee_id") is not None and "handoff_note" not in payload:
        raise TaskError("INVALID_ARGUMENT", "A handoff note is required.")
    if "handoff_note" in payload:
        note = _text(payload["handoff_note"], "handoff note", required=True)

    changes = {}
    if "state" in payload:
        value = payload["state"]
        if value not in Task.State.values:
            raise TaskError("INVALID_ARGUMENT", "Unknown state.")
        if not can_change_task_state(claims, task, value):
            raise TaskError("PERMISSION_DENIED", "You may not make this task state change.")
        if value != task.state and value not in STATE_TRANSITIONS.get(task.state, set()):
            raise TaskError("FAILED_PRECONDITION", f"Cannot move from {task.state} to {value}.")
        changes["state"] = value
    if "priority" in payload:
        if payload["priority"] not in Task.Priority.values:
            raise TaskError("INVALID_ARGUMENT", "Unknown priority.")
        changes["priority"] = payload["priority"]
    if "due_date" in payload:
        changes["due_date"] = _parse_due_date(payload["due_date"])
    if "assignee_id" in payload:
        changes["assignee_id"] = _validate_assignee(task, payload["assignee_id"], developer_only="handoff_note" in payload)
    if "handoff_note" in payload:
        if changes["assignee_id"] is None or changes["assignee_id"] == task.assignee_id:
            raise TaskError("FAILED_PRECONDITION", "Choose a new developer for the handoff.")

    # Validate the entire patch before changing any rows. One patch advances the version once.
    changed = {key: value for key, value in changes.items() if getattr(task, key) != value}
    details = {key: str(value) if value is not None else None for key, value in changed.items()}
    if "label_ids" in payload:
        labels = _labels(task.project, payload["label_ids"])
        if {label.id for label in labels} != set(task.labels.values_list("id", flat=True)):
            task.labels.set(labels)
            details["label_ids"] = [str(label.id) for label in labels]
    if not details:
        return task
    previous = task.assignee_id
    for field, value in changed.items():
        setattr(task, field, value)
    task.version += 1
    task.save(update_fields=[*changed, "version"])
    if "handoff_note" in payload:
        handoff = Handoff.objects.create(
            task=task, by_member_id=claims["sub"], from_member_id=previous,
            to_member_id=task.assignee_id, note=note,
        )
        InboxNotice.objects.create(member_id=task.assignee_id, handoff=handoff)
        task.handoff_id = str(handoff.id)
        record_activity(task, claims, "task.handed_off", {"handoff_id": task.handoff_id, "note": note})
    kind = {"In Review": "task.submitted_for_review", "Done": "task.approved"}.get(
        changed.get("state"), "task.updated"
    )
    record_activity(task, claims, kind, details)
    return task


@transaction.atomic
def add_comment(claims, task_key, body, visibility):
    task = get_task(claims, task_key=task_key, lock=True)
    if visibility not in ("public", "internal"):
        raise TaskError("INVALID_ARGUMENT", "Choose public or internal visibility.")
    if not can_manage_tasks(claims, task.project) and (
        visibility == "internal" or str(task.assignee_id) != claims["sub"]
    ):
        raise TaskError("PERMISSION_DENIED", "You cannot comment on this task.")
    _require_editable(task)
    comment = Comment.objects.create(
        task=task, author_id=claims["sub"], visibility=visibility,
        body_md=_text(body, "comment", required=True),
    )
    record_activity(task, claims, "comment.added", {"comment_id": str(comment.id), "visibility": visibility})
    return comment
