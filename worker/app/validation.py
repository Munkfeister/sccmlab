
import json
import math
from datetime import datetime
from uuid import UUID


REQUIRED_FIELDS = [
    "id",
    "timestamp",
    "server",
    "metrics",
    "received_at",
]

METRIC_FIELDS = [
    "cpu",
    "memory",
    "disk",
]


class MessageValidationError(Exception):
    pass


def validate_timestamp(value, field):

    if not isinstance(value, str):
        raise MessageValidationError(
            "{} must be a string".format(field)
        )

    try:
        datetime.fromisoformat(
            value.replace("Z", "+00:00")
        )
    except (ValueError, TypeError):
        raise MessageValidationError(
            "{} is not a valid ISO timestamp".format(field)
        )


def validate_message(body):

    try:
        message = json.loads(body)
    except (ValueError, TypeError):
        raise MessageValidationError(
            "Message is not valid JSON"
        )

    if not isinstance(message, dict):
        raise MessageValidationError(
            "Message must be a JSON object"
        )

    for field in REQUIRED_FIELDS:
        if field not in message:
            raise MessageValidationError(
                "Missing required field: {}".format(field)
            )

    try:
        UUID(message["id"])
    except (ValueError, TypeError, AttributeError):
        raise MessageValidationError(
            "Invalid message UUID"
        )

    if not isinstance(message["server"], str):
        raise MessageValidationError(
            "Server identity must be a string"
        )

    if not message["server"].strip():
        raise MessageValidationError(
            "Server identity cannot be empty"
        )

    validate_timestamp(message["timestamp"], "timestamp")

    validate_timestamp(message["received_at"], "received_at")

    metrics = message["metrics"]

    if not isinstance(metrics, dict):
        raise MessageValidationError(
            "Metrics must be an object"
        )

    for field in METRIC_FIELDS:

        if field not in metrics:
            raise MessageValidationError(
                "Missing metric: {}".format(field)
            )

        value = metrics[field]

        if isinstance(value, bool):
            raise MessageValidationError(
                "{} must be numeric".format(field)
            )

        try:
            value = float(value)
        except (ValueError, TypeError):
            raise MessageValidationError(
                "{} must be numeric".format(field)
            )

        if not math.isfinite(value):
            raise MessageValidationError(
                "{} must be finite".format(field)
            )

        if value < 0 or value > 100:
            raise MessageValidationError(
                "{} must be between 0 and 100".format(field)
            )

        metrics[field] = value

    return message
