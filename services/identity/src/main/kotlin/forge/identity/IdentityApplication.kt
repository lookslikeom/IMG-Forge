// Starts Spring Boot and lets it discover Identity’s services, repositories and configuration.

package forge.identity

import org.springframework.boot.autoconfigure.SpringBootApplication
import org.springframework.boot.runApplication

@SpringBootApplication
class IdentityApplication

fun main(args: Array<String>) {
	runApplication<IdentityApplication>(*args)
}
