# Deliver committed task events to RabbitMQ and retain any event that could not be routed.

import os
import time
from threading import Event

import pika
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from forge.events.v1.events_pb2 import EventEnvelope
from tracker.models import OutboxEvent


EXCHANGE = "forge.events"
BINDINGS = {
    "forge.chat.tasks": ["task.created", "task.handed_off"],
    "forge.ai.tasks": ["task.created"],
    "forge.tracker.review": ["task.submitted_for_review", "task.approved", "task.pull_request_changed"],
}


class Command(BaseCommand):
    help = "Publish Tracker’s pending task events. Use --once to drain the current outbox and exit."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true")

    def handle(self, *args, **options):
        url = os.environ.get("RABBITMQ_URL", "amqp://127.0.0.1:5672/%2F")
        while True:
            try:
                self.publish(url, options["once"])
                return
            except KeyboardInterrupt:
                return
            except (pika.exceptions.AMQPError, TimeoutError, OSError, CommandError) as error:
                if options["once"]:
                    raise CommandError("Could not confirm publication. Events remain pending.") from error
                self.stderr.write("RabbitMQ unavailable. Retrying pending events in five seconds.")
                time.sleep(5)

    def publish(self, url, once):
        parameters = pika.URLParameters(url)
        parameters.blocked_connection_timeout = 5
        broker = pika.Connection(parameters)
        try:
            channel = broker.channel()
            channel.exchange_declare(exchange=EXCHANGE, exchange_type="topic", durable=True)
            for queue, keys in BINDINGS.items():
                channel.queue_declare(queue=queue, durable=True)
                for key in keys:
                    channel.queue_bind(queue=queue, exchange=EXCHANGE, routing_key=key)

            # The broker returns an unroutable message before confirming its publication.
            confirmed = Event()
            returned = Event()
            accepted = Event()

            def confirm(frame):
                if isinstance(frame.method, pika.spec.Basic.Ack):
                    accepted.set()
                confirmed.set()

            channel.add_on_return_callback(lambda *args: returned.set())
            channel.confirm_delivery(confirm)
            while True:
                confirmed.clear()
                returned.clear()
                accepted.clear()
                with transaction.atomic():
                    row = OutboxEvent.objects.select_for_update(skip_locked=True).filter(
                        published_at=None
                    ).order_by("created_at", "event_id").first()
                    if row:
                        event = EventEnvelope.FromString(bytes(row.envelope))
                        channel.basic_publish(
                            exchange=EXCHANGE, routing_key=row.event_type, body=bytes(row.envelope),
                            mandatory=True, properties=pika.BasicProperties(
                                content_type="application/protobuf", delivery_mode=2,
                                message_id=str(row.event_id), correlation_id=event.correlation_id,
                            ),
                        )
                        if not confirmed.wait(5) or not accepted.is_set() or returned.is_set():
                            raise CommandError("Task event did not reach a queue.")
                        row.published_at = timezone.now()
                        row.save(update_fields=["published_at"])
                        self.stdout.write(f"Published {row.event_type} {row.event_id}")
                if not row:
                    if once:
                        return
                    if not broker.is_open or not channel.is_open:
                        raise CommandError("RabbitMQ disconnected.")
                    time.sleep(2)
        finally:
            if broker.is_open:
                broker.close()
