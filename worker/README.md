kubectl create secret generic grafana-credentials \
  --from-literal=admin-password='CHANGE-THIS-PASSWORD'

kubectl apply -f kubernetes/worker.yaml
kubectl apply -f kubernetes/prometheus.yaml
kubectl apply -f kubernetes/grafana.yaml

# Metrics Worker

## Overview

The Metrics Worker consumes infrastructure metrics messages from
RabbitMQ and processes them using a configurable backend.

The initial implementation uses Prometheus to expose server
metrics for collection and visualisation through Grafana.

The worker is designed to run in Kubernetes using a Red Hat
Universal Base Image (UBI) Python container.

## Architecture

    Windows / Linux Collectors
              |
              v
        Apache Reverse Proxy
              |
              v
           Metrics API
              |
              v
           RabbitMQ
          Queue: metrics
              |
              v
        Python Metrics Worker
              |
              v
           Prometheus
              |
              v
            Grafana

## Features

- RabbitMQ message consumption
- JSON message validation
- Manual message acknowledgements
- Dead-letter handling for invalid messages
- Automatic RabbitMQ reconnection
- Prometheus metrics exporter
- Worker health and readiness endpoints
- Replaceable processing backend
- Structured application logging
- Kubernetes liveness and readiness probes

## Requirements

- Kubernetes
- RabbitMQ
- Python 3.12 container image
- Red Hat UBI 9
- Prometheus
- Grafana

## Project structure

    metrics-worker/
    ├── Dockerfile
    ├── requirements.txt
    ├── README.md
    ├── app/
    │   ├── __init__.py
    │   ├── main.py
    │   ├── consumer.py
    │   ├── processor.py
    │   ├── validation.py
    │   └── metrics_exporter.py
    └── kubernetes/
        ├── worker.yaml
        ├── prometheus.yaml
        └── grafana.yaml

## Configuration

Configuration is provided through environment variables.

### RabbitMQ

| Variable | Default | Description |
|---|---|---|
| RABBITMQ_HOST | rabbitmq | RabbitMQ service |
| RABBITMQ_PORT | 5672 | RabbitMQ port |
| RABBITMQ_USER | Required | RabbitMQ username |
| RABBITMQ_PASSWORD | Required | RabbitMQ password |
| RABBITMQ_VHOST | / | RabbitMQ virtual host |
| RABBITMQ_QUEUE | metrics | Source queue |
| RABBITMQ_DLQ | metrics.dlq | Dead-letter queue |
| RABBITMQ_PREFETCH | 10 | Maximum unacknowledged messages |

### Processing

| Variable | Default | Description |
|---|---|---|
| PROCESSOR_TYPE | prometheus | Processing backend |

Supported initial backend:

    prometheus

### Prometheus

| Variable | Default | Description |
|---|---|---|
| PROMETHEUS_PORT | 8000 | Exporter HTTP port |

### Logging

| Variable | Default | Description |
|---|---|---|
| LOG_LEVEL | INFO | Logging verbosity |

## RabbitMQ integration

The worker connects to the existing RabbitMQ service.

It uses the Kubernetes Secret:

    rabbitmq-credentials

Expected Secret keys:

    username
    password

The worker consumes messages from:

    metrics

The source queue is checked using passive declaration.
The worker does not recreate or modify its configuration.

### Acknowledgements

Manual acknowledgements are enabled.

Successful processing:

    ACK

Invalid messages:

    Publish to metrics.dlq
    Confirm publication
    ACK original message

Temporary processing failure:

    NACK and requeue

The initial implementation uses unlimited requeueing for
temporary processing failures.

Production deployments should introduce bounded retries
and a retry queue before dead-lettering persistently
failing messages.

### Dead-letter queue

The worker creates:

    metrics.dlq

The queue is durable.

Invalid messages are sent there together with an
x-worker-error header.

The original message is acknowledged only after the
dead-letter publication is confirmed.

The dead-letter queue should be monitored and periodically
reviewed.

## Message format

The worker expects the following structure:

    {
        "id": "unique-guid",
        "timestamp": "2026-11-17T09:00:00Z",
        "server": "WINDOWS01",
        "metrics": {
            "cpu": 25.4,
            "memory": 62.1,
            "disk": 71.8
        },
        "received_at": "2026-11-17T09:00:02Z"
    }

The following fields are required:

- id
- timestamp
- server
- metrics
- received_at

Metric values must be numeric and between 0 and 100.

## Processing backend

The worker separates message consumption from message processing.

The processor is selected through:

    PROCESSOR_TYPE

The initial implementation supports:

    prometheus

Future implementations can include:

    database
    api

The RabbitMQ consumer should not need to change when
additional processors are introduced.

## Prometheus exporter

The worker exposes the following HTTP endpoints.

| Endpoint | Purpose |
|---|---|
| /metrics | Prometheus metrics |
| /healthz | Liveness check |
| /readyz | Readiness check |

### Infrastructure metrics

| Metric | Description |
|---|---|
| server_cpu_usage_percent | CPU utilisation |
| server_memory_usage_percent | Memory utilisation |
| server_disk_usage_percent | Disk utilisation |
| server_last_seen_timestamp | Last received server metrics timestamp |

All infrastructure metrics include a server label.

### Worker metrics

| Metric | Description |
|---|---|
| metrics_messages_processed_total | Successfully processed messages |
| metrics_messages_failed_total | Processing failures |
| metrics_messages_invalid_total | Invalid messages |
| metrics_messages_dead_lettered_total | Dead-lettered messages |
| metrics_processing_duration_seconds | Processing duration |
| metrics_last_message_timestamp | Last received message |
| metrics_worker_ready | Worker readiness state |

## Prometheus

Prometheus scrapes the worker every 15 seconds.

Target:

    metrics-worker:8000

Prometheus stores historical metrics using persistent storage.

The initial retention period is 15 days.

The worker's infrastructure gauges represent the latest
received value for each server.

They are held in memory and are lost when the worker restarts.

Prometheus therefore records periodic samples of those
values rather than providing durable storage of every
individual RabbitMQ event.

For the initial demonstration, one worker replica is
recommended.

## Grafana

Grafana uses Prometheus as its default data source.

The initial dashboard is:

    Infrastructure Overview

It includes:

- CPU utilisation
- Memory utilisation
- Disk utilisation
- Seconds since last server report
- Successfully processed messages
- Processing failures
- Invalid messages

The dashboard is provisioned through a Kubernetes ConfigMap.

The initial Grafana deployment does not include persistent
storage for manual UI changes. Provisioned dashboards
will be recreated from their ConfigMap.

## Deployment

Update the worker image in:

    kubernetes/worker.yaml

Create the Grafana password Secret:

    kubectl create secret generic grafana-credentials \
      --from-literal=admin-password='CHANGE-THIS-PASSWORD'

Deploy the worker:

    kubectl apply -f kubernetes/worker.yaml

Deploy Prometheus:

    kubectl apply -f kubernetes/prometheus.yaml

Deploy Grafana:

    kubectl apply -f kubernetes/grafana.yaml

Check deployment status:

    kubectl get pods

Check worker logs:

    kubectl logs deployment/metrics-worker -f

## Accessing Grafana

Forward the Grafana service:

    kubectl port-forward svc/grafana 3000:3000

Open:

    http://localhost:3000

Username:

    admin

Password:

    Value stored in grafana-credentials

## Accessing Prometheus

Forward the Prometheus service:

    kubectl port-forward svc/prometheus 9090:9090

Open:

    http://localhost:9090

Example query:

    server_cpu_usage_percent

## Troubleshooting

### Worker cannot connect to RabbitMQ

Check:

- RabbitMQ pod status.
- RabbitMQ Service name.
- Kubernetes namespace.
- RabbitMQ credentials Secret.
- Virtual host.
- Network policies.
- RabbitMQ logs.

### Queue does not exist

Check:

    kubectl exec deployment/metrics-worker -- \
      python -c "import os; print(os.environ.get('RABBITMQ_QUEUE'))"

Verify that the API is publishing to the expected queue.

### Invalid messages

Check:

    kubectl logs deployment/metrics-worker

Inspect:

    metrics.dlq

### Prometheus cannot scrape the worker

Check:

- Worker pod readiness.
- Worker Service.
- Port 8000.
- Prometheus scrape configuration.
- Network policies.

Test the endpoint:

    kubectl port-forward svc/metrics-worker 8000:8000

Then open:

    http://localhost:8000/metrics

### Grafana dashboard is empty

Check:

- Prometheus is running.
- Prometheus has a healthy scrape target.
- Messages have been processed.
- The Prometheus data source is configured.
- The dashboard time range includes the data.

## Operational considerations

- RabbitMQ messages are acknowledged after successful processing.
- Invalid messages are sent to the dead-letter queue.
- Temporary processing errors are requeued.
- Duplicate messages are possible with at-least-once delivery.
- The initial Prometheus processor is in-memory.
- Worker restarts lose the latest in-memory server gauges.
- One worker replica is recommended.
- Prometheus historical data is persisted separately.
- Grafana dashboards are provisioned from Kubernetes configuration.

## Future development

Potential future enhancements:

- PostgreSQL or TimescaleDB storage.
- Downstream API integration.
- Bounded retry queues.
- Message deduplication.
- Worker horizontal scaling.
- RabbitMQ queue monitoring.
- Alerting for missing server reports.
- Dashboard filtering by operating system.
- Persistent Grafana configuration.
- Worker-level tracing and correlation IDs.

## Initial acceptance testing

1. Verify the worker connects to RabbitMQ.
2. Verify it consumes from metrics.
3. Submit a test metrics message.
4. Confirm the message is acknowledged.
5. Confirm the Prometheus gauges update.
6. Confirm Prometheus scrapes the worker.
7. Confirm Grafana displays the metrics.
8. Submit an invalid message.
9. Confirm it appears in metrics.dlq.
10. Restart the worker and verify reconnection.
