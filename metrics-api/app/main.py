
import os
import json
import logging
from datetime import datetime, timezone
from uuid import UUID

import aio_pika
from fastapi import FastAPI, HTTPException, Request, status
from pydantic import BaseModel, Field

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("metrics-api")

app = FastAPI(
    title="Metrics API",
    version="1.0.0",
)

rabbitmq_connection = None
rabbitmq_channel = None
rabbitmq_exchange = None

class Metrics(BaseModel):
    cpu: float = Field(ge=0, le=100)
    memory: float = Field(ge=0, le=100)
    disk: float = Field(ge=0, le=100)

class MetricsPayload(BaseModel):
    id: UUID
    timestamp: datetime
    metrics: Metrics

@app.on_event("startup")
async def startup():
    global rabbitmq_connection, rabbitmq_channel, rabbitmq_exchange

    rabbitmq_host = os.getenv("RABBITMQ_HOST", "rabbitmq")
    rabbitmq_user = os.getenv("RABBITMQ_USER", "metrics")
    rabbitmq_password = os.environ["RABBITMQ_PASSWORD"]

    connection_url = (
        f"amqp://{rabbitmq_user}:{rabbitmq_password}"
        f"@{rabbitmq_host}:5672/"
    )

    rabbitmq_connection = await aio_pika.connect_robust(connection_url)

    rabbitmq_channel = await rabbitmq_connection.channel(
        publisher_confirms=True
    )

    rabbitmq_exchange = await rabbitmq_channel.declare_exchange(
        "metrics",
        aio_pika.ExchangeType.DIRECT,
        durable=True,
    )

    await rabbitmq_channel.declare_queue(
        "metrics",
        durable=True,
    )

    queue = await rabbitmq_channel.declare_queue(
        "metrics",
        durable=True,
    )

    await queue.bind(rabbitmq_exchange, routing_key="metrics")
    await rabbitmq_channel.get_exchange("metrics")


@app.on_event("shutdown")
async def shutdown():
    if rabbitmq_connection:
        await rabbitmq_connection.close()


@app.get("/health")
async def health():
    return {"status": "healthy"}


@app.get("/ready")
async def ready():
    if not rabbitmq_connection or rabbitmq_connection.is_closed:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="RabbitMQ unavailable",
        )

    return {"status": "ready"}


@app.post("/api/v1/metrics", status_code=202)
async def submit_metrics(payload: MetricsPayload, request: Request):

    # Supplied by Apache after successful Kerberos authentication.
    server_identity = request.headers.get("X-Authenticated-User")

    if not server_identity:
        raise HTTPException(
            status_code=401,
            detail="Authenticated identity missing",
        )

    message_data = {
        "id": str(payload.id),
        "timestamp": payload.timestamp.isoformat(),
        "server": server_identity,
        "metrics": payload.metrics.model_dump(),
        "received_at": datetime.now(timezone.utc).isoformat(),
    }

    try:
        message = aio_pika.Message(
            body=json.dumps(message_data).encode(),
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
            content_type="application/json",
            message_id=str(payload.id),
        )

        await rabbitmq_exchange.publish(
            message,
            routing_key="metrics",
            mandatory=True,
        )

    except Exception:
        logger.exception("Failed to publish metrics")
        raise HTTPException(
            status_code=503,
            detail="Unable to publish metrics",
        )

    return {
        "status": "accepted",
        "id": str(payload.id),
    }
