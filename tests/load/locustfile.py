"""
Locust load test scenarios for MicroInsight:
1. IngestUser: Telemetry ingestion (spans/logs/metrics) via OTLP JSON endpoints.
2. DashboardUser: Concurrent users querying Overview, Topology, and Incidents APIs.
"""

import os
import time
import uuid
import random
from locust import HttpUser, task, between, constant_pacing

API_KEY = os.getenv("LOAD_TEST_API_KEY", "pk_live_test_key_000000000000000000000000")
SESSION_COOKIE = os.getenv("LOAD_TEST_SESSION_COOKIE", "")
SERVICES = ["api-gateway", "auth-service", "cart-service", "payment-service", "order-service", "inventory-service"]


def generate_otlp_span_batch(batch_size: int = 50):
    spans = []
    now_ns = int(time.time() * 1e9)
    for _ in range(batch_size):
        trace_id = uuid.uuid4().hex
        span_id = uuid.uuid4().hex[:16]
        duration_ns = random.randint(5_000_000, 250_000_000)
        svc = random.choice(SERVICES)
        status = "ERROR" if random.random() < 0.04 else "OK"
        spans.append({
            "traceId": trace_id,
            "spanId": span_id,
            "name": f"HTTP GET /{svc}",
            "kind": "SPAN_KIND_SERVER",
            "startTimeUnixNano": str(now_ns - duration_ns),
            "endTimeUnixNano": str(now_ns),
            "attributes": [
                {"key": "service.name", "value": {"stringValue": svc}},
                {"key": "http.status_code", "value": {"intValue": 500 if status == "ERROR" else 200}},
            ],
            "status": {"code": 2 if status == "ERROR" else 1}
        })

    return {
        "resourceSpans": [{
            "resource": {
                "attributes": [{"key": "service.name", "value": {"stringValue": "synthetic-load"}}]
            },
            "scopeSpans": [{"spans": spans}]
        }]
    }


class IngestUser(HttpUser):
    # Pacing to achieve targeted sustained throughput
    wait_time = constant_pacing(0.05)  # 20 requests per sec per user * 50 spans = 1,000 spans/sec

    @task
    def send_span_batch(self):
        payload = generate_otlp_span_batch(batch_size=50)
        headers = {
            "Content-Type": "application/json",
            "x-microinsight-api-key": API_KEY,
        }
        self.client.post("/v1/traces", json=payload, headers=headers)


class DashboardUser(HttpUser):
    wait_time = between(0.5, 2.0)

    @task(3)
    def query_overview_series(self):
        headers = {}
        cookies = {"session_token": SESSION_COOKIE} if SESSION_COOKIE else {}
        self.client.get("/api/v1/overview/series?range=24h", headers=headers, cookies=cookies)

    @task(2)
    def query_topology(self):
        headers = {}
        cookies = {"session_token": SESSION_COOKIE} if SESSION_COOKIE else {}
        self.client.get("/api/v1/services/topology", headers=headers, cookies=cookies)

    @task(1)
    def query_incidents(self):
        headers = {}
        cookies = {"session_token": SESSION_COOKIE} if SESSION_COOKIE else {}
        self.client.get("/api/v1/incidents", headers=headers, cookies=cookies)
