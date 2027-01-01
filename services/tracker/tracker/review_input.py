"""Read-only, repository-scoped authentication for the trusted review workflow."""

import hmac
import os
import re

from tracker.models import PullRequestLink, Task
from tracker.task_service import TaskError

REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
SHA = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")


def get_review_input(authorization, repo, pr_number, head_sha):
    # This credential is separate from user JWTs, PATs and the webhook secret.
    configured_repo = os.environ.get("FORGE_REVIEW_REPOSITORY", "").lower()
    secret = os.environ.get("FORGE_REVIEW_TOKEN", "")
    if not configured_repo or len(secret) < 32:
        raise TaskError("UNAVAILABLE", "Review input is not configured.")
    if not isinstance(authorization, str) or not hmac.compare_digest(
        authorization.encode("utf-8"), f"Bearer {secret}".encode("utf-8"),
    ):
        raise TaskError("UNAUTHENTICATED", "Invalid review credential.")
    if not REPO.fullmatch(repo) or not SHA.fullmatch(head_sha) or not 0 <= pr_number <= 2147483647:
        raise TaskError("INVALID_ARGUMENT", "Invalid review reference.")
    if repo.lower() != configured_repo:
        raise TaskError("PERMISSION_DENIED", "Review credential is scoped to another repository.")

    # Some workflow_run payloads have no PR number (notably forks). A SHA may
    # resolve to exactly one linked PR in the configured base repo, never two.
    links = PullRequestLink.objects.select_related("task__project").filter(
        repo__iexact=repo, head_sha=head_sha, task__project__github_repo__iexact=repo,
        task__project__status="Active",
    )
    if pr_number:
        links = links.filter(number=pr_number)
    matches = list(links[:2])
    if len(matches) != 1:
        raise TaskError("NOT_FOUND", "No unique linked PR at this commit.")
    link = matches[0]
    task = link.task
    if task.state != Task.State.IN_REVIEW or link.state not in ("draft", "open"):
        raise TaskError("FAILED_PRECONDITION", "Task is not awaiting review.")
    return {
        "task_key": f"{task.project.key}-{task.number}", "title": task.title,
        "description_md": task.description_md, "acceptance_criteria_md": task.acceptance_criteria_md,
        "pr_number": link.number, "head_sha": link.head_sha, "task_version": task.version,
    }
