// Issues a development access token for an existing member and saves it in a private file.

package forge.identity

import org.springframework.boot.ApplicationArguments
import org.springframework.boot.ApplicationRunner
import org.springframework.context.annotation.Profile
import org.springframework.stereotype.Component
import java.nio.channels.Channels
import java.nio.file.Files
import java.nio.file.Path
import java.nio.file.StandardOpenOption
import java.nio.file.attribute.PosixFilePermissions
import java.util.UUID

@Component
@Profile("issue-token")
class IssueToken(
    private val members: MemberRepository,
    private val jwtService: JwtService,
    private val credentials: PersonalTokens
) : ApplicationRunner {
    override fun run(args: ApplicationArguments) {
        val memberId = UUID.fromString(requireNotNull(args.getOptionValues("member-id")?.singleOrNull()) {
            "Provide --member-id=<UUID>"
        })
        val tokenFile = Path.of(requireNotNull(args.getOptionValues("token-file")?.singleOrNull()) {
            "Provide --token-file=<new file path>"
        })

        val member = requireNotNull(members.findById(memberId)) { "Member does not exist" }
        val token = jwtService.issueAccessToken(member, credentials.platformRoles(memberId))

        // Create a new file readable only by the current user and refuse to overwrite an existing file.
        val permissions = PosixFilePermissions.asFileAttribute(PosixFilePermissions.fromString("rw-------"))
        Files.newByteChannel(
            tokenFile,
            setOf(StandardOpenOption.CREATE_NEW, StandardOpenOption.WRITE),
            permissions
        ).use { channel ->
            Channels.newWriter(channel, Charsets.UTF_8).use { writer ->
                writer.write(token.tokenValue)
            }
        }

        println("Issued access token for ${member.handle} (${member.id})")
        println("Expires at ${token.expiresAt}")
        println("Token saved to ${tokenFile.toAbsolutePath()}")
    }
}
