# Close disposable tasks and verify that later edits and comments leave their history intact.

from uuid import uuid4

from django.test import TestCase

from tracker.models import Comment, Handoff, InboxNotice, Project, ProjectMembership, Task
from tracker.task_service import TaskError, add_comment, get_task, update_task


class ClosedTaskTests(TestCase):
    def setUp(self):
        project = Project.objects.create(key="TEST", name="Test project")
        mentor = uuid4()
        ProjectMembership.objects.create(project=project, member_id=mentor, role="Mentor")
        self.claims = {"sub": str(mentor), "platform_roles": []}
        self.assignee = uuid4()
        self.task = Task.objects.create(
            project=project, number=1, title="Verify workflow", type="Chore",
            state=Task.State.IN_REVIEW, assignee_id=self.assignee,
        )

    def assert_read_only(self, state):
        update_task(self.claims, {"state": state}, task_key="TEST-1")
        history = list(self.task.timeline.values_list("id", flat=True))
        for payload in (
            {"assignee_id": str(uuid4()), "handoff_note": "Reassign this task."},
            {"assignee_id": None}, {"due_date": "2027-01-01"}, {"priority": "High"},
            {"label_ids": []}, {"state": "In Progress"}, {"state": state},
        ):
            with self.subTest(payload=payload):
                with self.assertRaises(TaskError) as error:
                    update_task(self.claims, payload, task_key="TEST-1")
                self.assertEqual(error.exception.code, "FAILED_PRECONDITION")
        for visibility in ("public", "internal"):
            with self.assertRaises(TaskError) as error:
                add_comment(self.claims, "TEST-1", "Late comment", visibility)
            self.assertEqual(error.exception.code, "FAILED_PRECONDITION")

        saved = get_task(self.claims, task_key="TEST-1")
        self.assertEqual(saved.state, state)
        self.assertEqual(saved.version, 2)
        self.assertEqual(saved.assignee_id, self.assignee)
        self.assertEqual(list(saved.timeline.values_list("id", flat=True)), history)
        self.assertFalse(Comment.objects.exists())
        self.assertFalse(Handoff.objects.exists())
        self.assertFalse(InboxNotice.objects.exists())

    def test_done_is_read_only(self):
        self.assert_read_only(Task.State.DONE)

    def test_cancelled_is_read_only(self):
        self.assert_read_only(Task.State.CANCELLED)
