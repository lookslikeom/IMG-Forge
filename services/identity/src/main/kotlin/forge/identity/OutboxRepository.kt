// Stores serialized events, selects the next pending event and records successful publication.

package forge.identity

import forge.events.v1.Events.EventEnvelope
import org.springframework.jdbc.core.JdbcTemplate
import org.springframework.stereotype.Repository
import java.util.UUID

@Repository
class OutboxRepository(private val jdbc: JdbcTemplate) {
    fun insert(event: EventEnvelope) {
        jdbc.update(
            "INSERT INTO outbox (event_id, event_type, envelope) VALUES (?, ?, ?)",
            UUID.fromString(event.eventId), event.eventType, event.toByteArray()
        )
    }

    // Skip rows locked by another publisher and process the oldest available event first.
    fun nextPending(): EventEnvelope? {
        return jdbc.query(
            """
            SELECT envelope FROM outbox WHERE published_at IS NULL
            ORDER BY created_at, event_id LIMIT 1 FOR UPDATE SKIP LOCKED
            """.trimIndent()
        ) { row, _ -> EventEnvelope.parseFrom(row.getBytes("envelope")) }.singleOrNull()
    }

    fun markPublished(id: String) {
        jdbc.update("UPDATE outbox SET published_at = CURRENT_TIMESTAMP WHERE event_id = ?", UUID.fromString(id))
    }
}
