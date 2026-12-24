// Issue, revoke and exchange personal access tokens without storing their secret values.

package forge.identity

import forge.identity.v1.AccessToken
import org.springframework.jdbc.core.JdbcTemplate
import org.springframework.stereotype.Service
import org.springframework.transaction.annotation.Transactional
import java.security.MessageDigest
import java.security.SecureRandom
import java.time.Instant
import java.time.OffsetDateTime
import java.util.Base64
import java.util.UUID

@Service
class PersonalTokens(
    private val jdbc: JdbcTemplate,
    private val members: MemberRepository,
    private val jwtService: JwtService
) {
    private val random = SecureRandom()
    private val allowedScopes = setOf("tasks:read", "tasks:write")

    fun platformRoles(id: UUID): List<String> =
        jdbc.queryForList("SELECT role FROM role_grant WHERE member_id = ?", String::class.java, id).filterNotNull()

    private fun digest(secret: String) = MessageDigest.getInstance("SHA-256").digest(secret.toByteArray())

    fun create(id: UUID, name: String, scopes: List<String>, days: Long): String {
        val member = requireNotNull(members.findById(id)) { "Unknown member" }
        require(member.status == MemberStatus.ACTIVE && member.kind == MemberKind.HUMAN)
        require(name.isNotBlank() && name.length <= 100 && days in 1..90)
        require(scopes.isNotEmpty() && allowedScopes.containsAll(scopes))
        val bytes = ByteArray(32).also { random.nextBytes(it) }
        val secret = "forge_pat_" + Base64.getUrlEncoder().withoutPadding().encodeToString(bytes)
        jdbc.update(
            """
            INSERT INTO personal_access_token (id, member_id, name, token_hash, scopes, expires_at)
            VALUES (?, ?, ?, ?, string_to_array(?, ','), CURRENT_TIMESTAMP + ? * INTERVAL '1 day')
            """.trimIndent(), UUID.randomUUID(), id, name, digest(secret), scopes.distinct().joinToString(","), days
        )
        return secret
    }

    fun revoke(id: UUID, secret: String) {
        require(jdbc.update(
            "UPDATE personal_access_token SET revoked_at = CURRENT_TIMESTAMP WHERE member_id = ? AND token_hash = ? AND revoked_at IS NULL",
            id, digest(secret)
        ) == 1) { "No active token matched this member" }
    }

    @Transactional(readOnly = true)
    fun exchange(secret: String, requested: List<String>): AccessToken? {
        if (!secret.startsWith("forge_pat_") || secret.length != 53) return null
        val grant = jdbc.query(
            """
            SELECT member_id, array_to_string(scopes, ',') AS scopes, expires_at
            FROM personal_access_token
            WHERE token_hash = ? AND revoked_at IS NULL AND expires_at > CURRENT_TIMESTAMP
            """.trimIndent(), { row, _ ->
                Grant(row.getObject("member_id", UUID::class.java), row.getString("scopes").split(","),
                    row.getObject("expires_at", OffsetDateTime::class.java).toInstant())
            }, digest(secret)
        ).singleOrNull() ?: return null
        val member = members.findById(grant.memberId) ?: return null
        if (member.status != MemberStatus.ACTIVE || member.kind != MemberKind.HUMAN) return null
        // A caller may narrow the grant. It cannot ask for more than the PAT permits.
        val scopes = requested.ifEmpty { grant.scopes }.distinct()
        if (!grant.scopes.containsAll(scopes) || !grant.expiry.isAfter(Instant.now())) return null
        val jwt = jwtService.issueAccessToken(member, platformRoles(member.id), scopes, grant.expiry)
        return AccessToken.newBuilder().setAccessToken(jwt.tokenValue)
            .setMemberId(member.id.toString()).addAllScopes(scopes)
            .setExpiresAt(requireNotNull(jwt.expiresAt).epochSecond).build()
    }

    private data class Grant(val memberId: UUID, val scopes: List<String>, val expiry: Instant)
}
