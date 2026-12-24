# Calls Identity over gRPC to retrieve member profiles and public keys for token verification.

import os

import grpc

from forge.identity.v1.identity_pb2 import BatchGetMembersRequest, GetSigningKeysRequest
from forge.identity.v1.identity_pb2_grpc import IdentityServiceStub


def batch_get_members(member_ids):
    address = os.environ.get("IDENTITY_GRPC_ADDRESS", "127.0.0.1:9091")
    request = BatchGetMembersRequest(member_ids=[str(member_id) for member_id in member_ids])

    with grpc.insecure_channel(address) as channel:
        stub = IdentityServiceStub(channel)
        return stub.BatchGetMembers(request, timeout=5)


def get_signing_keys():
    address = os.environ.get("IDENTITY_GRPC_ADDRESS", "127.0.0.1:9091")
    with grpc.insecure_channel(address) as channel:
        stub = IdentityServiceStub(channel)
        response = stub.GetSigningKeys(GetSigningKeysRequest(), timeout=5)
        return response.public_jwks
