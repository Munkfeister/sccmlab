
import os
import sys
import logging

from app.consumer import RabbitMQConsumer
from app.processor import create_processor
from app.metrics_exporter import start_exporter


def configure_logging():

    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO").upper(),
        format=(
            "%(asctime)s %(levelname)s "
            "%(name)s - %(message)s"
        ),
        stream=sys.stdout
    )


def main():

    configure_logging()

    logger = logging.getLogger(__name__)

    logger.info("Starting Metrics Worker")

    processor_type = os.environ.get(
        "PROCESSOR_TYPE", "prometheus"
    ).lower()

    prometheus_port = int(os.environ.get(
        "PROMETHEUS_PORT", "8000"
    ))

    exporter = start_exporter(prometheus_port)

    processor = create_processor(processor_type)

    logger.info(
        "Selected processor: %s",
        processor_type
    )

    consumer = RabbitMQConsumer(processor)

    try:

        consumer.run()

    finally:

        logger.info("Stopping Metrics Worker")

        exporter.shutdown()


if __name__ == "__main__":

    main()
