
import os
import time
import logging
from collections import defaultdict
from threading import Thread, Event, Lock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from prometheus_client import (
    Gauge,
    Counter,
    Histogram,
    REGISTRY,
    generate_latest,
    CONTENT_TYPE_LATEST,
)

from prometheus_client.core import GaugeMetricFamily


logger = logging.getLogger(__name__)


# --------------------------------------------------
# Configuration
# --------------------------------------------------

RETENTION_SECONDS = int(
    os.environ.get("METRICS_RETENTION_SECONDS", "86400")
)

MAX_SAMPLES_PER_SERVER = int(
    os.environ.get("METRICS_MAX_SAMPLES_PER_SERVER", "10000")
)


# --------------------------------------------------
# Worker operational metrics
# --------------------------------------------------

MESSAGES_PROCESSED = Counter(
    "metrics_messages_processed_total",
    "Successfully processed messages"
)

MESSAGES_FAILED = Counter(
    "metrics_messages_failed_total",
    "Failed message processing attempts"
)

MESSAGES_INVALID = Counter(
    "metrics_messages_invalid_total",
    "Invalid messages received"
)

MESSAGES_DEAD_LETTERED = Counter(
    "metrics_messages_dead_lettered_total",
    "Messages successfully sent to dead-letter queue"
)

PROCESSING_DURATION = Histogram(
    "metrics_processing_duration_seconds",
    "Time spent processing messages"
)

LAST_MESSAGE_TIMESTAMP = Gauge(
    "metrics_last_message_timestamp",
    "Unix timestamp of last message processed by worker"
)

WORKER_READY = Gauge(
    "metrics_worker_ready",
    "Whether the worker is ready to consume messages"
)


# --------------------------------------------------
# Server last-seen metric
# --------------------------------------------------

SERVER_LAST_SEEN = Gauge(
    "server_last_seen_timestamp",
    "Unix timestamp when API received latest server metrics",
    ["server"]
)


# --------------------------------------------------
# In-memory historical metric storage
# --------------------------------------------------

metrics_lock = Lock()

# Structure:
#
# {
#     "server01.example.com": {
#         timestamp_ms: {
#             "cpu": 12.5,
#             "memory": 45.0,
#             "disk": 60.0
#         }
#     }
# }

server_readings = defaultdict(dict)


# --------------------------------------------------
# Readiness state
# --------------------------------------------------

ready_event = Event()


def set_ready(value):

    if value:

        ready_event.set()
        WORKER_READY.set(1)

        logger.info("Worker is ready")

    else:

        ready_event.clear()
        WORKER_READY.set(0)

        logger.info("Worker is not ready")


# --------------------------------------------------
# Timestamp handling
# --------------------------------------------------

def parse_timestamp(value):
    """
    Convert ISO-8601 timestamp to Unix seconds.
    """

    if not value:
        raise ValueError("Missing timestamp")

    if isinstance(value, (int, float)):
        return float(value)

    from datetime import datetime, timezone

    value = value.strip()

    if value.endswith("Z"):
        value = value[:-1] + "+00:00"

    parsed = datetime.fromisoformat(value)

    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)

    return parsed.timestamp()


# --------------------------------------------------
# Storage maintenance
# --------------------------------------------------

def prune_readings(now=None):
    """
    Remove readings older than the retention period.
    """

    if now is None:
        now = time.time()

    cutoff_ms = int(
        (now - RETENTION_SECONDS) * 1000
    )

    with metrics_lock:

        for server in list(server_readings.keys()):

            readings = server_readings[server]

            expired = [
                timestamp
                for timestamp in readings
                if timestamp < cutoff_ms
            ]

            for timestamp in expired:
                del readings[timestamp]

            if not readings:
                del server_readings[server]


# --------------------------------------------------
# Record incoming message
# --------------------------------------------------

def record_message(message):
    """
    Store a metric reading using the API receipt timestamp.

    Prometheus will receive the original timestamp
    rather than the time the worker processes the message.
    """

    server = message["server"]
    metrics = message["metrics"]

    received_at = parse_timestamp(
        message["received_at"]
    )

    timestamp_ms = int(
        received_at * 1000
    )

    reading = {
        "cpu": float(metrics["cpu"]),
        "memory": float(metrics["memory"]),
        "disk": float(metrics["disk"])
    }

    now = time.time()

    with metrics_lock:

        readings = server_readings[server]

        # Avoid conflicting samples with identical
        # Prometheus millisecond timestamps.

        readings[timestamp_ms] = reading

        # Remove expired readings.

        cutoff_ms = int(
            (now - RETENTION_SECONDS) * 1000
        )

        expired = [
            timestamp
            for timestamp in readings
            if timestamp < cutoff_ms
        ]

        for timestamp in expired:
            del readings[timestamp]

        # Enforce per-server memory limit.

        if len(readings) > MAX_SAMPLES_PER_SERVER:

            oldest = sorted(readings.keys())[
                :len(readings) - MAX_SAMPLES_PER_SERVER
            ]

            for timestamp in oldest:
                del readings[timestamp]

        # Update last-seen using API receipt time.

        previous = SERVER_LAST_SEEN.labels(
            server=server
        )._value.get()

        if received_at > previous:

            SERVER_LAST_SEEN.labels(
                server=server
            ).set(received_at)

    # Worker processing time is kept separately.

    LAST_MESSAGE_TIMESTAMP.set(now)

    logger.debug(
        "Stored metrics for %s at %s",
        server,
        received_at
    )


# --------------------------------------------------
# Custom Prometheus collector
# --------------------------------------------------

class HistoricalMetricsCollector:
    """
    Exposes multiple timestamped samples per server.

    Each sample uses the original API receipt timestamp.
    """

    def collect(self):

        cpu_family = GaugeMetricFamily(
            "server_cpu_usage_percent",
            "Server CPU utilisation percentage",
            labels=["server"]
        )

        memory_family = GaugeMetricFamily(
            "server_memory_usage_percent",
            "Server memory utilisation percentage",
            labels=["server"]
        )

        disk_family = GaugeMetricFamily(
            "server_disk_usage_percent",
            "Server disk utilisation percentage",
            labels=["server"]
        )

        # Take a snapshot so the lock is not held while
        # Prometheus serialises the response.

        with metrics_lock:

            snapshot = {
                server: dict(readings)
                for server, readings in server_readings.items()
            }

        now = time.time()

        cutoff_ms = int(
            (now - RETENTION_SECONDS) * 1000
        )

        for server, readings in snapshot.items():

            # Always expose samples in chronological order.

            for timestamp_ms in sorted(readings.keys()):

                if timestamp_ms < cutoff_ms:
                    continue

                reading = readings[timestamp_ms]

                sample_timestamp = timestamp_ms / 1000.0

                cpu_family.add_metric(
                    [server],
                    reading["cpu"],
                    timestamp=sample_timestamp
                )

                memory_family.add_metric(
                    [server],
                    reading["memory"],
                    timestamp=sample_timestamp
                )

                disk_family.add_metric(
                    [server],
                    reading["disk"],
                    timestamp=sample_timestamp
                )

        yield cpu_family
        yield memory_family
        yield disk_family


# Register custom collector.

REGISTRY.register(
    HistoricalMetricsCollector()
)


# --------------------------------------------------
# HTTP exporter
# --------------------------------------------------

class MetricsHandler(BaseHTTPRequestHandler):
    """
    HTTP endpoints for Prometheus and Kubernetes.
    """

    def do_GET(self):

        if self.path == "/metrics":

            output = generate_latest()

            self.send_response(200)

            self.send_header(
                "Content-Type",
                CONTENT_TYPE_LATEST
            )

            self.send_header(
                "Content-Length",
                str(len(output))
            )

            self.end_headers()

            self.wfile.write(output)

        elif self.path == "/healthz":

            self.send_response(200)
            self.end_headers()

            self.wfile.write(b"OK")

        elif self.path == "/readyz":

            if ready_event.is_set():

                self.send_response(200)
                self.end_headers()

                self.wfile.write(b"READY")

            else:

                self.send_response(503)
                self.end_headers()

                self.wfile.write(b"NOT READY")

        else:

            self.send_response(404)
            self.end_headers()

            self.wfile.write(b"NOT FOUND")

    def log_message(self, format, *args):

        logger.debug(
            "HTTP: %s",
            format % args
        )


# --------------------------------------------------
# Exporter startup
# --------------------------------------------------

def start_exporter(port):

    server = ThreadingHTTPServer(
        ("0.0.0.0", port),
        MetricsHandler
    )

    server.daemon_threads = True

    thread = Thread(
        target=server.serve_forever,
        name="prometheus-exporter",
        daemon=True
    )

    thread.start()

    logger.info(
        "Prometheus exporter listening on port %s",
        port
    )

    return server
