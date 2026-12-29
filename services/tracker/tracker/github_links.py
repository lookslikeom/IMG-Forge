"""Recognize a project's task keys in GitHub pull request metadata."""

import re

from tracker.models import Project


def find_project_by_repository(repository):
    """Find the project associated with GitHub's owner/repository identifier."""
    if not isinstance(repository, str) or not repository.strip():
        return None
    return Project.objects.filter(github_repo__iexact=repository.strip()).first()


def find_task_keys(title, branch, project_key):
    pattern = re.compile(
        rf"(?<![A-Za-z0-9]){re.escape(project_key)}-([1-9][0-9]*)(?![A-Za-z0-9])",
        re.IGNORECASE,
    )

    matches = pattern.findall(f"{title}\n{branch}")

    return {f"{project_key}-{number}" for number in matches}


def extract_task_key(title, branch, project_key):
    keys = find_task_keys(title, branch, project_key)

    if len(keys) != 1:
        return None

    return next(iter(keys))
