// Creates local example accounts for Om, Rahul and the review bot using repeatable IDs.

package forge.identity

import org.springframework.boot.ApplicationArguments
import org.springframework.boot.ApplicationRunner
import org.springframework.context.annotation.Profile
import org.springframework.stereotype.Component
import org.springframework.transaction.annotation.Transactional
import java.util.UUID

@Component
@Profile("seed-members")
class SeedMembers(private val members: MemberRepository) : ApplicationRunner {
    @Transactional
    override fun run(args: ApplicationArguments) {
        val examples = listOf(
            Member(
                id = UUID.fromString("550e8400-e29b-41d4-a716-446655440001"),
                handle = "om",
                displayName = "Om Rishishwar",
                email = "om@example.com",
                status = MemberStatus.ACTIVE
            ),
            Member(
                id = UUID.fromString("550e8400-e29b-41d4-a716-446655440002"),
                handle = "rahul",
                displayName = "Rahul",
                email = "rahul@example.com",
                status = MemberStatus.ACTIVE
            ),
            Member(
                id = UUID.fromString("550e8400-e29b-41d4-a716-446655440003"),
                handle = "pr-review-bot",
                displayName = "PR Review Bot",
                kind = MemberKind.BOT,
                status = MemberStatus.ACTIVE
            )
        )

        for (member in examples) {
            val inserted = members.insertIfAbsent(member)
            val saved = requireNotNull(members.findById(member.id))
            val action = if (inserted) "Created" else "Found"
            println("$action member ${saved.handle}: ${saved.id}")
        }
    }
}
