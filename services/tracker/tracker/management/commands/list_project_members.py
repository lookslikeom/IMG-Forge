# Prints a project’s memberships alongside the matching cards fetched from Identity.

import json

from django.core.management.base import BaseCommand, CommandError
from google.protobuf.json_format import MessageToDict

from tracker.membership_service import MembershipError, list_project_members


class Command(BaseCommand):
    help = "List project memberships with MemberCards retrieved from Identity."

    def add_arguments(self, parser):
        parser.add_argument("project_key")

    def handle(self, *args, **options):
        try:
            memberships, response = list_project_members(options["project_key"])
        except MembershipError as error:
            raise CommandError(str(error)) from error

        result = {
            "memberships": [
                {
                    "project_id": str(membership.project_id),
                    "member_id": str(membership.member_id),
                    "role": membership.role,
                    "active": membership.active,
                }
                for membership in memberships
            ],
            "cards": [
                MessageToDict(card, preserving_proto_field_name=True)
                for card in response.cards
            ],
            "missing_ids": list(response.missing_ids),
        }
        self.stdout.write(json.dumps(result, indent=2))
