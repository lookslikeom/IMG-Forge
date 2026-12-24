// Runs a local command to change a member’s display name using the profile service.

package forge.identity

import org.springframework.boot.ApplicationArguments
import org.springframework.boot.ApplicationRunner
import org.springframework.context.annotation.Profile
import org.springframework.stereotype.Component
import java.util.UUID

@Component
@Profile("update-profile")
class UpdateProfile(private val profiles: ProfileService) : ApplicationRunner {
    override fun run(args: ApplicationArguments) {
        val id = UUID.fromString(args.getOptionValues("member-id")?.singleOrNull()
            ?: error("Provide --member-id=<UUID>"))
        val name = args.getOptionValues("display-name")?.singleOrNull()
            ?: error("Provide --display-name=<name>")
        val member = profiles.updateDisplayName(id, name, UUID.randomUUID().toString())
        println("Saved ${member.displayName}, version ${member.version}")
    }
}
