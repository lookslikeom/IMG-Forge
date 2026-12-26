# Handles Tracker’s HTTP task requests, calls the shared task service and returns JSON or an HTTP error.

import json

from django.http import JsonResponse
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from .authentication import require_authentication
from .task_service import TaskError, create_task, get_task, list_tasks, update_task


# Translate shared task errors into HTTP status codes for direct Django clients.
HTTP_STATUS = {
    "INVALID_ARGUMENT": 400,
    "PERMISSION_DENIED": 403,
    "NOT_FOUND": 404,
    "FAILED_PRECONDITION": 409,
    "ABORTED": 409,
    "UNAVAILABLE": 503,
}


# Keep the HTTP response shape consistent for task details and lists.
def _task_data(task):
    return {
        "task_key": f"{task.project.key}-{task.number}",
        "title": task.title,
        "number": task.number,
        "due_date": task.due_date,
        "state": task.state,
        "assignee_id": str(task.assignee_id) if task.assignee_id else None,
        "version": task.version,
    }


def _read_json(request):
    try:
        return json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise TaskError("INVALID_ARGUMENT", "Send a valid JSON body.") from error


def _error_response(error):
    return JsonResponse({"error": str(error)}, status=HTTP_STATUS[error.code])


@require_http_methods(["GET", "PATCH"])
@require_authentication
def task_detail(request, project_key, number):
    task_key = f"{project_key}-{number}"
    try:
        if request.method == "PATCH":
            payload = _read_json(request)
            if not isinstance(payload, dict) or payload.keys() not in (
                {"state"}, {"due_date"}, {"assignee_id"}, {"assignee_id", "handoff_note"},
            ):
                raise TaskError("INVALID_ARGUMENT", "Send state, due_date, assignee_id with handoff_note, or a null assignee_id.")
            task = update_task(request.auth_claims, payload, task_key=task_key)
        else:
            task = get_task(request.auth_claims, task_key=task_key)
    except TaskError as error:
        return _error_response(error)
    return JsonResponse(_task_data(task))


@require_http_methods(["GET", "POST"])
@require_authentication
def project_tasks(request, project_key):
    try:
        if request.method == "GET":
            tasks = list_tasks(request.auth_claims, project_key=project_key, state=request.GET.get("state"))
            return JsonResponse({"tasks": [_task_data(task) for task in tasks]})

        task = create_task(request.auth_claims, _read_json(request), project_key=project_key)
    except TaskError as error:
        return _error_response(error)

    # Point the caller to the newly created task using the Location header.
    response = JsonResponse(_task_data(task), status=201)
    response.headers["Location"] = reverse("task-detail", kwargs={
        "project_key": task.project.key,
        "number": task.number,
    })
    return response
