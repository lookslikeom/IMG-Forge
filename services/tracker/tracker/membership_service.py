# Checks member accounts with Identity, saves project roles and lists memberships with live profile cards.

from uuid import UUID

import grpc

from forge.identity.v1.identity_pb2 import (
    MEMBER_STATUS_ACTIVE,
    BatchGetMembersResponse,
)
from tracker.identity_client import batch_get_members
from tracker.models import Project, ProjectMembership


class MembershipError(Exception):
    pass


def get_project(project_key):
    try:
        return Project.objects.get(key=project_key)
    except Project.DoesNotExist as error:
        raise MembershipError(f"Project {project_key} does not exist.") from error


def lookup_member_cards(member_ids):
    if not member_ids:
        return BatchGetMembersResponse()

    try:
        return batch_get_members(member_ids)
    except grpc.RpcError as error:
        raise MembershipError(f"Identity lookup failed: {error.code().name}") from error


def set_project_member(project_key, member_id, role):
    project = get_project(project_key)
    if role not in ProjectMembership.Role.values:
        raise MembershipError("Project role must be Mentor or Developer.")

    try:
        member_id = UUID(str(member_id))
    except ValueError as error:
        raise MembershipError("Member ID must be a valid UUID.") from error

    # Confirm that the account exists and is active before granting a project role.
    response = lookup_member_cards([member_id])
    card = next((card for card in response.cards if card.member_id == str(member_id)), None)
    if card is None:
        raise MembershipError(f"Member {member_id} does not exist in Identity.")
    if card.status != MEMBER_STATUS_ACTIVE:
        raise MembershipError(f"Member {member_id} is not active in Identity.")

    return ProjectMembership.objects.update_or_create(
        project=project,
        member_id=member_id,
        role=role,
        defaults={"active": True},
    )


def list_project_members(project_key):
    project = get_project(project_key)
    memberships = list(
        ProjectMembership.objects.filter(project=project).order_by("member_id", "role")
    )
    # Ask for each card once even when a member holds several roles.
    member_ids = list(dict.fromkeys(membership.member_id for membership in memberships))
    return memberships, lookup_member_cards(member_ids)
