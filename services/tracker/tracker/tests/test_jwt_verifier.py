# Simulate Identity outages and key changes without waiting for real cache timers.

import json
import time
from unittest import TestCase
from unittest.mock import patch

import grpc
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from tracker import jwt_verifier


class SigningKeyOutageTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cls.public_key = jwt.algorithms.RSAAlgorithm.to_jwk(cls.private_key.public_key(), as_dict=True)

    def setUp(self):
        self.cache = jwt_verifier.SigningKeyCache()
        self.clock = self.enterContext(patch("tracker.jwt_verifier.time.monotonic", return_value=0))
        self.fetch = self.enterContext(patch("tracker.jwt_verifier.get_signing_keys"))
        self.fetch.return_value = self.keys("original")
        self.cache.get("original")
        outage = grpc.RpcError()
        outage.code = lambda: grpc.StatusCode.UNAVAILABLE
        self.fetch.side_effect = outage
        self.clock.return_value = 305

    def keys(self, name):
        return json.dumps({"keys": [dict(self.public_key, kid=name, alg="RS256", use="sig")]})

    def test_outage_reuses_known_key_without_extending_its_lifetime(self):
        self.cache.get("original")
        self.cache.get("original")
        self.assertEqual(self.fetch.call_count, 2)
        self.clock.return_value = 1799
        self.cache.get("original")
        self.clock.return_value = 1800
        with self.assertRaises(jwt_verifier.SigningKeysUnavailable):
            self.cache.get("original")

    def test_unknown_key_requires_identity(self):
        with self.assertRaises(jwt_verifier.SigningKeysUnavailable):
            self.cache.get("unknown")

    def test_recovery_replaces_previous_keys(self):
        self.cache.get("original")
        self.clock.return_value = 310
        self.fetch.side_effect = None
        self.fetch.return_value = self.keys("replacement")
        with self.assertRaises(jwt_verifier.TokenVerificationError):
            self.cache.get("original")
        self.cache.get("replacement")

    def test_invalid_key_response_is_rejected(self):
        self.fetch.side_effect = None
        self.fetch.return_value = '{"keys":[]}'
        with self.assertRaises(jwt_verifier.SigningKeysUnavailable):
            self.cache.get("original")

    def test_cached_key_cannot_extend_an_expired_token(self):
        now = int(time.time())
        claims = {
            "sub": "550e8400-e29b-41d4-a716-446655440002",
            "iss": "forge-identity", "aud": "forge-services", "jti": "test",
            "iat": now - 901, "exp": now - 1, "platform_roles": [],
        }
        token = jwt.encode(claims, self.private_key, algorithm="RS256", headers={"kid": "original"})
        with patch.object(jwt_verifier, "_signing_keys", self.cache):
            with self.assertRaisesRegex(jwt_verifier.TokenVerificationError, "ExpiredSignatureError"):
                jwt_verifier.verify_access_token(token)
