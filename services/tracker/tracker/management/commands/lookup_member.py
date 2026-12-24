# Looks up one or more member UUIDs through Identity and prints the returned cards as JSON.

import json

import grpc
from django.core.management.base import BaseCommand, CommandError
from google.protobuf.json_format import MessageToDict

from tracker.identity_client import batch_get_members


class Command(BaseCommand):
    help = "Retrieve MemberCards from Identity using gRPC."

    def add_arguments(self, parser):
        parser.add_argument("member_ids", nargs="+")

    def handle(self, *args, **options):
        try:
            response = batch_get_members(options["member_ids"])
        except grpc.RpcError as error:
            raise CommandError(f"Identity gRPC lookup failed: {error.code().name}: {error.details()}") from error

        result = MessageToDict(response, preserving_proto_field_name=True)
        self.stdout.write(json.dumps(result, indent=2))
