# MicroInsight: OpenTelemetry Integration & Ingestion Guide

This document provides copyable, production-ready instrumentation examples for connecting microservices to MicroInsight using the OpenTelemetry standard. All ingestion endpoints require the unified `x-microinsight-api-key` header.

---

## Ingestion Endpoints & Protocol

| Signal  | Path         | Protocol        | Content-Type               | Required Header                   |
|---------|--------------|-----------------|----------------------------|-----------------------------------|
| Traces  | `/v1/traces` | OTLP/HTTP Protobuf | `application/x-protobuf` | `x-microinsight-api-key: <API_KEY>` |
| Metrics | `/v1/metrics`| OTLP/HTTP Protobuf | `application/x-protobuf` | `x-microinsight-api-key: <API_KEY>` |
| Logs    | `/v1/logs`   | OTLP/HTTP Protobuf | `application/x-protobuf` | `x-microinsight-api-key: <API_KEY>` |

---

## 1. Node.js Integration

### Installation
```bash
npm install --save \
  @opentelemetry/sdk-node \
  @opentelemetry/exporter-trace-otlp-proto \
  @opentelemetry/exporter-logs-otlp-proto \
  @opentelemetry/exporter-metrics-otlp-proto \
  @opentelemetry/resources \
  @opentelemetry/semantic-conventions
```

### Instrumentation Script (`instrumentation.js`)
```javascript
const { NodeSDK } = require('@opentelemetry/sdk-node');
const { OTLPTraceExporter } = require('@opentelemetry/exporter-trace-otlp-proto');
const { OTLPMetricExporter } = require('@opentelemetry/exporter-metrics-otlp-proto');
const { PeriodicExportingMetricReader } = require('@opentelemetry/sdk-metrics');
const { Resource } = require('@opentelemetry/resources');
const { SemanticResourceAttributes } = require('@opentelemetry/semantic-conventions');

const apiKey = process.env.MICROINSIGHT_API_KEY || 'pk_live_your_api_key_here';
const gatewayUrl = process.env.MICROINSIGHT_GATEWAY_URL || 'http://localhost:8000';

const sdk = new NodeSDK({
  resource: new Resource({
    [SemanticResourceAttributes.SERVICE_NAME]: process.env.OTEL_SERVICE_NAME || 'payment-service',
    [SemanticResourceAttributes.DEPLOYMENT_ENVIRONMENT]: process.env.NODE_ENV || 'production',
  }),
  traceExporter: new OTLPTraceExporter({
    url: `${gatewayUrl}/v1/traces`,
    headers: {
      'x-microinsight-api-key': apiKey,
    },
  }),
  metricReader: new PeriodicExportingMetricReader({
    exporter: new OTLPMetricExporter({
      url: `${gatewayUrl}/v1/metrics`,
      headers: {
        'x-microinsight-api-key': apiKey,
      },
    }),
    exportIntervalMillis: 15000,
  }),
});

sdk.start();
console.log('OpenTelemetry instrumentation initialized for MicroInsight.');
```

---

## 2. Python Integration

### Installation
```bash
pip install \
  opentelemetry-api \
  opentelemetry-sdk \
  opentelemetry-exporter-otlp-proto-http
```

### Instrumentation Script (`tracer.py`)
```python
import os
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource

API_KEY = os.getenv("MICROINSIGHT_API_KEY", "pk_live_your_api_key_here")
GATEWAY_URL = os.getenv("MICROINSIGHT_GATEWAY_URL", "http://localhost:8000")
SERVICE_NAME = os.getenv("OTEL_SERVICE_NAME", "order-service")

resource = Resource.create({
    "service.name": SERVICE_NAME,
    "deployment.environment": os.getenv("ENVIRONMENT", "production"),
})

provider = TracerProvider(resource=resource)
exporter = OTLPSpanExporter(
    endpoint=f"{GATEWAY_URL}/v1/traces",
    headers={"x-microinsight-api-key": API_KEY},
)
provider.add_span_processor(BatchSpanProcessor(exporter))
trace.set_tracer_provider(provider)

tracer = trace.get_tracer("microinsight-tracer")

# Example span execution
with tracer.start_as_current_span("process-order") as span:
    span.set_attribute("order.id", "ord_99812")
    span.set_attribute("http.status_code", 200)
    print("Telemetry trace dispatched to MicroInsight Gateway.")
```

---

## 3. Java Integration (Zero-Code Agent)

Download the latest OpenTelemetry Java agent:
```bash
curl -LO https://github.com/open-telemetry/opentelemetry-java-instrumentation/releases/latest/download/opentelemetry-javaagent.jar
```

Configure environment variables:
```bash
export OTEL_SERVICE_NAME="inventory-service"
export OTEL_EXPORTER_OTLP_ENDPOINT="http://localhost:8000"
export OTEL_EXPORTER_OTLP_HEADERS="x-microinsight-api-key=pk_live_your_api_key_here"
export OTEL_EXPORTER_OTLP_PROTOCOL="http/protobuf"

# Run your Java application with the agent:
java -javaagent:opentelemetry-javaagent.jar \
     -jar target/my-service.jar
```

---

## 4. OpenTelemetry Collector Pipeline Configuration

Deploy an OpenTelemetry Collector daemon or sidecar to buffer and aggregate telemetry before forwarding to MicroInsight:

```yaml
# otel-collector-config.yaml
receivers:
  otlp:
    protocols:
      grpc:
        endpoint: 0.0.0.0:4317
      http:
        endpoint: 0.0.0.0:4318

processors:
  batch:
    timeout: 1s
    send_batch_size: 512
  memory_limiter:
    check_interval: 1s
    limit_percentage: 75
    spike_limit_percentage: 20

exporters:
  otlphttp/microinsight:
    endpoint: "http://backend:8000"
    headers:
      "x-microinsight-api-key": "${MICROINSIGHT_API_KEY}"
    compression: gzip
    timeout: 5s

service:
  pipelines:
    traces:
      receivers: [otlp]
      processors: [memory_limiter, batch]
      exporters: [otlphttp/microinsight]
    metrics:
      receivers: [otlp]
      processors: [memory_limiter, batch]
      exporters: [otlphttp/microinsight]
    logs:
      receivers: [otlp]
      processors: [memory_limiter, batch]
      exporters: [otlphttp/microinsight]
```

---

## Ingestion Troubleshooting & Common Pitfalls

| Symptom | Cause | Solution |
|---------|-------|----------|
| `401 Unauthorized` | Missing or revoked API key | Ensure `x-microinsight-api-key` header is set to an active key created in Settings. |
| `unknown_service` in UI | Service name attribute omitted | Set `service.name` in SDK resource attributes or export `OTEL_SERVICE_NAME`. |
| Disconnected trace trees | Context propagation disabled | Ensure incoming HTTP headers (W3C `traceparent`, `tracestate`) are parsed and propagated to outgoing requests. |
| `429 Too Many Requests` | Burst rate limit exceeded | Configure batching in OTel Collector or SDK with a batch timeout of 1-2 seconds. |
