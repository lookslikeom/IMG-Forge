// Sets up RabbitMQ connections, publisher confirmations and the queue for Tracker’s member updates.

package forge.identity

import org.springframework.amqp.core.BindingBuilder
import org.springframework.amqp.core.Queue
import org.springframework.amqp.core.TopicExchange
import org.springframework.amqp.rabbit.connection.CachingConnectionFactory
import org.springframework.amqp.rabbit.core.RabbitAdmin
import org.springframework.amqp.rabbit.core.RabbitTemplate
import org.springframework.beans.factory.annotation.Value
import org.springframework.context.annotation.Bean
import org.springframework.context.annotation.Configuration
import org.springframework.context.annotation.Profile
import org.springframework.scheduling.annotation.EnableScheduling

@Configuration
@EnableScheduling
@Profile("!update-profile & !issue-token & !seed-members & !manage-pat")
class EventConfiguration {
    @Bean
    // Use correlated confirmations to match each broker response to its event.
    fun rabbitConnection(
        @Value("\${spring.rabbitmq.host}") host: String,
        @Value("\${spring.rabbitmq.port}") port: Int,
        @Value("\${spring.rabbitmq.username}") username: String,
        @Value("\${spring.rabbitmq.password}") password: String
    ) = CachingConnectionFactory(host, port).apply {
        setUsername(username)
        setPassword(password)
        setConnectionTimeout(5000)
        setPublisherConfirmType(CachingConnectionFactory.ConfirmType.CORRELATED)
        setPublisherReturns(true)
    }

    @Bean
    fun rabbitAdmin(connection: CachingConnectionFactory) = RabbitAdmin(connection)

    @Bean
    fun rabbitTemplate(connection: CachingConnectionFactory) = RabbitTemplate(connection).apply {
        setMandatory(true)
    }

    @Bean
    // The durable queue can hold profile updates while Tracker’s consumer is offline.
    fun eventsExchange() = TopicExchange("forge.events")

    @Bean
    fun trackerMemberQueue() = Queue("forge.tracker.members", true)

    @Bean
    fun memberUpdates() = BindingBuilder.bind(trackerMemberQueue())
        .to(eventsExchange()).with("member.updated")
}
