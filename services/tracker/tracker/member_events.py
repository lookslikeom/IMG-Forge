# Validates a member update and saves its event ID and newest profile card together in PostgreSQL.

from uuid import UUID

from django.db import connection, transaction

from forge.events.v1.events_pb2 import EventEnvelope
from forge.identity.v1.identity_pb2 import MemberCard, MemberKind, MemberStatus
from tracker.models import ProcessedEvent


def decode_member_update(body):
    # Read the outer event before checking the type and unpacking the enclosed profile.
    event = EventEnvelope.FromString(body)
    if event.event_type != "member.updated" or event.schema_version != 1:
        raise ValueError("Expected a version 1 member.updated event.")

    card = MemberCard()
    if not event.payload.Unpack(card) or card.member_id != event.subject_id:
        raise ValueError("Expected a MemberCard matching the event subject.")
    if not card.handle or not card.display_name or not 0 < card.version < 2**63:
        raise ValueError("Invalid member profile.")
    if len(card.handle) > 100 or len(card.display_name) > 200:
        raise ValueError("Member profile exceeds the cache field limits.")
    if any("\x00" in text for text in (card.handle, card.display_name, card.avatar_url)):
        raise ValueError("Member profile contains invalid text.")
    if card.kind not in MemberKind.values() or card.status not in MemberStatus.values():
        raise ValueError("Unknown member kind or status.")
    if not card.kind or not card.status:
        raise ValueError("Missing member kind or status.")
    UUID(card.member_id)
    return UUID(event.event_id), card


def save_if_newer(card):
    kind = MemberKind.Name(card.kind).removeprefix("MEMBER_KIND_")
    status = MemberStatus.Name(card.status).removeprefix("MEMBER_STATUS_")
    # Compare versions in the same SQL statement that writes the profile to prevent stale updates.
    with connection.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO member_cache (member_id, handle, display_name, avatar_url, kind, status, version)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (member_id) DO UPDATE SET
                handle = EXCLUDED.handle,
                display_name = EXCLUDED.display_name,
                avatar_url = EXCLUDED.avatar_url,
                kind = EXCLUDED.kind,
                status = EXCLUDED.status,
                version = EXCLUDED.version
            WHERE EXCLUDED.version > member_cache.version
            """,
            [card.member_id, card.handle, card.display_name, card.avatar_url, kind, status, card.version],
        )
        return cursor.rowcount == 1


# The event ID and card must commit together before the consumer can acknowledge delivery.
@transaction.atomic(durable=True)
def apply_member_event(event_id, card):
    _, created = ProcessedEvent.objects.get_or_create(event_id=event_id)
    # A redelivery may arrive after the first consumer committed and disconnected.
    if not created:
        return "duplicate"
    return "saved" if save_if_newer(card) else "already current or newer"
