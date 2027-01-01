from unittest.mock import MagicMock, Mock, patch
from uuid import uuid4

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from django.test import SimpleTestCase, TestCase

from forge.events.v1.events_pb2 import EventEnvelope, GithubPullRequestEvent
from tracker.github_app import GithubAppClient, GithubAppError, generate_app_jwt
from tracker.github_events import apply_github_pull_request, decode_github_pull_request
from tracker.management.commands import consume_review_events
from tracker.management.commands.publish_task_events import BINDINGS
from tracker.models import OutboxEvent, ProcessedEvent, Project, ProjectMembership, PullRequestLink, Task
from tracker.review_worker import REVIEW_EVENT_TYPES, REVIEW_QUEUE, decode_review_event, process_review_event
from tracker.task_service import update_task


class ReviewWorkerTests(TestCase):
    def setUp(self):
        self.project = Project.objects.create(key="CHK", name="Chakra", github_repo="img/chakra")
        developer = uuid4()
        ProjectMembership.objects.create(project=self.project, member_id=developer, role="Developer")
        self.claims = {"sub": str(developer), "platform_roles": []}
        self.task = Task.objects.create(
            project=self.project, number=144, title="Fix timetable", type="Bug",
            state=Task.State.IN_PROGRESS, assignee_id=developer,
        )
        self.client = Mock()
        self.client.mark_ready.return_value = "marked ready"
        self.factory = Mock(return_value=self.client)

    def submit(self):
        update_task(self.claims, {"state": "In Review"}, task_key="CHK-144")
        return OutboxEvent.objects.get(event_type="task.submitted_for_review")

    def link(self, **changes):
        fields = {
            "repo": "img/chakra", "pr_number": 88, "title": "CHK-144: Fix timetable",
            "branch": "fix/chk-144", "head_sha": "a" * 40, "action": "opened",
            "url": "https://github.com/img/chakra/pull/88", "state": "draft",
            "updated_at": "2026-12-31T00:00:00Z",
        }
        fields.update(changes)
        event = GithubPullRequestEvent(**fields)
        envelope = EventEnvelope(
            event_id=str(uuid4()), event_type="github.pull_request", schema_version=1,
            subject_id="img/chakra#88",
        )
        envelope.payload.Pack(event)
        apply_github_pull_request(*decode_github_pull_request(envelope.SerializeToString()))
        return OutboxEvent.objects.filter(event_type="task.pull_request_changed").latest("created_at")

    def process(self, row):
        return process_review_event(
            *decode_review_event(bytes(row.envelope), row.event_type), client_factory=self.factory,
        )

    def test_pr_first_then_submission(self):
        self.assertEqual(self.process(self.link()), "task not in review")
        self.factory.assert_not_called()
        self.assertEqual(self.process(self.submit()), "marked ready")
        self.client.mark_ready.assert_called_once_with("img/chakra", 88, "a" * 40)
        # GitHub's webhook, not an optimistic local write, will update the stored PR state.
        self.assertEqual(PullRequestLink.objects.get(task=self.task).state, "draft")

    def test_submission_first_then_pr(self):
        submitted = self.submit()
        self.assertEqual(self.process(submitted), "waiting for PR")
        self.factory.assert_not_called()
        linked = self.link()
        self.assertEqual(self.process(linked), "marked ready")
        self.assertEqual(self.process(linked), "duplicate")
        self.client.mark_ready.assert_called_once_with("img/chakra", 88, "a" * 40)
        self.assertTrue(ProcessedEvent.objects.filter(event_id=submitted.event_id).exists())

    def test_task_left_review_before_delivery(self):
        self.link()
        submitted = self.submit()
        update_task(self.claims, {"state": "In Progress"}, task_key="CHK-144")
        self.assertEqual(self.process(submitted), "task not in review")
        self.factory.assert_not_called()

    def test_api_failure_leaves_delivery_retryable(self):
        self.link()
        submitted = self.submit()
        self.client.mark_ready.side_effect = [GithubAppError("Unavailable"), "marked ready"]
        with self.assertRaises(GithubAppError):
            self.process(submitted)
        self.assertFalse(ProcessedEvent.objects.filter(event_id=submitted.event_id).exists())
        self.assertEqual(self.process(submitted), "marked ready")
        self.assertTrue(ProcessedEvent.objects.filter(event_id=submitted.event_id).exists())

    def test_marker_failure_after_api_success_rechecks_pr_on_retry(self):
        self.link()
        submitted = self.submit()
        self.client.mark_ready.side_effect = ["marked ready", "already ready"]
        with patch("tracker.review_worker.ProcessedEvent.objects.get_or_create", side_effect=RuntimeError("DB failed")):
            with self.assertRaises(RuntimeError):
                self.process(submitted)
        self.assertFalse(ProcessedEvent.objects.filter(event_id=submitted.event_id).exists())
        self.assertEqual(self.process(submitted), "already ready")
        self.assertEqual(self.client.mark_ready.call_count, 2)

    def test_new_head_triggers_recheck(self):
        self.link()
        self.client.mark_ready.side_effect = ["waiting for current head", "marked ready"]
        self.assertEqual(self.process(self.submit()), "waiting for current head")
        changed = self.link(head_sha="b" * 40, action="synchronize", updated_at="2026-12-31T00:01:00Z")
        self.assertEqual(self.process(changed), "marked ready")
        self.client.mark_ready.assert_called_with("img/chakra", 88, "b" * 40)

    def test_closed_pr_ignored(self):
        self.link(state="closed", action="closed")
        self.assertEqual(self.process(self.submit()), "PR closed")
        self.factory.assert_not_called()

    def test_repository_change_ignored(self):
        self.link()
        self.project.github_repo = "img/new-repo"
        self.project.save(update_fields=["github_repo"])
        self.assertEqual(self.process(self.submit()), "repository no longer associated")
        self.factory.assert_not_called()

    def test_approval_not_enabled(self):
        result = process_review_event(uuid4(), "task.approved", self.task.id, self.project.id, self.factory)
        self.assertEqual(result, "approval not enabled")
        self.factory.assert_not_called()

    def test_invalid_routing_key_is_rejected(self):
        row = self.submit()
        with self.assertRaises(ValueError):
            decode_review_event(bytes(row.envelope), "task.pull_request_changed")

    def test_publisher_routes_all_review_events(self):
        self.assertEqual(set(BINDINGS[REVIEW_QUEUE]), set(REVIEW_EVENT_TYPES))


class GithubAppClientTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Generate an ephemeral test key; the real private key is never accessed.
        cls.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    def setUp(self):
        self.send = Mock()
        self.client = GithubAppClient("test-app", self.key, send=self.send)
        self.pr = {"state": "open", "draft": True, "head": {"sha": "a" * 40}, "node_id": "PR_test"}
        self.success = {"data": {"markPullRequestReadyForReview": {"pullRequest": {"isDraft": False}}}}

    def responses(self, pr=None, result=None):
        self.send.side_effect = [{"id": 123}, {"token": "test-installation-token"}, pr or self.pr, result or self.success]

    def test_app_jwt_is_signed_and_short_lived(self):
        token = generate_app_jwt("test-app", self.key, now=1800000000)
        decoded = jwt.decode(token, self.key.public_key(), algorithms=["RS256"],
                             options={"verify_exp": False, "verify_iat": False})
        self.assertEqual(decoded, {"iss": "test-app", "iat": 1799999940, "exp": 1800000540})

    def test_rest_token_exchange_and_graphql_mutation(self):
        self.responses()
        self.assertEqual(self.client.mark_ready("img/chakra", 88, "a" * 40), "marked ready")
        lookup, exchange, read, mutation = [call.args for call in self.send.call_args_list]
        self.assertEqual(lookup[:2], ("GET", "/repos/img/chakra/installation"))
        jwt.decode(lookup[2], self.key.public_key(), algorithms=["RS256"])
        self.assertEqual(exchange, ("POST", "/app/installations/123/access_tokens", lookup[2],
                                    {"repositories": ["chakra"], "permissions": {"pull_requests": "write"}}))
        self.assertEqual(read, ("GET", "/repos/img/chakra/pulls/88", "test-installation-token"))
        self.assertEqual(mutation[:3], ("POST", "/graphql", "test-installation-token"))
        self.assertEqual(mutation[3]["variables"], {"id": "PR_test"})
        self.assertIn("markPullRequestReadyForReview", mutation[3]["query"])

    def test_already_ready_is_not_mutated(self):
        self.responses(pr={**self.pr, "draft": False})
        self.assertEqual(self.client.mark_ready("img/chakra", 88, "a" * 40), "already ready")
        self.assertEqual(self.send.call_count, 3)

    def test_closed_is_not_mutated(self):
        self.responses(pr={**self.pr, "state": "closed"})
        self.assertEqual(self.client.mark_ready("img/chakra", 88, "a" * 40), "PR closed")
        self.assertEqual(self.send.call_count, 3)

    def test_mismatched_head_waits_for_webhook(self):
        self.responses(pr={**self.pr, "head": {"sha": "b" * 40}})
        self.assertEqual(self.client.mark_ready("img/chakra", 88, "a" * 40), "waiting for current head")
        self.assertEqual(self.send.call_count, 3)

    def test_ready_pr_wrong_sha_is_not_treated_as_current(self):
        self.responses(pr={**self.pr, "draft": False, "head": {"sha": "b" * 40}})
        self.assertEqual(self.client.mark_ready("img/chakra", 88, "a" * 40), "waiting for current head")

    def test_dispatch_review_for_already_ready_pr(self):
        self.send.side_effect = [
            {"id": 123}, {"token": "test-installation-token"},
            {"workflow_runs": [{"id": 456, "head_sha": "a" * 40, "status": "completed",
                                "event": "pull_request", "conclusion": "success",
                                "pull_requests": [{"number": 88}]}]},
            {"default_branch": "main"}, {},
        ]
        self.assertEqual(self.client.dispatch_ready_review("img/chakra", 88, "a" * 40),
                         "dispatched ready PR review")
        self.assertEqual(self.send.call_args.args, (
            "POST", "/repos/img/chakra/actions/workflows/forge-review.yml/dispatches",
            "test-installation-token", {"ref": "main", "inputs": {"ci_run_id": "456"}},
        ))

    def test_graphql_errors_are_not_success(self):
        self.responses(result={"errors": [{"message": "Forbidden"}]})
        with self.assertRaises(GithubAppError):
            self.client.mark_ready("img/chakra", 88, "a" * 40)

    def test_graphql_must_confirm_ready(self):
        self.responses(result={"data": {"markPullRequestReadyForReview": {"pullRequest": {"isDraft": True}}}})
        with self.assertRaises(GithubAppError):
            self.client.mark_ready("img/chakra", 88, "a" * 40)


class ReviewConsumerTests(SimpleTestCase):
    def run_consumer(self, body, outcome=None, failure=None):
        channel = MagicMock()
        connection = MagicMock()
        connection.__enter__.return_value.channel.return_value = channel
        method = Mock(routing_key="task.submitted_for_review", delivery_tag=7)
        properties = Mock()
        channel.start_consuming.side_effect = lambda: channel.basic_consume.call_args.kwargs[
            "on_message_callback"
        ](channel, method, properties, body)

        def process(*args):
            channel.basic_ack.assert_not_called()
            if failure:
                raise failure
            return outcome

        with (
            patch.object(consume_review_events.pika, "BlockingConnection", return_value=connection),
            patch.object(consume_review_events, "process_review_event", side_effect=process) as processor,
            patch.object(consume_review_events, "quarantine_message") as quarantine,
            patch.object(consume_review_events.connections, "close_all"),
        ):
            if failure:
                with self.assertRaises(GithubAppError):
                    consume_review_events.Command().handle()
            else:
                consume_review_events.Command().handle()
            return channel, processor, quarantine, connection

    def event_body(self):
        from forge.events.v1.events_pb2 import TaskEvent
        task_id = str(uuid4())
        envelope = EventEnvelope(
            event_id=str(uuid4()), event_type="task.submitted_for_review",
            schema_version=1, subject_id=task_id,
        )
        envelope.payload.Pack(TaskEvent(task_id=task_id, project_id=str(uuid4())))
        return envelope.SerializeToString()

    def test_ack_after_success(self):
        channel, processor, quarantine, _ = self.run_consumer(self.event_body(), outcome="marked ready")
        processor.assert_called_once()
        quarantine.assert_not_called()
        channel.basic_ack.assert_called_once_with(delivery_tag=7)

    def test_no_ack_on_api_failure(self):
        channel, processor, quarantine, connection = self.run_consumer(
            self.event_body(), failure=GithubAppError("Unavailable"),
        )
        processor.assert_called_once()
        quarantine.assert_not_called()
        channel.basic_ack.assert_not_called()
        connection.__exit__.assert_called_once()

    def test_malformed_event_quarantined_and_acked(self):
        channel, processor, quarantine, _ = self.run_consumer(b"\xff")
        processor.assert_not_called()
        quarantine.assert_called_once()
        channel.basic_ack.assert_called_once_with(delivery_tag=7)
