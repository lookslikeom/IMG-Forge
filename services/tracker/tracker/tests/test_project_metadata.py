from uuid import uuid4

from django.db import IntegrityError, transaction
from django.test import TestCase

from tracker.github_links import find_project_by_repository
from tracker.models import Project


class ProjectMetadataTests(TestCase):
    def test_existing_project_defaults(self):
        project = Project.objects.create(key="NB", name="Noticeboard")
        self.assertEqual(project.status, Project.Status.ACTIVE)
        self.assertEqual(project.description, "")
        self.assertIsNone(project.github_repo)
        self.assertIsNone(project.lead_member_id)

    def test_repository_lookup(self):
        project = Project.objects.create(
            key="CHK", name="Chakra", description="Timetable management",
            github_repo="img/chakra", lead_member_id=uuid4(),
        )
        self.assertEqual(find_project_by_repository("IMG/Chakra"), project)
        self.assertIsNone(find_project_by_repository("other/chakra"))
        self.assertIsNone(find_project_by_repository(""))

    def test_repository_cannot_be_associated_with_two_projects(self):
        Project.objects.create(key="CHK", name="Chakra", github_repo="img/chakra")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Project.objects.create(key="NB", name="Noticeboard", github_repo="IMG/Chakra")

    def test_multiple_projects_can_have_no_repository_yet(self):
        Project.objects.create(key="CHK", name="Chakra")
        Project.objects.create(key="NB", name="Noticeboard")
        self.assertEqual(Project.objects.count(), 2)
