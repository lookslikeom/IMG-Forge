// Saves an active member’s new name and the corresponding event in one database transaction.

package forge.identity

import com.google.protobuf.Any
import com.google.protobuf.Timestamp
import forge.events.v1.Events.EventEnvelope
import org.springframework.stereotype.Service
import org.springframework.transaction.annotation.Transactional
import java.util.UUID

@Service
class ProfileService(private val members: MemberRepository, private val outbox: OutboxRepository) {
    @Transactional
    fun updateDisplayName(id: UUID, displayName: String, correlationId: String): Member {
        val name = displayName.trim()
        require(name.isNotEmpty() && name.length <= 200) { "Enter a name of 1 to 200 characters" }
        // Only a changed, active account needs a new event. Repeating the same name returns the current record.
        val updated = members.updateDisplayName(id, name)
        if (updated == null) {
            val current = requireNotNull(members.findById(id)) { "Member not found" }
            require(current.status == MemberStatus.ACTIVE) { "Member must be active" }
            return current
        }

        // Use the saved profile snapshot so a later rename cannot change this event’s contents.
        val time = updated.updatedAt.toInstant()
        val event = EventEnvelope.newBuilder()
            .setEventId(UUID.randomUUID().toString())
            .setEventType("member.updated")
            .setSchemaVersion(1)
            .setSubjectId(updated.id.toString())
            .setCorrelationId(correlationId)
            .setOccurredAt(Timestamp.newBuilder().setSeconds(time.epochSecond).setNanos(time.nano))
            .setPayload(Any.pack(updated.toMemberCard()))
            .build()
        // An insert failure rolls back the profile change in the same transaction.
        outbox.insert(event)
        return updated
    }
}
