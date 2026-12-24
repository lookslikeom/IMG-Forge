# Sends a sample profile update through a temporary RabbitMQ queue and acknowledges it without updating the database.

import os
from uuid import uuid4

import pika
from django.core.management.base import BaseCommand, CommandError

from forge.events.v1.events_pb2 import EventEnvelope
from forge.identity.v1 import identity_pb2


EXCHANGE = "forge.events"
ROUTING_KEY = "member.updated"


def sample_event():
    card = identity_pb2.MemberCard(
        member_id="550e8400-e29b-41d4-a716-446655440001",
        handle="om",
        display_name="Om Rishishwar",
        kind=identity_pb2.MEMBER_KIND_HUMAN,
        status=identity_pb2.MEMBER_STATUS_ACTIVE,
        version=3,
    )
    event = EventEnvelope(
        event_id=str(uuid4()),
        event_type=ROUTING_KEY,
        schema_version=1,
        subject_id=card.member_id,
        correlation_id=str(uuid4()),
    )
    event.occurred_at.GetCurrentTime()
    event.payload.Pack(card)
    return event


class Command(BaseCommand):
    help = "Route and acknowledge a sample member update in a temporary Tracker queue."

    def handle(self, *args, **options):
        url = os.environ.get("RABBITMQ_URL", "amqp://127.0.0.1:5672/%2F")
        try:
            with pika.BlockingConnection(pika.URLParameters(url)) as connection:
                self.run_demo(connection.channel())
        except pika.exceptions.AMQPError as error:
            raise CommandError(f"RabbitMQ demo failed: {type(error).__name__}") from error

    def run_demo(self, channel):
        channel.exchange_declare(exchange=EXCHANGE, exchange_type="topic", durable=True)
        queue = channel.queue_declare(queue="", exclusive=True).method.queue
        channel.queue_bind(exchange=EXCHANGE, queue=queue, routing_key=ROUTING_KEY)
        self.stdout.write(f"Bound {queue} to {EXCHANGE} with {ROUTING_KEY}")

        event = sample_event()
        # Wait for broker confirmation and require a matching queue for this sample.
        channel.confirm_delivery()
        channel.basic_publish(
            exchange=EXCHANGE,
            routing_key=event.event_type,
            body=event.SerializeToString(),
            properties=pika.BasicProperties(
                content_type="application/protobuf",
                message_id=event.event_id,
                correlation_id=event.correlation_id,
            ),
            mandatory=True,
        )
        self.stdout.write(f"Publisher confirmed event {event.event_id}")
        ready = channel.queue_declare(queue=queue, passive=True).method.message_count
        self.stdout.write(f"Before delivery: ready={ready}")
        if ready != 1:
            raise CommandError("Expected one message in the demo queue.")

        # Keep the message unacknowledged while checking its decoded contents.
        delivery, _, body = channel.basic_get(queue=queue, auto_ack=False)
        if delivery is None:
            raise CommandError("No message received.")
        self.stdout.write(
            f"Received from {delivery.exchange} with key {delivery.routing_key}; "
            f"delivery tag={delivery.delivery_tag}, awaiting acknowledgement"
        )
        received = EventEnvelope.FromString(body)
        card = identity_pb2.MemberCard()
        if received != event or not received.payload.Unpack(card):
            raise CommandError("Unexpected event or payload.")
        self.stdout.write(f"Decoded {card.display_name}, version {card.version}, ID {card.member_id}")

        channel.basic_ack(delivery_tag=delivery.delivery_tag)
        ready = channel.queue_declare(queue=queue, passive=True).method.message_count
        self.stdout.write(f"After acknowledgement: ready={ready}")
        if ready:
            raise CommandError("Expected an empty demo queue.")
