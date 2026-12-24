# Reads a local token file and prints selected claims after successful verification.

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from tracker.jwt_verifier import TokenVerificationError, verify_access_token


class Command(BaseCommand):
    help = "Verify a local development JWT using Identity's public signing keys."

    def add_arguments(self, parser):
        parser.add_argument("token_file", type=Path)

    def handle(self, *args, **options):
        try:
            token = options["token_file"].read_text().strip()
            claims = verify_access_token(token)
        except (OSError, TokenVerificationError) as error:
            raise CommandError(str(error)) from error

        result = {
            "authenticated": True,
            "member_id": claims["sub"],
            "platform_roles": claims["platform_roles"],
            "issuer": claims["iss"],
            "audience": claims["aud"],
            "expires_at": claims["exp"],
        }
        self.stdout.write(json.dumps(result, indent=2))
