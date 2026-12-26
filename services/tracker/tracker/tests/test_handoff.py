# Check that both caller types need a note and that an incomplete handoff rolls back.

from unittest.mock import patch
from uuid import uuid4

from django.db import IntegrityError
from django.test import TestCase

from tracker.models import Handoff, InboxNotice, Project, ProjectMembership, Task
from tracker.task_service import TaskError, update_task


class HandoffTests(TestCase):
    def setUp(self):
        project = Project.objects.create(key="TEST", name="Test project")
        mentor = uuid4()
        ProjectMembership.objects.create(project=project, member_id=mentor, role="Mentor")
        self.claims = {"sub": str(mentor), "platform_roles": []}
        self.task = Task.objects.create(project=project, number=1, title="Check permissions", type="Chore")
        self.assignment = {"assignee_id": str(uuid4())}

    def test_missing_or_blank_note_rejected_for_http_and_mcp(self):
        for claims in (self.claims, {**self.claims, "mcp_scopes": ["tasks:write"]}):
            for payload in (self.assignment, {**self.assignment, "handoff_note": "  "}):
                with self.subTest(claims=claims, payload=payload):
                    with self.assertRaisesRegex(TaskError, "handoff note"):
                        update_task(claims, payload, task_id=self.task.id)
        self.assert_unassigned()

    def test_notification_failure_rolls_back_assignment_and_handoff(self):
        payload = {**self.assignment, "handoff_note": "Check the permissions."}
        with patch("tracker.task_service._validate_assignee", return_value=self.assignment["assignee_id"]):
            with patch.object(InboxNotice.objects, "create", side_effect=IntegrityError):
                with self.assertRaises(IntegrityError):
                    update_task(self.claims, payload, task_id=self.task.id)
        self.assert_unassigned()

    def assert_unassigned(self):
        self.task.refresh_from_db()
        self.assertIsNone(self.task.assignee_id)
        self.assertEqual(self.task.version, 1)
        self.assertFalse(Handoff.objects.exists())
        self.assertFalse(InboxNotice.objects.exists())
