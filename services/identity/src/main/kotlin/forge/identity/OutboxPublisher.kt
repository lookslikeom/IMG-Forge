// Publishes pending events to RabbitMQ and records success after the broker confirms routing.

package forge.identity

import org.springframework.amqp.core.Message
import org.springframework.amqp.core.MessageDeliveryMode
import org.springframework.amqp.core.MessageProperties
import org.springframework.amqp.rabbit.connection.CorrelationData
import org.springframework.amqp.rabbit.core.RabbitTemplate
import org.springframework.context.annotation.Profile
import org.springframework.scheduling.annotation.Scheduled
import org.springframework.stereotype.Component
import org.springframework.transaction.annotation.Transactional
import java.util.concurrent.TimeUnit

@Component
@Profile("!update-profile & !issue-token & !seed-members & !manage-pat")
class OutboxPublisher(private val outbox: OutboxRepository, private val rabbit: RabbitTemplate) {
    @Scheduled(fixedDelay = 2000)
    @Transactional(rollbackFor = [Exception::class])
    fun publishNext() {
        // Skip this polling cycle when there is no pending work.
        val event = outbox.nextPending() ?: return
        val properties = MessageProperties().apply {
            contentType = "application/protobuf"
            deliveryMode = MessageDeliveryMode.PERSISTENT
            messageId = event.eventId
            correlationId = event.correlationId
        }
        val confirmation = CorrelationData(event.eventId)
        rabbit.send("forge.events", event.eventType, Message(event.toByteArray(), properties), confirmation)
        // Wait for broker acceptance and check for a returned message before marking publication.
        val result = confirmation.future.get(5, TimeUnit.SECONDS)
        check(result.ack() && confirmation.returned == null) { "Event was not routed: ${event.eventId}" }
        outbox.markPublished(event.eventId)
    }
}
