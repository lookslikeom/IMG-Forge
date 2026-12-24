// Checks the member and signs a short-lived access token with Identity’s key.

package forge.identity

import org.springframework.beans.factory.annotation.Value
import org.springframework.context.annotation.Lazy
import org.springframework.security.oauth2.jose.jws.SignatureAlgorithm
import org.springframework.security.oauth2.jwt.JwsHeader
import org.springframework.security.oauth2.jwt.Jwt
import org.springframework.security.oauth2.jwt.JwtClaimsSet
import org.springframework.security.oauth2.jwt.JwtEncoderParameters
import org.springframework.stereotype.Service
import java.time.Instant
import java.util.UUID

@Service
@Lazy
class JwtService(
    private val signingKeys: SigningKeys,
    @Value("\${forge.jwt.issuer}") private val issuer: String,
    @Value("\${forge.jwt.audience}") private val audience: String,
    @Value("\${forge.jwt.lifetime-seconds}") private val lifetimeSeconds: Long
) {
    private val encoder = signingKeys.encoder()

    fun issueAccessToken(
        member: Member,
        platformRoles: List<String> = emptyList(),
        mcpScopes: List<String>? = null,
        patExpiry: Instant? = null
    ): Jwt {
        require(member.status == MemberStatus.ACTIVE) { "Member must be active" }
        require(member.kind == MemberKind.HUMAN) { "Development sign-in requires a human member" }

        val now = Instant.now()
        // A delegated token must expire no later than its parent credential.
        val expires = minOf(now.plusSeconds(lifetimeSeconds), patExpiry ?: Instant.MAX)
        require(expires.isAfter(now)) { "Credential expired" }
        val claims = JwtClaimsSet.builder()
            .issuer(issuer)
            .subject(member.id.toString())
            .audience(listOf(audience))
            .issuedAt(now)
            .expiresAt(expires)
            .id(UUID.randomUUID().toString())
            .claim("platform_roles", platformRoles)
            .apply { if (mcpScopes != null) claim("mcp_scopes", mcpScopes) }
            .build()

        // The key ID lets Tracker select the corresponding public key.
        val header = JwsHeader.with(SignatureAlgorithm.RS256)
            .type("JWT")
            .keyId(signingKeys.keyId)
            .build()

        return encoder.encode(JwtEncoderParameters.from(header, claims))
    }
}
