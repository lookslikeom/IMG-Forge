"""Consume review requests and reconcile them with GitHub."""

import os

import pika
from django.core.management.base import BaseCommand
from django.db import connections
from google.protobuf.message import DecodeError

from tracker.management.commands.consume_member_events import quarantine_message
from tracker.review_worker import REVIEW_EVENT_TYPES, REVIEW_QUEUE, decode_review_event, process_review_event


class Command(BaseCommand):
    help = "Mark a linked GitHub draft PR ready when its Forge task enters In Review."

    def handle(self, *args, **options):
        url = os.environ.get("RABBITMQ_URL", "amqp://127.0.0.1:5672/%2F")
        parameters = pika.URLParameters(url)
        parameters.blocked_connection_timeout = 5
        with pika.BlockingConnection(parameters) as connection:
            channel = connection.channel()
            channel.exchange_declare(exchange="forge.events", exchange_type="topic", durable=True)
            channel.queue_declare(queue=REVIEW_QUEUE, durable=True)
            for key in REVIEW_EVENT_TYPES:
                channel.queue_bind(queue=REVIEW_QUEUE, exchange="forge.events", routing_key=key)
            channel.basic_qos(prefetch_count=1)

            def handle_event(channel, method, properties, body):
                try:
                    try:
                        event = decode_review_event(body, method.routing_key)
                    except (DecodeError, ValueError) as error:
                        quarantine_message(url, f"{REVIEW_QUEUE}.invalid", method, properties, body, error)
                    else:
                        outcome = process_review_event(*event)
                        self.stdout.write(f"Review event {event[0]}: {outcome}")
                    channel.basic_ack(delivery_tag=method.delivery_tag)
                finally:
                    # API/DB failures propagate: closing the connection requeues the
                    # unacknowledged delivery. Restart after resolving the failure.
                    connections.close_all()

            channel.basic_consume(queue=REVIEW_QUEUE, on_message_callback=handle_event, auto_ack=False)
            self.stdout.write(f"Listening on {REVIEW_QUEUE}")
            try:
                channel.start_consuming()
            except KeyboardInterrupt:
                channel.stop_consuming()
