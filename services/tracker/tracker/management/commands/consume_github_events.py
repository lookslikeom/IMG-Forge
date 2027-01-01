"""Consume verified GitHub events from the durable Tracker queue."""

import os

import pika
from django.core.management.base import BaseCommand
from django.db import connections
from google.protobuf.message import DecodeError

from tracker.github_events import apply_github_pull_request, decode_github_pull_request
from tracker.github_results import RESULT_TYPE, apply_github_result, decode_github_result
from tracker.management.commands.consume_member_events import quarantine_message


class Command(BaseCommand):
    help = "Link GitHub pull requests after verified events arrive from the Gateway."

    def handle(self, *args, **options):
        url = os.environ.get("RABBITMQ_URL", "amqp://127.0.0.1:5672/%2F")
        queue = "forge.tracker.github"
        with pika.BlockingConnection(pika.URLParameters(url)) as connection:
            channel = connection.channel()
            channel.exchange_declare(exchange="forge.events", exchange_type="topic", durable=True)
            channel.queue_declare(queue=queue, durable=True)
            channel.queue_bind(queue=queue, exchange="forge.events", routing_key="github.pull_request")
            channel.queue_bind(queue=queue, exchange="forge.events", routing_key=RESULT_TYPE)
            channel.basic_qos(prefetch_count=1)

            def handle_event(channel, method, properties, body):
                try:
                    try:
                        if method.routing_key == "github.pull_request":
                            args = decode_github_pull_request(body)
                            apply = apply_github_pull_request
                        elif method.routing_key == RESULT_TYPE:
                            args = decode_github_result(body)
                            apply = apply_github_result
                        else:
                            raise ValueError("Unexpected routing key.")
                    except (DecodeError, ValueError) as error:
                        quarantine_message(url, f"{queue}.invalid", method, properties, body, error)
                    else:
                        outcome = apply(*args)
                        self.stdout.write(f"GitHub delivery {args[0]}: {outcome}")
                    # A database commit (or durable quarantine) must precede acknowledgement.
                    channel.basic_ack(delivery_tag=method.delivery_tag)
                finally:
                    connections.close_all()

            channel.basic_consume(queue=queue, on_message_callback=handle_event, auto_ack=False)
            self.stdout.write(f"Listening on {queue}")
            try:
                channel.start_consuming()
            except KeyboardInterrupt:
                channel.stop_consuming()
