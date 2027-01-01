# Authenticates incoming Tracker RPCs and converts between Protobuf messages and shared task operations.

import json
from functools import wraps
from uuid import UUID

import grpc
from django.db import close_old_connections

from forge.tracker.v1 import tracker_pb2, tracker_pb2_grpc
from tracker.authentication import authenticate_bearer
from tracker.jwt_verifier import SigningKeysUnavailable, TokenVerificationError
from tracker.member_events import save_if_newer
from tracker.membership_service import MembershipError, lookup_member_cards
from tracker.models import MemberCache, PullRequestLink
from tracker.permissions import can_manage_tasks
from tracker.review_input import get_review_input
from tracker.task_events import task_url
from tracker.task_service import (
    TaskError, add_comment, create_task, get_task, list_tasks, manageable_projects, update_task,
)


def authenticated_rpc(method):
    @wraps(method)
    def handle(self, request, context):
        close_old_connections()
        try:
            # Accept exactly one authorization value from the caller’s gRPC metadata.
            headers = [value for key, value in context.invocation_metadata() if key == "authorization"]
            if len(headers) != 1:
                context.abort(grpc.StatusCode.UNAUTHENTICATED, "A Bearer access token is required.")
            claims = authenticate_bearer(headers[0])
            # A scoped credential can only exercise the requested tool permissions.
            if "mcp_scopes" in claims:
                if not manageable_projects(claims).exists() and "ADMIN" not in claims["platform_roles"]:
                    context.abort(grpc.StatusCode.PERMISSION_DENIED, "MCP access requires a Mentor or Admin.")
                required = "tasks:read" if method.__name__ in (
                    "GetTask", "ListTasks", "ListProjects", "SearchTasks"
                ) else "tasks:write"
                if required not in claims["mcp_scopes"]:
                    context.abort(grpc.StatusCode.PERMISSION_DENIED, f"Requires {required}.")
            claims["correlation_id"] = next(
                (value for key, value in context.invocation_metadata() if key == "x-correlation-id"), ""
            )[:128]
            return method(self, request, context, claims)
        except SigningKeysUnavailable:
            context.abort(grpc.StatusCode.UNAVAILABLE, "Identity verification is temporarily unavailable.")
        except TokenVerificationError:
            context.abort(grpc.StatusCode.UNAUTHENTICATED, "Invalid or expired access token.")
        except TaskError as error:
            context.abort(grpc.StatusCode[error.code], str(error))
        finally:
            close_old_connections()

    return handle


# Read the selected UUID or readable key from the Protobuf oneof group.
def _reference(request, group):
    field = request.WhichOneof(group)
    if field is None:
        raise TaskError("INVALID_ARGUMENT", f"A {group.replace('_ref', '')} ID or key is required.")
    return {field: getattr(request, field)}


def _optional(request, field):
    return getattr(request, field) if request.HasField(field) else None


# Convert a Django task into a Protobuf message and omit absent optional fields.
def _summary(task):
    result = tracker_pb2.TaskSummary(
        task_id=str(task.id), key=f"{task.project.key}-{task.number}", title=task.title,
        state=task.state, priority=task.priority, type=task.type,
        version=task.version, number=task.number,
        label_ids=[str(label.id) for label in task.labels.all()],
    )
    if task.assignee_id is not None:
        result.assignee_id = str(task.assignee_id)
    if task.due_date is not None:
        result.due_date = task.due_date.isoformat()
    return result


def _comment(comment):
    return tracker_pb2.Comment(
        comment_id=str(comment.id), author_id=str(comment.author_id),
        body_md=comment.body_md, visibility=comment.visibility,
        created_at=comment.created_at.isoformat(), url=f"{task_url(comment.task)}#comment-{comment.id}",
    )


def _detail(task, claims):
    result = tracker_pb2.TaskDetail(
        task=_summary(task), project_id=str(task.project_id),
        description_md=task.description_md, acceptance_criteria_md=task.acceptance_criteria_md,
    )
    if task.creator_id:
        result.creator_id = str(task.creator_id)
    if task.assignee_id:
        # A cache miss can be filled through Identity. A cached name survives an outage.
        profile = MemberCache.objects.filter(member_id=task.assignee_id).first()
        if not profile:
            try:
                cards = lookup_member_cards([task.assignee_id]).cards
                if cards:
                    save_if_newer(cards[0])
                    profile = MemberCache.objects.get(member_id=task.assignee_id)
            except MembershipError:
                pass
        if profile:
            result.assignee_name = profile.display_name

    # Keep internal comments and their timeline entries private to mentors and admins.
    comments = task.comments.all()
    timeline = task.timeline.all()
    if not can_manage_tasks(claims, task.project):
        comments = comments.filter(visibility="public")
        timeline = timeline.exclude(kind="comment.added", details__visibility="internal")
    result.comments.extend(_comment(comment) for comment in comments)
    # Mark evidence against the current pull request SHA when reading, not when it arrives.
    pr = getattr(task, "pull_request", None)
    for entry in timeline:
        details = dict(entry.details)
        if entry.kind in ("github.ci_completed", "github.ai_review"):
            details["current_head"] = bool(
                pr and pr.repo.lower() == (task.project.github_repo or "").lower()
                and details.get("repo") == pr.repo.lower()
                and details.get("pr_number") == pr.number
                and details.get("head_sha") == pr.head_sha
            )
        result.timeline.add(
            entry_id=str(entry.id), actor_id=str(entry.actor_id) if entry.actor_id else "", kind=entry.kind,
            occurred_at=entry.occurred_at.isoformat(), source_url=entry.source_url,
            correlation_id=entry.correlation_id, details_json=json.dumps(details),
        )
    try:
        pr = task.pull_request
    except PullRequestLink.DoesNotExist:
        return result
    result.pull_request.CopyFrom(tracker_pb2.PullRequest(
        repo=pr.repo, number=pr.number, url=pr.url, head_sha=pr.head_sha, state=pr.state,
    ))
    return result


def _page(rows, request, response):
    # Use the last UUID as a cursor so adding a row cannot shift the next page.
    if request.HasField("cursor"):
        try:
            rows = rows.filter(id__gt=UUID(request.cursor))
        except ValueError as error:
            raise TaskError("INVALID_ARGUMENT", "Invalid cursor.") from error
    page = list(rows.order_by("id")[:51])
    if len(page) > 50:
        response.next_cursor = str(page[49].id)
    return page[:50]


# Each RPC translates its input into arguments for the shared task service.
class TrackerGrpcService(tracker_pb2_grpc.TrackerServiceServicer):
    # Deliberately not a user RPC: a workflow token can read only this narrow projection.
    def GetReviewInput(self, request, context):
        close_old_connections()
        try:
            values = [value for key, value in context.invocation_metadata() if key == "authorization"]
            authorization = values[0] if len(values) == 1 else ""
            return tracker_pb2.ReviewInput(**get_review_input(
                authorization, request.repo, request.pr_number, request.head_sha,
            ))
        except TaskError as error:
            context.abort(grpc.StatusCode[error.code], str(error))
        finally:
            close_old_connections()

    @authenticated_rpc
    def GetTask(self, request, context, claims):
        return _detail(get_task(claims, **_reference(request, "task_ref")), claims)

    @authenticated_rpc
    def ListProjects(self, request, context, claims):
        response = tracker_pb2.ListProjectsResponse()
        for project in _page(manageable_projects(claims), request, response):
            item = response.projects.add(key=project.key, name=project.name, project_id=str(project.id),
                                         status=project.status, description=project.description)
            if project.github_repo:
                item.github_repo = project.github_repo
            if project.lead_member_id:
                item.lead_member_id = str(project.lead_member_id)
        return response

    @authenticated_rpc
    def ListTasks(self, request, context, claims):
        project = _reference(request, "project_ref") if request.WhichOneof("project_ref") else {}
        tasks = list_tasks(
            claims, **project, state=_optional(request, "state"), mine=request.mine,
            assignee_id=_optional(request, "assignee_id"), label_id=_optional(request, "label_id"), paged=True,
        )
        response = tracker_pb2.ListTasksResponse()
        response.tasks.extend(_summary(task) for task in _page(tasks, request, response))
        return response

    @authenticated_rpc
    def SearchTasks(self, request, context, claims):
        tasks = list_tasks(claims, project_key=_optional(request, "project_key"), query=request.query, paged=True)
        response = tracker_pb2.SearchTasksResponse()
        for task in _page(tasks, request, response):
            response.matches.add(
                task_key=f"{task.project.key}-{task.number}", title=task.title,
                snippet=(task.description_md or task.title)[:160],
            )
        return response

    @authenticated_rpc
    def CreateTask(self, request, context, claims):
        payload = {"title": request.title, "type": request.type, "due_date": _optional(request, "due_date")}
        for field in ("description_md", "acceptance_criteria_md", "priority"):
            if request.HasField(field):
                payload[field] = getattr(request, field)
        payload["label_ids"] = list(request.label_ids)
        return _detail(create_task(claims, payload, **_reference(request, "project_ref")), claims)

    @authenticated_rpc
    def AddComment(self, request, context, claims):
        return _comment(add_comment(claims, request.task_key, request.body_md, request.visibility))

    @authenticated_rpc
    def Handoff(self, request, context, claims):
        task = update_task(
            claims, {"assignee_id": request.assignee_id, "handoff_note": request.note},
            task_key=request.task_key, expected_version=_optional(request, "expected_version"),
        )
        return tracker_pb2.TaskMutation(task=_detail(task, claims), handoff_id=task.handoff_id)

    @authenticated_rpc
    def UpdateTask(self, request, context, claims):
        field = request.WhichOneof("patch")
        if field is None:
            raise TaskError("INVALID_ARGUMENT", "A task update is required.")
        # Translate an explicit clear request into a null assignee for the shared service.
        if field == "clear_assignee":
            if not request.clear_assignee:
                raise TaskError("INVALID_ARGUMENT", "clear_assignee must be true.")
            payload = {"assignee_id": None}
        elif field == "changes":
            changes = request.changes
            payload = {
                key: getattr(changes, key) for key in ("state", "priority", "assignee_id", "handoff_note")
                if changes.HasField(key)
            }
            if changes.HasField("labels"):
                payload["label_ids"] = list(changes.labels.ids)
        else:
            payload = {field: getattr(request, field)}
        task = update_task(claims, payload, **_reference(request, "task_ref"),
                           expected_version=_optional(request, "expected_version"))
        result = tracker_pb2.TaskMutation(task=_detail(task, claims))
        if hasattr(task, "handoff_id"):
            result.handoff_id = task.handoff_id
        return result

    @authenticated_rpc
    def MoveTask(self, request, context, claims):
        task = update_task(claims, {"state": request.state}, **_reference(request, "task_ref"),
                           expected_version=_optional(request, "expected_version"))
        return _detail(task, claims)
