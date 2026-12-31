"""Authenticate as Forge's GitHub App and mark its installed PRs ready."""

import json
import os
import re
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

import jwt


API_ROOT = "https://api.github.com"
API_VERSION = "2026-03-10"
READY_MUTATION = """
mutation MarkReady($id: ID!) {
  markPullRequestReadyForReview(input: {pullRequestId: $id}) {
    pullRequest { isDraft }
  }
}
"""


class GithubAppError(RuntimeError):
    """An authentication or API failure that should leave the event unacknowledged."""


class NoRedirect(HTTPRedirectHandler):
    # Never forward an installation credential to a redirected destination.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def generate_app_jwt(app_id, private_key, now=None):
    now = int(time.time() if now is None else now)
    try:
        return jwt.encode(
            {"iss": str(app_id), "iat": now - 60, "exp": now + 540},
            private_key, algorithm="RS256",
        )
    except (ValueError, TypeError, jwt.PyJWTError):
        raise GithubAppError("Could not sign the GitHub App JWT.") from None


def request_json(method, path, token, payload=None):
    request = Request(
        API_ROOT + path, method=method,
        data=json.dumps(payload).encode("utf-8") if payload is not None else None,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "User-Agent": "IMG-Forge-Tracker",
            "X-GitHub-Api-Version": API_VERSION,
        },
    )
    try:
        with build_opener(NoRedirect()).open(request, timeout=10) as response:
            result = json.load(response)
    except HTTPError as error:
        # Status is useful for diagnostics; don't log credentials or API response bodies.
        error.close()
        raise GithubAppError(f"GitHub API returned HTTP {error.code}.") from None
    except (URLError, OSError, ValueError):
        raise GithubAppError("GitHub API request failed or returned invalid JSON.") from None
    if not isinstance(result, dict):
        raise GithubAppError("GitHub API returned an unexpected response.")
    return result


class GithubAppClient:
    def __init__(self, app_id, private_key, send=request_json):
        self.app_id = app_id
        self.private_key = private_key
        self.send = send

    @classmethod
    def from_environment(cls):
        app_id = os.environ.get("GITHUB_APP_CLIENT_ID") or os.environ.get("GITHUB_APP_ID")
        key_path = os.environ.get("GITHUB_APP_PRIVATE_KEY_PATH")
        if not app_id or not key_path:
            raise GithubAppError("Configure the GitHub App ID and private key path.")
        try:
            private_key = Path(key_path).expanduser().read_bytes()
        except OSError:
            raise GithubAppError("Could not read the configured GitHub App private key.") from None
        return cls(app_id, private_key)

    def installation_token(self, repo):
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
            raise GithubAppError("Invalid repository name.")
        owner, name = repo.split("/")
        if owner in (".", "..") or name in (".", ".."):
            raise GithubAppError("Invalid repository name.")

        # The short-lived App JWT proves the identity of Forge's registered App.
        app_jwt = generate_app_jwt(self.app_id, self.private_key)
        installation = self.send("GET", f"/repos/{repo}/installation", app_jwt)
        installation_id = installation.get("id")
        if type(installation_id) is not int or installation_id <= 0:
            raise GithubAppError("GitHub did not return an installation ID.")

        # Exchange the App JWT for a fresh, repository-scoped installation token.
        result = self.send(
            "POST", f"/app/installations/{installation_id}/access_tokens", app_jwt,
            {"repositories": [name], "permissions": {"pull_requests": "write"}},
        )
        token = result.get("token")
        if not isinstance(token, str) or not token:
            raise GithubAppError("GitHub did not return an installation token.")
        return token

    def mark_ready(self, repo, pr_number, expected_head_sha):
        if type(pr_number) is not int or pr_number <= 0:
            raise GithubAppError("Invalid pull request number.")
        token = self.installation_token(repo)
        pr = self.send("GET", f"/repos/{repo}/pulls/{pr_number}", token)
        if pr.get("state") == "closed":
            return "PR closed"
        if pr.get("state") != "open" or not isinstance(pr.get("draft"), bool):
            raise GithubAppError("GitHub returned an unexpected pull request state.")
        if not pr["draft"]:
            return "already ready"
        head = pr.get("head")
        if not isinstance(head, dict) or not isinstance(head.get("sha"), str):
            raise GithubAppError("GitHub did not return the PR head SHA.")
        if head["sha"] != expected_head_sha:
            # A later synchronize webhook will update the link and trigger a fresh check.
            return "waiting for current head"
        node_id = pr.get("node_id")
        if not isinstance(node_id, str) or not node_id:
            raise GithubAppError("GitHub did not return a PR node ID.")

        result = self.send("POST", "/graphql", token, {
            "query": READY_MUTATION, "variables": {"id": node_id},
        })
        # GraphQL can report an operation failure even with HTTP 200.
        if result.get("errors"):
            raise GithubAppError("GitHub could not mark the PR ready.")
        try:
            ready = result["data"]["markPullRequestReadyForReview"]["pullRequest"]["isDraft"] is False
        except (KeyError, TypeError):
            ready = False
        if not ready:
            raise GithubAppError("GitHub did not confirm that the PR is ready.")
        return "marked ready"
