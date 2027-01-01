import hashlib
import hmac
import json
from unittest.mock import patch
from uuid import uuid4

from django.test import TestCase
from forge.events.v1.events_pb2 import EventEnvelope, GithubPullRequestEvent, GithubReviewResultEvent
from tracker.github_events import apply_github_pull_request, decode_github_pull_request
from tracker.github_results import apply_github_result, decode_github_result
from tracker.grpc_service import _detail
from tracker.models import PendingGithubResult, ProcessedEvent, Project, ProjectMembership, PullRequestLink, Task, TimelineEntry
from tracker.review_input import get_review_input
from tracker.task_service import TaskError, update_task


REPO = "img/chakra"
SHA = "a" * 40
TOKEN = "test-" + "s" * 40


class ReviewPipelineTests(TestCase):
    def setUp(self):
        self.env = patch.dict("os.environ", {"FORGE_REVIEW_TOKEN": TOKEN, "FORGE_REVIEW_REPOSITORY": REPO})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.project = Project.objects.create(key="CHK", name="Chakra", github_repo=REPO)
        self.mentor = str(uuid4())
        self.developer = str(uuid4())
        ProjectMembership.objects.create(project=self.project, member_id=self.mentor, role="Mentor")
        ProjectMembership.objects.create(project=self.project, member_id=self.developer, role="Developer")
        self.task = Task.objects.create(project=self.project, number=144, title="Fix timetable",
                                        type="Bug", state="In Review", assignee_id=self.developer,
                                        acceptance_criteria_md="Shows scheduled classes.")
        self.claims = {"sub": self.mentor, "platform_roles": []}

    def link(self, sha=SHA, updated="2026-12-31T00:00:00Z"):
        event = GithubPullRequestEvent(repo=REPO, pr_number=88, title="CHK-144: Fix",
                                      branch="fix/chk-144", head_sha=sha, action="opened",
                                      url=f"https://github.com/{REPO}/pull/88", state="open", updated_at=updated)
        env = EventEnvelope(event_id=str(uuid4()), event_type="github.pull_request", schema_version=1,
                            subject_id=f"{REPO}#88")
        env.payload.Pack(event)
        return apply_github_pull_request(*decode_github_pull_request(env.SerializeToString()))

    def ci(self, **changes):
        fields = dict(repo=REPO, pr_number=88, head_sha=SHA, kind="ci", external_id="123",
                      run_attempt=1, conclusion="success", ci_run_id="123",
                      url=f"https://github.com/{REPO}/actions/runs/123/attempts/1")
        fields.update(changes)
        return GithubReviewResultEvent(**fields)

    def review(self):
        summary = "Gemini found a missing boundary case."
        proof = hmac.new(TOKEN.encode(), "\n".join([REPO, "88", SHA, "123", "1", summary]).encode(),
                         hashlib.sha256).hexdigest()
        return GithubReviewResultEvent(repo=REPO, pr_number=88, head_sha=SHA, kind="review", external_id="456",
                                       run_attempt=1, ci_run_id="123", conclusion="commented", summary=summary,
                                       proof=proof, url=f"https://github.com/{REPO}/pull/88#pullrequestreview-456")

    def deliver(self, event, delivery_id=None):
        env = EventEnvelope(event_id=str(delivery_id or uuid4()), event_type="github.review_result",
                            schema_version=1, subject_id=f"{event.repo}#{event.pr_number}")
        env.payload.Pack(event)
        return apply_github_result(*decode_github_result(env.SerializeToString()))

    def get_input(self, **changes):
        fields = dict(authorization=f"Bearer {TOKEN}", repo=REPO, pr_number=88, head_sha=SHA)
        fields.update(changes)
        return get_review_input(**fields)

    def test_narrow_review_input(self):
        self.link()
        value = self.get_input()
        self.assertEqual(value["task_key"], "CHK-144")
        self.assertEqual(value["acceptance_criteria_md"], "Shows scheduled classes.")
        self.assertNotIn("assignee_id", value)
        self.assertEqual(self.get_input(pr_number=0), value)
        for changes, code in [
            ({"authorization": "Bearer wrong"}, "UNAUTHENTICATED"),
            ({"repo": "other/project"}, "PERMISSION_DENIED"),
            ({"head_sha": "b" * 40}, "NOT_FOUND"),
            ({"pr_number": 99}, "NOT_FOUND"),
            ({"head_sha": "bad"}, "INVALID_ARGUMENT"),
        ]:
            with self.subTest(changes=changes), self.assertRaises(TaskError) as raised:
                self.get_input(**changes)
            self.assertEqual(raised.exception.code, code)

    def test_task_must_be_in_review_and_repo_active(self):
        self.link()
        Task.objects.filter(id=self.task.id).update(state="In Progress")
        with self.assertRaises(TaskError) as raised:
            self.get_input()
        self.assertEqual(raised.exception.code, "FAILED_PRECONDITION")

    def test_ci_and_review_on_timeline_with_duplicate_protection(self):
        self.link()
        event_id = uuid4()
        self.assertEqual(self.deliver(self.ci(), event_id), "recorded")
        self.assertEqual(self.deliver(self.ci(), event_id), "duplicate")
        self.assertEqual(self.deliver(self.ci()), "duplicate result")
        self.assertEqual(self.deliver(self.review()), "recorded")
        self.assertEqual(self.deliver(self.review()), "duplicate result")
        self.assertEqual(TimelineEntry.objects.filter(task=self.task).count(), 2)
        # No automated move to Done, even on a successful CI and posted review.
        self.task.refresh_from_db()
        self.assertEqual(self.task.state, "In Review")
        self.assertTrue(all(json.loads(x.details_json)["current_head"]
                            for x in _detail(self.task, self.claims).timeline))

    def test_stale_sha_remains_history_not_current(self):
        self.link()
        self.deliver(self.ci())
        self.link("b" * 40, "2026-12-31T00:01:00Z")
        self.deliver(self.review())  # older review delivery arrives late
        task = Task.objects.get(id=self.task.id)
        entries = _detail(task, self.claims).timeline
        self.assertEqual(len(entries), 2)
        self.assertTrue(all(not json.loads(entry.details_json)["current_head"] for entry in entries))

    def test_wrong_proof_and_wrong_repo(self):
        self.link()
        event = self.review()
        event.summary += " tampered"
        self.assertEqual(self.deliver(event), "untrusted review proof")
        self.assertEqual(self.deliver(self.ci(repo="other/chakra",
                         url="https://github.com/other/chakra/actions/runs/123/attempts/1")), "unknown repository")
        self.assertFalse(TimelineEntry.objects.exists())

    def test_result_before_pr_link_is_reconciled(self):
        delivery = uuid4()
        self.assertEqual(self.deliver(self.ci(pr_number=0), delivery), "waiting for unique PR link")
        self.assertTrue(PendingGithubResult.objects.filter(delivery_id=delivery).exists())
        self.link()
        self.assertFalse(PendingGithubResult.objects.exists())
        self.assertTrue(ProcessedEvent.objects.filter(event_id=delivery).exists())
        self.assertEqual(TimelineEntry.objects.get(task=self.task).kind, "github.ci_completed")

    def test_result_and_receipt_rollback_together(self):
        self.link()
        delivery = uuid4()
        with patch("tracker.github_results.TimelineEntry.objects.get_or_create", side_effect=RuntimeError("DB failure")):
            with self.assertRaises(RuntimeError):
                self.deliver(self.ci(), delivery)
        self.assertFalse(ProcessedEvent.objects.filter(event_id=delivery).exists())
        self.assertEqual(self.deliver(self.ci(), delivery), "recorded")

    def test_only_human_mentor_can_approve(self):
        self.link()
        self.deliver(self.ci())
        self.deliver(self.review())
        with self.assertRaises(TaskError) as raised:
            update_task({"sub": self.developer, "platform_roles": []}, {"state": "Done"}, task_key="CHK-144")
        self.assertEqual(raised.exception.code, "PERMISSION_DENIED")
        approved = update_task(self.claims, {"state": "Done"}, task_key="CHK-144")
        self.assertEqual(approved.state, "Done")
        self.assertTrue(TimelineEntry.objects.filter(task=self.task, kind="task.approved", actor_id=self.mentor).exists())
