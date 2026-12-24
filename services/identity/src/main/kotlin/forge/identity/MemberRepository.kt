// Reads and writes Identity member rows and converts PostgreSQL results into Kotlin objects.

package forge.identity

import org.springframework.jdbc.core.JdbcTemplate
import org.springframework.jdbc.core.RowMapper
import org.springframework.stereotype.Repository
import java.time.OffsetDateTime
import java.util.UUID

@Repository
class MemberRepository(private val jdbc: JdbcTemplate) {
    // Map database column names to Kotlin properties for both reads and updates.
    private val memberMapper = RowMapper<Member> { row, _ ->
        Member(
            id = row.getObject("id", UUID::class.java),
            handle = row.getString("handle"),
            displayName = row.getString("display_name"),
            email = row.getString("email"),
            channelIId = row.getString("channel_i_id"),
            avatarUrl = row.getString("avatar_url"),
            kind = MemberKind.valueOf(row.getString("kind")),
            status = MemberStatus.valueOf(row.getString("status")),
            version = row.getLong("version"),
            updatedAt = row.getObject("updated_at", OffsetDateTime::class.java)
        )
    }

    fun findById(id: UUID): Member? {
        return jdbc.query("SELECT * FROM members WHERE id = ?", memberMapper, id)
            .firstOrNull()
    }

    // Return the updated row so the event includes the exact version PostgreSQL saved.
    fun updateDisplayName(id: UUID, name: String): Member? {
        return jdbc.query(
            """
            UPDATE members
            SET display_name = ?, version = version + 1, updated_at = CURRENT_TIMESTAMP
            WHERE id = ? AND status = 'ACTIVE' AND display_name <> ?
            RETURNING *
            """.trimIndent(), memberMapper, name, id, name
        ).singleOrNull()
    }

    fun insertIfAbsent(member: Member): Boolean {
        val inserted = jdbc.update(
            """
            INSERT INTO members (
                id, handle, display_name, email, channel_i_id, avatar_url,
                kind, status, version, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (id) DO NOTHING
            """.trimIndent(),
            member.id, member.handle, member.displayName, member.email,
            member.channelIId, member.avatarUrl, member.kind.name,
            member.status.name, member.version, member.updatedAt
        )
        return inserted == 1
    }
}
