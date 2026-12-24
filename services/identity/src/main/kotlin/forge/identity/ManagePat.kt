// Provide a local operator command for issuing and revoking a mentor’s MCP credential.

package forge.identity

import org.springframework.boot.ApplicationArguments
import org.springframework.boot.ApplicationRunner
import org.springframework.context.annotation.Profile
import org.springframework.stereotype.Component
import org.springframework.transaction.annotation.Transactional
import java.nio.file.Files
import java.nio.file.Path
import java.nio.file.attribute.PosixFilePermissions
import java.util.UUID

@Component
@Profile("manage-pat")
class ManagePat(private val tokens: PersonalTokens) : ApplicationRunner {
    @Transactional
    override fun run(args: ApplicationArguments) {
        fun option(key: String) = args.getOptionValues(key)?.singleOrNull()
        val id = UUID.fromString(requireNotNull(option("member-id")))
        val file = Path.of(requireNotNull(option("token-file")))
        when (option("action")) {
            "create" -> {
                val scopes = requireNotNull(option("scopes")).split(",")
                val token = tokens.create(id, option("name") ?: "Forge MCP", scopes, option("days")?.toLong() ?: 7)
                // Write the secret exactly once. A failed write rolls back the database grant.
                val mode = PosixFilePermissions.asFileAttribute(PosixFilePermissions.fromString("rw-------"))
                Files.createFile(file, mode)
                Files.writeString(file, token)
                println("Saved the personal token in ${file.toAbsolutePath()}")
            }
            "revoke" -> {
                tokens.revoke(id, Files.readString(file).trim())
                println("Personal token revoked")
            }
            else -> error("Use --action=create or --action=revoke")
        }
    }
}
