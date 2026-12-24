// Defines the member data Identity uses in memory, including account type, status and profile version.

package forge.identity

import java.time.OffsetDateTime
import java.time.ZoneOffset
import java.util.UUID

enum class MemberKind {
    HUMAN, BOT
}

enum class MemberStatus {
    PENDING, ACTIVE, DEACTIVATED, GRADUATED
}

data class Member(
    val id: UUID = UUID.randomUUID(),
    val handle: String,
    val displayName: String,
    val email: String? = null,
    val channelIId: String? = null,
    val avatarUrl: String = "",
    val kind: MemberKind = MemberKind.HUMAN,
    val status: MemberStatus = MemberStatus.PENDING,
    val version: Long = 1,
    val updatedAt: OffsetDateTime = OffsetDateTime.now(ZoneOffset.UTC)
)
