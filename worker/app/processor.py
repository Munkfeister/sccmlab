
import logging

from app.metrics_exporter import record_message


logger = logging.getLogger(__name__)


class MetricsProcessor:

    def process(self, message):
        raise NotImplementedError(
            "Processor must implement process()"
        )


class PrometheusProcessor(MetricsProcessor):

    def process(self, message):

        record_message(message)

        logger.info(
            "Processed metrics for %s: CPU=%s%% MEMORY=%s%% DISK=%s%%",
            message["server"],
            message["metrics"]["cpu"],
            message["metrics"]["memory"],
            message["metrics"]["disk"]
        )


def create_processor(processor_type):

    if processor_type == "prometheus":

        return PrometheusProcessor()

    raise ValueError(
        "Unsupported processor type: {}".format(processor_type)
    )
