from datetime import datetime, timezone
from unittest.mock import patch
from uuid import uuid4

from django.test import TestCase

from forge.events.v1.events_pb2 import EventEnvelope, GithubPullRequestEvent, TaskEvent
from tracker.github_events import apply_github_pull_request, decode_github_pull_request
from tracker.models import OutboxEvent, ProcessedEvent, Project, PullRequestLink, Task


class GithubEventTests(TestCase):
    def setUp(self):
        self.project = Project.objects.create(key="CHK", name="Chakra", github_repo="img/chakra")
        self.task = Task.objects.create(project=self.project, number=144, title="Fix timetable", type="Bug")

    def event(self, **changes):
        fields = dict(repo="img/chakra", pr_number=88, title="CHK-144: Fix timetable",
                      branch="fix/chk-144-overlap", head_sha="a" * 40, action="opened",
                      url="https://github.com/img/chakra/pull/88", state="draft",
                      updated_at="2026-12-31T00:00:00Z")
        fields.update(changes)
        return GithubPullRequestEvent(**fields)

    def deliver(self, event, delivery_id=None):
        delivery_id = delivery_id or uuid4()
        envelope = EventEnvelope(event_id=str(delivery_id), event_type="github.pull_request",
                                 schema_version=1, subject_id=f"{event.repo}#{event.pr_number}")
        envelope.payload.Pack(event)
        return apply_github_pull_request(*decode_github_pull_request(envelope.SerializeToString()))

    def test_link_and_redelivery(self):
        delivery_id = uuid4()
        self.assertEqual(self.deliver(self.event(), delivery_id), "linked")
        self.assertEqual(self.deliver(self.event(), delivery_id), "duplicate")
        link = PullRequestLink.objects.get(task=self.task)
        self.assertEqual((link.number, link.head_sha, link.state), (88, "a" * 40, "draft"))
        self.assertEqual(PullRequestLink.objects.count(), 1)
        self.assertEqual(ProcessedEvent.objects.count(), 1)
        notification = OutboxEvent.objects.get(event_type="task.pull_request_changed")
        envelope = EventEnvelope.FromString(bytes(notification.envelope))
        payload = TaskEvent()
        self.assertTrue(envelope.payload.Unpack(payload))
        self.assertEqual(payload.task_id, str(self.task.id))
        self.assertEqual(envelope.correlation_id, str(delivery_id))

    def test_new_commit_and_out_of_order_delivery(self):
        self.deliver(self.event())
        self.assertEqual(self.deliver(self.event(head_sha="b" * 40, action="synchronize",
                                                updated_at="2026-12-31T00:01:00Z")), "updated")
        self.assertEqual(self.deliver(self.event()), "stale delivery")
        self.assertEqual(PullRequestLink.objects.get(task=self.task).head_sha, "b" * 40)

    def test_wrong_repository_is_not_linked(self):
        self.assertEqual(self.deliver(self.event(repo="other/chakra", url="https://github.com/other/chakra/pull/88")),
                         "unknown repository")
        self.assertFalse(PullRequestLink.objects.exists())

    def test_missing_ambiguous_and_unknown_task(self):
        self.assertEqual(self.deliver(self.event(title="Fix bug", branch="fix/bug")), "missing or ambiguous task key")
        self.assertEqual(self.deliver(self.event(branch="fix/chk-145")), "missing or ambiguous task key")
        self.assertEqual(self.deliver(self.event(title="CHK-999", branch="fix/chk-999")), "unknown task")
        self.assertFalse(PullRequestLink.objects.exists())

    def test_existing_link_cannot_be_reassigned(self):
        other_task = Task.objects.create(project=self.project, number=145, title="Another fix", type="Bug")
        self.deliver(self.event())
        self.assertEqual(self.deliver(self.event(title="CHK-145", branch="fix/chk-145")), "conflicting PR link")
        self.assertFalse(PullRequestLink.objects.filter(task=other_task).exists())

    def test_task_cannot_be_linked_to_another_pr(self):
        self.deliver(self.event())
        self.assertEqual(self.deliver(self.event(pr_number=89, url="https://github.com/img/chakra/pull/89")),
                         "task already linked")
        self.assertEqual(PullRequestLink.objects.get(task=self.task).number, 88)

    def test_failed_link_rolls_back_processed_marker(self):
        delivery_id = uuid4()
        with patch("tracker.github_events.PullRequestLink.objects.update_or_create", side_effect=RuntimeError("DB failure")):
            with self.assertRaises(RuntimeError):
                self.deliver(self.event(), delivery_id)
        self.assertFalse(ProcessedEvent.objects.filter(event_id=delivery_id).exists())
        self.assertFalse(PullRequestLink.objects.exists())
        self.assertEqual(self.deliver(self.event(), delivery_id), "linked")

    def test_invalid_head_sha_is_rejected(self):
        with self.assertRaises(ValueError):
            self.deliver(self.event(head_sha="not-a-sha"))
        self.assertFalse(PullRequestLink.objects.exists())

    def test_failed_review_notification_rolls_back_link_and_marker(self):
        delivery_id = uuid4()
        with patch("tracker.github_events.OutboxEvent.objects.create", side_effect=RuntimeError("DB failure")):
            with self.assertRaises(RuntimeError):
                self.deliver(self.event(), delivery_id)
        self.assertFalse(ProcessedEvent.objects.filter(event_id=delivery_id).exists())
        self.assertFalse(PullRequestLink.objects.exists())
        self.assertFalse(OutboxEvent.objects.exists())
