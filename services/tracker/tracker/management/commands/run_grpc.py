# Starts Tracker’s gRPC server and registers the task methods used by the Gateway.

from concurrent.futures import ThreadPoolExecutor
import os

import grpc
from django.core.management.base import BaseCommand, CommandError

from forge.tracker.v1.tracker_pb2_grpc import add_TrackerServiceServicer_to_server
from tracker.grpc_service import TrackerGrpcService


class Command(BaseCommand):
    help = "Run Tracker's local gRPC server."

    def handle(self, *args, **options):
        address = os.environ.get("TRACKER_GRPC_ADDRESS", "127.0.0.1:9092")
        # Register the service before opening the local listener.
        server = grpc.server(ThreadPoolExecutor(max_workers=8))
        add_TrackerServiceServicer_to_server(TrackerGrpcService(), server)
        if not server.add_insecure_port(address):
            raise CommandError(f"Could not bind Tracker gRPC to {address}")
        server.start()
        self.stdout.write(f"Tracker gRPC listening on {address}")
        try:
            server.wait_for_termination()
        except KeyboardInterrupt:
            server.stop(grace=5).wait()
