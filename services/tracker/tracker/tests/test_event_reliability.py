# Tests malformed deliveries and recovery after a crash between commit and acknowledgement.

import os
import signal
import subprocess
import sys
import time
from io import StringIO
from threading import Timer
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

import pika
from pika.adapters.thread_safe_connection import Channel
from django.core.management import call_command
from django.db import connection
from django.test import TransactionTestCase

from forge.events.v1.events_pb2 import EventEnvelope
from forge.identity.v1 import identity_pb2
from tracker.management.commands import consume_member_events
from tracker.models import MemberCache, ProcessedEvent


def crash_consumer(queue):
    # This runs in a child process. Leave the real database write intact.
    apply = consume_member_events.apply_member_event

    def stop_after_commit(event_id, card):
        outcome = apply(event_id, card)
        print(f"Committed {event_id} ({outcome}); stopping before basic_ack", flush=True)
        os.kill(os.getpid(), signal.SIGKILL)

    command = consume_member_events.Command()
    command.queue_name = queue
    with patch.object(consume_member_events, "apply_member_event", stop_after_commit):
        call_command(command, once=True)


@skipUnless(os.environ.get("FORGE_EVENT_TEST") == "1", "Requires a local RabbitMQ broker")
class EventReliabilityTest(TransactionTestCase):
    def test_bad_message_then_valid_update(self):
        url = "amqp://127.0.0.1:5672/%2F"
        broker = pika.Connection(pika.URLParameters(url))
        self.addCleanup(broker.close)
        channel = broker.channel()
        queue = f"forge.test.members.{uuid4()}"
        invalid = f"{queue}.invalid"
        channel.queue_declare(queue=queue, durable=True)
        self.addCleanup(channel.queue_delete, queue)
        self.addCleanup(channel.queue_delete, invalid)
        exchange = f"{queue}.events"
        channel.exchange_declare(exchange=exchange, exchange_type="topic", auto_delete=True)
        channel.queue_bind(queue=queue, exchange=exchange, routing_key="member.updated")
        card = identity_pb2.MemberCard(
            member_id=str(uuid4()), handle="sample", display_name="Test Member",
            kind=identity_pb2.MEMBER_KIND_HUMAN, status=identity_pb2.MEMBER_STATUS_ACTIVE, version=3,
        )
        event = EventEnvelope(
            event_id=str(uuid4()), event_type="member.updated", schema_version=1,
            subject_id=card.member_id, correlation_id=str(uuid4()),
        )
        event.payload.Pack(card)
        bad = b"\xff"
        for body in (bad, event.SerializeToString()):
            channel.basic_publish(exchange=exchange, routing_key="member.updated", body=body)
        self.assertEqual(channel.queue_declare(queue=queue, passive=True).method.message_count, 2)
        print(f"RabbitMQ: {queue} has 2 ready (malformed, valid)", flush=True)

        # Run the normal listener until both acknowledgements arrive, then stop it cleanly.
        command = consume_member_events.Command()
        command.queue_name = queue
        output = StringIO()
        finished = consume_member_events.Event()
        ack = Channel.basic_ack
        deliveries = []

        def stop_after_two(channel, delivery_tag, **options):
            ack(channel, delivery_tag, **options)
            deliveries.append(delivery_tag)
            if len(deliveries) == 2:
                finished.set()

        timeout = Timer(10, finished.set)
        self.addCleanup(timeout.cancel)
        timeout.start()
        with (
            patch.dict(os.environ, {"RABBITMQ_URL": url}),
            patch.object(consume_member_events, "Event", return_value=finished),
            patch.object(Channel, "basic_ack", stop_after_two),
        ):
            call_command(command, stdout=output)
        print(output.getvalue(), end="")
        self.assertEqual(deliveries, [1, 2])
        ready = channel.queue_declare(queue=queue, passive=True).method.message_count
        quarantined = channel.queue_declare(queue=invalid, passive=True).method.message_count
        self.assertEqual((ready, quarantined), (0, 1))
        _, properties, body = channel.basic_get(queue=invalid, auto_ack=True)
        self.assertEqual(body, bad)
        self.assertEqual(properties.headers["original_routing_key"], "member.updated")
        print(f"RabbitMQ: ready={ready}, quarantined={quarantined}, original bytes={body!r}")
        saved = MemberCache.objects.get()
        processed = ProcessedEvent.objects.get()
        self.assertEqual((str(saved.member_id), saved.display_name, saved.version),
                         (card.member_id, card.display_name, card.version))
        self.assertEqual(str(processed.event_id), event.event_id)
        print(f"PostgreSQL: member_cache={saved.member_id}, {saved.display_name}, v{saved.version}; "
              f"processed_event={processed.event_id}")

    def wait_for_delivery(self, channel, queue):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            ready = channel.queue_declare(queue=queue, passive=True).method.message_count
            if ready:
                self.assertEqual(ready, 1)
                return
            time.sleep(0.05)
        self.fail("Expected a message in the test queue.")

    def test_crash_after_commit(self):
        broker = pika.Connection(pika.ConnectionParameters("127.0.0.1"))
        self.addCleanup(broker.close)
        channel = broker.channel()
        exchange = f"forge.i13.{uuid4()}"
        channel.exchange_declare(exchange=exchange, exchange_type="topic", auto_delete=True)
        queue = channel.queue_declare(queue="", durable=True, arguments={"x-expires": 60000}).method.queue
        self.addCleanup(channel.queue_delete, queue)
        channel.queue_bind(queue=queue, exchange=exchange, routing_key="member.updated")

        card = identity_pb2.MemberCard(
            member_id=str(uuid4()), handle="i13-sample", display_name="Test Member",
            kind=identity_pb2.MEMBER_KIND_HUMAN, status=identity_pb2.MEMBER_STATUS_ACTIVE,
            version=2,
        )
        event = EventEnvelope(
            event_id=str(uuid4()), event_type="member.updated", schema_version=1,
            subject_id=card.member_id, correlation_id=str(uuid4()),
        )
        event.occurred_at.GetCurrentTime()
        event.payload.Pack(card)
        channel.basic_publish(exchange=exchange, routing_key=event.event_type, body=event.SerializeToString())
        self.wait_for_delivery(channel, queue)
        print(f"Queue {queue}: 1 ready before delivery", flush=True)

        # Point the child at Django’s temporary test database so its committed rows are visible to this test.
        child = subprocess.run(
            [sys.executable, "-u", "-c",
             "import django, sys; django.setup(); "
             "from tracker.tests.test_event_reliability import crash_consumer; crash_consumer(sys.argv[1])",
             queue],
            env={**os.environ, "TRACKER_DB_NAME": connection.settings_dict["NAME"],
                 "RABBITMQ_URL": "amqp://127.0.0.1:5672/%2F"},
            timeout=15,
        )
        self.assertEqual(child.returncode, -signal.SIGKILL)
        self.wait_for_delivery(channel, queue)
        print("After crash: 1 ready", flush=True)
        # Check the committed records from a different process after the crash.
        saved = MemberCache.objects.get(member_id=card.member_id)
        processed = ProcessedEvent.objects.get(event_id=event.event_id)
        self.assertEqual((saved.display_name, saved.version), ("Test Member", 2))
        print(f"PostgreSQL: {saved.member_id}, {saved.display_name}, v{saved.version}; "
              f"event {processed.event_id} at {processed.processed_at}", flush=True)

        command = consume_member_events.Command()
        command.queue_name = queue
        # Run a fresh consumer and check that redelivery skips the cache write.
        output = StringIO()
        with patch.dict(os.environ, {"RABBITMQ_URL": "amqp://127.0.0.1:5672/%2F"}):
            with patch("tracker.member_events.save_if_newer") as save:
                call_command(command, once=True, stdout=output)
                save.assert_not_called()
        print(output.getvalue(), end="")
        self.assertIn("redelivered=True", output.getvalue())
        self.assertIn("(duplicate)", output.getvalue())
        self.assertIn("Sent basic_ack", output.getvalue())
        self.assertEqual(channel.queue_declare(queue=queue, passive=True).method.message_count, 0)
        self.assertEqual(MemberCache.objects.count(), 1)
        self.assertEqual(ProcessedEvent.objects.count(), 1)
        self.assertEqual(ProcessedEvent.objects.get().processed_at, processed.processed_at)
        print("After acknowledgement: 0 ready, 1 cached card, 1 processed event, 0 repeat writes")
