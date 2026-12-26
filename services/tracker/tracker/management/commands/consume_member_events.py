# Saves member updates or quarantines malformed messages before acknowledging each delivery.

import os
from threading import Event

import pika
from django.core.management.base import BaseCommand, CommandError
from django.db import connections
from google.protobuf.message import DecodeError

from tracker.member_events import apply_member_event, decode_member_update


def quarantine_message(url, queue, method, properties, body, error):
    # Keep the shared queue declaration compatible with Identity. Confirm the copy before ACK.
    parameters = pika.URLParameters(url)
    parameters.blocked_connection_timeout = 5
    with pika.BlockingConnection(parameters) as publisher:
        channel = publisher.channel()
        channel.queue_declare(queue=queue, durable=True)
        channel.confirm_delivery()
        channel.basic_publish(
            exchange="", routing_key=queue, body=body, mandatory=True,
            properties=pika.BasicProperties(
                delivery_mode=2, message_id=properties.message_id,
                correlation_id=properties.correlation_id,
                headers={"reason": str(error), "original_routing_key": method.routing_key},
            ),
        )


class Command(BaseCommand):
    help = "Listen for member updates and acknowledge them after committing the cache."
    queue_name = "forge.tracker.members"

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="Stop after one delivery.")

    def handle(self, *args, **options):
        finished = Event()
        failure = None

        def handle_member_event(channel, method, properties, body):
            nonlocal failure
            try:
                try:
                    if method.routing_key != "member.updated":
                        raise ValueError("Unexpected routing key.")
                    event_id, card = decode_member_update(body)
                except (DecodeError, ValueError) as error:
                    quarantine_message(url, quarantine_queue, method, properties, body, error)
                    channel.basic_ack(delivery_tag=method.delivery_tag)
                    self.stdout.write(f"Quarantined delivery {method.delivery_tag} in {quarantine_queue}: {error}")
                    return
                self.stdout.write(f"Received {event_id}, redelivered={method.redelivered}")
                # The transaction commits before we acknowledge this delivery on its channel.
                outcome = apply_member_event(event_id, card)
                self.stdout.write(f"Committed {event_id}: {card.display_name}, version {card.version} ({outcome})")
                channel.basic_ack(delivery_tag=method.delivery_tag)
                self.stdout.write(f"Sent basic_ack for delivery tag {method.delivery_tag}")
            # Let the command close the connection so RabbitMQ can requeue an unacknowledged delivery.
            except Exception as error:
                failure = error
            finally:
                connections.close_all()
                if failure or options["once"]:
                    finished.set()

        url = os.environ.get("RABBITMQ_URL", "amqp://127.0.0.1:5672/%2F")
        connection = pika.Connection(pika.URLParameters(url))
        try:
            channel = connection.channel()
            quarantine_queue = f"{self.queue_name}.invalid"
            # A fresh install can start the consumer before Identity publishes its first event.
            if self.queue_name == "forge.tracker.members":
                channel.exchange_declare(exchange="forge.events", exchange_type="topic", durable=True)
                channel.queue_declare(queue=self.queue_name, durable=True)
                channel.queue_bind(queue=self.queue_name, exchange="forge.events", routing_key="member.updated")
            # Limit this consumer to one outstanding delivery at a time.
            channel.basic_qos(prefetch_count=1)
            channel.basic_consume(
                queue=self.queue_name,
                on_message_callback=handle_member_event,
                auto_ack=False,
            )
            self.stdout.write(f"Listening on {self.queue_name}")
            while not finished.wait(timeout=1):
                if not connection.is_open or not channel.is_open:
                    raise CommandError("RabbitMQ disconnected.")
            if failure:
                raise CommandError(f"Could not process member event: {failure}") from failure
        except KeyboardInterrupt:
            self.stdout.write("Stopped member consumer.")
        finally:
            connection.close()
