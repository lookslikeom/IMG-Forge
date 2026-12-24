# Verifies a member through Identity and activates the requested project role from the terminal.

from django.core.management.base import BaseCommand, CommandError

from tracker.membership_service import MembershipError, set_project_member
from tracker.models import ProjectMembership


class Command(BaseCommand):
    help = "Verify an Identity member and activate their project role."

    def add_arguments(self, parser):
        parser.add_argument("project_key")
        parser.add_argument("member_id")
        parser.add_argument("role", choices=ProjectMembership.Role.values)

    def handle(self, *args, **options):
        try:
            membership, created = set_project_member(
                options["project_key"], options["member_id"], options["role"]
            )
        except MembershipError as error:
            raise CommandError(str(error)) from error

        action = "Created" if created else "Confirmed"
        self.stdout.write(
            f"{action} membership: {options['project_key']} / "
            f"{membership.member_id} / {membership.role} (active={membership.active})"
        )
