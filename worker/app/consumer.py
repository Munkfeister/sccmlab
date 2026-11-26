
import os
import time
import logging

import pika

from app.validation import (
    validate_message,
    MessageValidationError
)

from app.metrics_exporter import (
    MESSAGES_PROCESSED,
    MESSAGES_FAILED,
    MESSAGES_INVALID,
    MESSAGES_DEAD_LETTERED,
    PROCESSING_DURATION,
    set_ready
)


logger = logging.getLogger(__name__)


class RabbitMQConsumer:

    def __init__(self, processor):

        self.processor = processor

        self.host = os.environ.get(
            "RABBITMQ_HOST", "rabbitmq"
        )

        self.port = int(os.environ.get(
            "RABBITMQ_PORT", "5672"
        ))

        self.username = os.environ["RABBITMQ_USER"]

        self.password = os.environ["RABBITMQ_PASSWORD"]

        self.vhost = os.environ.get(
            "RABBITMQ_VHOST", "/"
        )

        self.queue = os.environ.get(
            "RABBITMQ_QUEUE", "metrics"
        )

        self.dlq = os.environ.get(
            "RABBITMQ_DLQ", "metrics.dlq"
        )

        self.prefetch = int(os.environ.get(
            "RABBITMQ_PREFETCH", "10"
        ))

        self.connection = None
        self.channel = None

    # --------------------------------------------------
    # RabbitMQ connection
    # --------------------------------------------------

    def connect(self):

        credentials = pika.PlainCredentials(
            self.username,
            self.password
        )

        parameters = pika.ConnectionParameters(
            host=self.host,
            port=self.port,
            virtual_host=self.vhost,
            credentials=credentials,
            heartbeat=60,
            blocked_connection_timeout=30,
            connection_attempts=3,
            retry_delay=5
        )

        logger.info(
            "Connecting to RabbitMQ at %s:%s",
            self.host,
            self.port
        )

        self.connection = pika.BlockingConnection(
            parameters
        )

        self.channel = self.connection.channel()

        # Verify that the existing queue exists.
        # Do not change its configuration.

        self.channel.queue_declare(
            queue=self.queue,
            passive=True
        )

        # Dedicated durable dead-letter queue.

        self.channel.queue_declare(
            queue=self.dlq,
            durable=True
        )

        # Enable publisher confirmations.

        self.channel.confirm_delivery()

        # Limit unacknowledged messages.

        self.channel.basic_qos(
            prefetch_count=self.prefetch
        )

        logger.info(
            "Connected. Consuming queue: %s",
            self.queue
        )

    # --------------------------------------------------
    # Dead-letter handling
    # --------------------------------------------------

    def send_to_dead_letter_queue(
        self,
        body,
        properties,
        reason
    ):

        headers = {}

        if properties and properties.headers:
            headers.update(properties.headers)

        headers["x-worker-error"] = str(reason)

        dlq_properties = pika.BasicProperties(
            content_type="application/json",
            delivery_mode=2,
            headers=headers
        )

        confirmed = self.channel.basic_publish(
            exchange="",
            routing_key=self.dlq,
            body=body,
            properties=dlq_properties,
            mandatory=True
        )

        if confirmed is False:
            raise Exception(
                "Dead-letter publication was not confirmed"
            )

    # --------------------------------------------------
    # Message processing
    # --------------------------------------------------

    def on_message(
        self,
        channel,
        method,
        properties,
        body
    ):

        started = time.time()

        try:

            # ------------------------------------------
            # Validate incoming message
            # ------------------------------------------

            try:

                message = validate_message(body)

            except MessageValidationError as error:

                MESSAGES_INVALID.inc()

                logger.error(
                    "Invalid message received: %s",
                    error
                )

                try:

                    self.send_to_dead_letter_queue(
                        body,
                        properties,
                        error
                    )

                    channel.basic_ack(
                        delivery_tag=method.delivery_tag
                    )

                    MESSAGES_DEAD_LETTERED.inc()

                    logger.warning(
                        "Invalid message moved to %s",
                        self.dlq
                    )

                except Exception:

                    logger.exception(
                        "Unable to dead-letter invalid message"
                    )

                    channel.basic_nack(
                        delivery_tag=method.delivery_tag,
                        requeue=True
                    )

                return

            # ------------------------------------------
            # Process valid message
            # ------------------------------------------

            try:

                self.processor.process(message)

                # Acknowledge only after processing.

                channel.basic_ack(
                    delivery_tag=method.delivery_tag
                )

                # Count successful processing.

                MESSAGES_PROCESSED.inc()

                logger.info(
                    "Message successfully processed: server=%s",
                    message.get("server", "unknown")
                )

            except Exception:

                MESSAGES_FAILED.inc()

                logger.exception(
                    "Message processing failed"
                )

                # Requeue for a later attempt.

                channel.basic_nack(
                    delivery_tag=method.delivery_tag,
                    requeue=True
                )

        finally:

            PROCESSING_DURATION.observe(
                time.time() - started
            )

    # --------------------------------------------------
    # Consumer startup
    # --------------------------------------------------

    def consume(self):

        self.connect()

        self.channel.basic_consume(
            queue=self.queue,
            on_message_callback=self.on_message,
            auto_ack=False
        )

        set_ready(True)

        logger.info(
            "Worker ready. Waiting for messages"
        )

        try:

            self.channel.start_consuming()

        finally:

            set_ready(False)

    # --------------------------------------------------
    # Reconnection loop
    # --------------------------------------------------

    def run(self):

        while True:

            try:

                self.consume()

            except KeyboardInterrupt:

                logger.info(
                    "Worker shutdown requested"
                )

                set_ready(False)

                break

            except Exception:

                logger.exception(
                    "RabbitMQ connection or consumer failure"
                )

                set_ready(False)

                try:

                    if self.connection and self.connection.is_open:
                        self.connection.close()

                except Exception:
                    pass

                logger.info(
                    "Retrying RabbitMQ connection in 10 seconds"
                )

                time.sleep(10)
