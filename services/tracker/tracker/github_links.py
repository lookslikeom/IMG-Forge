"""Recognize a project's task keys in GitHub pull request metadata."""

import re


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
