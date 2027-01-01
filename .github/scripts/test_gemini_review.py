import json
import unittest
from unittest.mock import Mock

import gemini_review as review

REPO = "img/chakra"
SHA = "a" * 40
BASE = "b" * 40
TOKEN = "test-" + "s" * 40


def run():
    return {
        "id": 123, "run_attempt": 1, "name": "Forge CI", "path": ".github/workflows/forge-ci.yml",
        "event": "pull_request", "status": "completed", "conclusion": "success",
        "repository": {"full_name": REPO, "id": 12}, "head_sha": SHA,
        "pull_requests": [{"number": 88, "head": {"sha": SHA}, "base": {"repo": {"id": 12}}}],
    }


def task():
    return {"task_key": "CHK-144", "title": "Fix timetable", "description_md": "Fix it",
            "acceptance_criteria_md": "Shows classes", "pr_number": 88, "head_sha": SHA, "task_version": "3"}


def pr():
    return {"number": 88, "state": "open", "draft": False, "head": {"sha": SHA},
            "base": {"sha": BASE, "repo": {"full_name": REPO}}, "changed_files": 1}


FILE = {"filename": "src/task.py", "patch": "@@ -1,2 +1,3 @@\n keep\n+new\n keep", "additions": 1}
JOBS = {"jobs": [{"name": n, "status": "completed", "conclusion": "success"}
                 for n in ["tracker", "node (gateway)", "node (ai)", "identity"]]}
MODEL_RESULT = {"summary": "Potential issue.", "findings": [
    {"path": "src/task.py", "line": 2, "severity": "medium", "message": "Check edge case."},
    {"path": "src/not-real.py", "line": 99, "severity": "low", "message": "Verify manually."},
]}


class ReviewScriptTests(unittest.TestCase):
    def test_diff_positions_and_secret_filter(self):
        self.assertEqual(review.added_positions("@@ -1 +1,2 @@\n a\n+b\n@@ -5 +6,2 @@\n c\n+d"), {2: 2, 7: 5})
        selected, positions, omitted = review.select_diff([
            FILE, {"filename": ".env", "patch": "+x", "additions": 1},
            {"filename": "binary.png"}, {"filename": "truncated.py", "patch": FILE["patch"], "additions": 3},
        ])
        self.assertEqual(selected, [{"path": FILE["filename"], "patch": FILE["patch"]}])
        self.assertEqual(positions, {"src/task.py": {2: 2}})
        self.assertEqual(omitted, 3)

    def test_model_request_contains_criteria_not_secrets_and_validates_json(self):
        send = Mock(return_value={"candidates": [{"finishReason": "STOP", "content": {
            "parts": [{"text": json.dumps(MODEL_RESULT)}]}}]})
        result = review.gemini_review(task(), [FILE], "success", "dummy-key", "gemini-2.5-flash",
                                      review.DEFAULT_GEMINI, send)
        self.assertEqual(result, MODEL_RESULT)
        self.assertEqual(send.call_args.args[2], {"x-goog-api-key": "dummy-key"})
        self.assertNotIn("dummy-key", json.dumps(send.call_args.args[3]))
        self.assertIn("Shows classes", json.dumps(send.call_args.args[3]))
        send.return_value["candidates"][0]["finishReason"] = "MAX_TOKENS"
        with self.assertRaises(review.ReviewError):
            review.gemini_review(task(), [FILE], "success", "dummy-key", "model", review.DEFAULT_GEMINI, send)

    def github(self, reviews=None, changed=False):
        github = Mock()
        changed_pr = {**pr(), "head": {"sha": "c" * 40}}
        github.get.side_effect = [JOBS, pr(), pr(), changed_pr if changed else pr()]
        github.pages.side_effect = [reviews or [], [FILE]]
        github.post.return_value = {"id": 456}
        return github

    def execute(self, github, get_task=None, model_review=None):
        return review.execute(github, run(), REPO, "https://forge.example", TOKEN, "fake-key",
                              "model", review.DEFAULT_GEMINI,
                              get_task=get_task or Mock(return_value=task()),
                              model_review=model_review or Mock(return_value=MODEL_RESULT))

    def test_post_is_comment_only_and_pinned_and_signature_verifiable(self):
        github = self.github()
        self.assertIn("Posted", self.execute(github))
        payload = github.post.call_args.args[1]
        self.assertEqual(payload["event"], "COMMENT")
        self.assertEqual(payload["commit_id"], SHA)
        self.assertEqual(len(payload["comments"]), 1)
        self.assertEqual(payload["comments"][0]["position"], 2)
        self.assertIn("Unanchored", payload["body"])
        match = review.MARKER.fullmatch(payload["body"])
        self.assertEqual(match[3], review.signature(TOKEN, REPO, 88, SHA, 123, 1, match[4]))
        prior = {"user": {"login": "github-actions[bot]"}, "state": "COMMENTED", "commit_id": SHA, "body": payload["body"]}
        duplicate = self.github([prior])
        self.assertIn("already", self.execute(duplicate))
        duplicate.post.assert_not_called()

    def test_no_stale_post_after_head_or_task_changes(self):
        github = self.github(changed=True)
        self.assertIn("changed", self.execute(github))
        github.post.assert_not_called()
        github = self.github()
        changed_task = {**task(), "task_version": "4"}
        self.assertIn("changed", self.execute(github, Mock(side_effect=[task(), changed_task])))
        github.post.assert_not_called()

    def test_skipped_ci_jobs_do_not_review(self):
        github = Mock()
        github.get.return_value = {"jobs": []}
        model = Mock()
        self.assertIn("not run", self.execute(github, model_review=model))
        model.assert_not_called()
        github.post.assert_not_called()

    def test_ambiguous_or_missing_task_skips(self):
        github = Mock()
        self.assertIn("No unique task", self.execute(github, Mock(return_value=None)))
        github.post.assert_not_called()


if __name__ == "__main__":
    unittest.main()
