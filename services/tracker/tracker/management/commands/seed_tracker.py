# Creates the example Chakra project, Review label and CHK-142. Repeated runs reuse existing records.

from django.core.management.base import BaseCommand
from django.db import transaction

from tracker.models import Label, Project, Task


class Command(BaseCommand):
    help = "Add the Chakra project and CHK-142 example task."

    @transaction.atomic
    def handle(self, *args, **options):
        project, _ = Project.objects.get_or_create(key="CHK", defaults={"name": "Chakra"})
        Label.objects.get_or_create(project=project, name="Review")
        Task.objects.get_or_create(
            project=project,
            number=142,
            defaults={
                "title": "Fix empty timetable",
                "state": Task.State.IN_REVIEW,
                "priority": Task.Priority.HIGH,
                "type": Task.Type.BUG,
                "description_md": "The timetable sometimes loads without displaying classes.",
                "acceptance_criteria_md": "The timetable displays the user's scheduled classes.",
            },
        )
        self.stdout.write("CHK-142 is available in Tracker.")
