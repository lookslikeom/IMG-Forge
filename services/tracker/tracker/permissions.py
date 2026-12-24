# Checks a caller’s platform role, active project roles and task assignment before allowing an operation.

from tracker.models import ProjectMembership, Task


def get_project_roles(member_id, project):
    return set(
        ProjectMembership.objects.filter(
            project=project,
            member_id=member_id,
            active=True,
        ).values_list("role", flat=True)
    )


def can_view_project(claims, project):
    if "mcp_scopes" in claims:
        return can_manage_tasks(claims, project)
    if "ADMIN" in claims["platform_roles"]:
        return True
    return bool(get_project_roles(claims["sub"], project))


def can_manage_tasks(claims, project):
    if "ADMIN" in claims["platform_roles"]:
        return True
    return ProjectMembership.Role.MENTOR in get_project_roles(claims["sub"], project)


def can_change_task_state(claims, task, state):
    if "ADMIN" in claims["platform_roles"]:
        return True

    # A mentor may move any task in the project. A developer must be the assignee.
    roles = get_project_roles(claims["sub"], task.project)
    if ProjectMembership.Role.MENTOR in roles:
        return True

    # Reserve approval and cancellation for mentors and admins.
    return (
        ProjectMembership.Role.DEVELOPER in roles
        and str(task.assignee_id) == claims["sub"]
        and state not in (Task.State.DONE, Task.State.CANCELLED)
    )
