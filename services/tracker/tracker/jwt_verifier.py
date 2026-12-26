# Caches Identity’s public keys and checks a token’s signature, expiry, intended audience and caller identity.

import json
import os
import threading
import time
from uuid import UUID

import grpc
import jwt
from jwt.exceptions import PyJWTError

from tracker.identity_client import get_signing_keys


class TokenVerificationError(Exception):
    pass


class SigningKeysUnavailable(TokenVerificationError):
    pass


class SigningKeyCache:
    REFRESH_SECONDS = 300
    MAX_KEY_AGE_SECONDS = 1800
    RETRY_SECONDS = 5

    def __init__(self):
        self._keys = {}
        self._expires_at = 0
        self._usable_until = 0
        self._refresh_after = 0
        self._retry_after = 0
        self._lock = threading.Lock()

    def get(self, key_id):
        with self._lock:
            now = time.monotonic()
            key = self._keys.get(key_id)
            refresh_due = now >= self._expires_at or (
                key is None and now >= self._refresh_after
            )
            if refresh_due and now >= self._retry_after:
                try:
                    self._refresh()
                except grpc.RpcError as error:
                    # Only a temporary outage permits reuse. A failed fetch never extends key lifetime.
                    if error.code() not in (grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED):
                        raise SigningKeysUnavailable("Identity key request failed.") from error
                    now = time.monotonic()
                    self._retry_after = now + self.RETRY_SECONDS
                else:
                    key = self._keys.get(key_id)
                    now = time.monotonic()

            if self._retry_after and (key is None or now >= self._usable_until):
                raise SigningKeysUnavailable("No usable cached Identity signing key.")
            if key is None:
                raise TokenVerificationError("Unknown Identity signing key.")
            return key

    def _refresh(self):
        try:
            jwks = json.loads(get_signing_keys())
            keys = {}
            for entry in jwks["keys"]:
                if entry.get("kty") != "RSA" or entry.get("alg") != "RS256":
                    continue
                key_id = entry["kid"]
                if not isinstance(key_id, str) or not key_id or key_id in keys:
                    raise ValueError("Invalid or duplicate key ID")
                if entry.get("use") != "sig" or "d" in entry:
                    raise ValueError("Expected a public signature verification key")

                key = jwt.PyJWK.from_dict(entry, algorithm="RS256").key
                if key.key_size < 2048:
                    raise ValueError("RSA key too short")
                keys[key_id] = key

            if not keys:
                raise ValueError("Identity returned no usable public keys")
        except (PyJWTError, ValueError, TypeError, KeyError, AttributeError) as error:
            raise SigningKeysUnavailable("Could not retrieve valid Identity signing keys.") from error

        self._keys = keys
        now = time.monotonic()
        self._expires_at = now + self.REFRESH_SECONDS
        self._usable_until = now + self.MAX_KEY_AGE_SECONDS
        self._refresh_after = now + self.RETRY_SECONDS
        self._retry_after = 0


_signing_keys = SigningKeyCache()


def verify_access_token(token):
    try:
        # Use the unverified header only to select a key and check the expected format.
        header = jwt.get_unverified_header(token)
        key_id = header.get("kid")
        if header.get("alg") != "RS256" or header.get("typ") != "JWT":
            raise TokenVerificationError("Unsupported access token format.")
        if not isinstance(key_id, str) or not key_id or len(key_id) > 128:
            raise TokenVerificationError("Missing or invalid signing key ID.")

        public_key = _signing_keys.get(key_id)
        # Pin the algorithm and require the claims Forge uses for identity and access checks.
        claims = jwt.decode(
            token,
            public_key,
            algorithms=["RS256"],
            issuer=os.environ.get("FORGE_JWT_ISSUER", "forge-identity"),
            audience=os.environ.get("FORGE_JWT_AUDIENCE", "forge-services"),
            options={"require": ["sub", "iss", "aud", "iat", "exp", "jti", "platform_roles"]},
        )
    except PyJWTError as error:
        raise TokenVerificationError(f"JWT rejected: {type(error).__name__}") from error

    try:
        # The subject must be a canonical member UUID before Tracker uses it in a query.
        member_id = UUID(claims["sub"])
    except (ValueError, TypeError, AttributeError) as error:
        raise TokenVerificationError("JWT subject must be a valid member UUID.") from error

    if str(member_id) != claims["sub"]:
        raise TokenVerificationError("JWT subject must be a canonical member UUID.")

    roles = claims["platform_roles"]
    if not isinstance(roles, list) or any(role != "ADMIN" for role in roles):
        raise TokenVerificationError("JWT contains invalid platform roles.")

    if "mcp_scopes" in claims:
        scopes = claims["mcp_scopes"]
        if not isinstance(scopes, list) or not scopes or any(
            scope not in ("tasks:read", "tasks:write") for scope in scopes
        ):
            raise TokenVerificationError("Invalid MCP scopes.")
    return claims
