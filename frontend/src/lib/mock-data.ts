/**
 * Typed Mock Telemetry Fixtures for MicroInsight
 * Explicitly labeled as "Sample data" per docs/DESIGN.md and AGENTS.md rules.
 * All fixtures strictly conform to frontend/src/types/api.ts.
 */
import {
  ServiceItem,
  ServiceDetail,
  ServiceTopologyResponse,
  TopologyNode,
  TopologyEdge,
  AnomalyItem,
  IncidentItem,
  IncidentDetailResponse,
  OverviewSeriesResponse,
  OverviewTimeSeriesPoint,
} from "@/types/api";

// ============================================================================
// 1. 5-Service Microservice Ecosystem
// ============================================================================

export const MOCK_SERVICES: ServiceItem[] = [
  {
    id: "srv-api-gateway",
    name: "api-gateway",
    environment: "production",
    status: "degraded",
    error_rate: 4.8,
    p95_latency_ms: 320.0,
    throughput_rps: 1450.0,
    instance_count: 4,
    created_at: "2026-11-10T08:00:00Z",
    updated_at: "2026-11-18T12:45:00Z",
  },
  {
    id: "srv-order-service",
    name: "order-service",
    environment: "production",
    status: "degraded",
    error_rate: 6.2,
    p95_latency_ms: 280.0,
    throughput_rps: 420.0,
    instance_count: 3,
    created_at: "2026-11-10T08:00:00Z",
    updated_at: "2026-11-18T12:45:00Z",
  },
  {
    id: "srv-payment-service",
    name: "payment-service",
    environment: "production",
    status: "critical",
    error_rate: 18.5,
    p95_latency_ms: 850.0,
    throughput_rps: 190.0,
    instance_count: 3,
    created_at: "2026-11-10T08:00:00Z",
    updated_at: "2026-11-18T12:45:00Z",
  },
  {
    id: "srv-auth-service",
    name: "auth-service",
    environment: "production",
    status: "healthy",
    error_rate: 0.1,
    p95_latency_ms: 28.0,
    throughput_rps: 820.0,
    instance_count: 2,
    created_at: "2026-11-10T08:00:00Z",
    updated_at: "2026-11-18T12:45:00Z",
  },
  {
    id: "srv-notification-service",
    name: "notification-service",
    environment: "production",
    status: "healthy",
    error_rate: 0.05,
    p95_latency_ms: 45.0,
    throughput_rps: 110.0,
    instance_count: 2,
    created_at: "2026-11-10T08:00:00Z",
    updated_at: "2026-11-18T12:45:00Z",
  },
];

export const MOCK_SERVICE_DETAILS: Record<string, ServiceDetail> = {
  "srv-api-gateway": {
    ...MOCK_SERVICES[0],
    dependencies: ["auth-service", "order-service", "notification-service"],
    callers: ["external-clients"],
  },
  "srv-order-service": {
    ...MOCK_SERVICES[1],
    dependencies: ["payment-service", "notification-service"],
    callers: ["api-gateway"],
  },
  "srv-payment-service": {
    ...MOCK_SERVICES[2],
    dependencies: ["checkout-db", "payment-gateway-stripe"],
    callers: ["order-service"],
  },
  "srv-auth-service": {
    ...MOCK_SERVICES[3],
    dependencies: ["redis-session", "auth-db"],
    callers: ["api-gateway"],
  },
  "srv-notification-service": {
    ...MOCK_SERVICES[4],
    dependencies: ["rabbitmq-cluster"],
    callers: ["api-gateway", "order-service"],
  },
};

// ============================================================================
// 2. 5-Service Dependency Topology with Inferred Nodes
// ============================================================================

export const MOCK_TOPOLOGY_NODES: TopologyNode[] = [
  {
    id: "api-gateway",
    name: "api-gateway",
    type: "service",
    status: "degraded",
    environment: "production",
    throughput_rps: 1450.0,
    error_rate: 4.8,
    p95_latency_ms: 320.0,
    is_inferred: false,
  },
  {
    id: "order-service",
    name: "order-service",
    type: "service",
    status: "degraded",
    environment: "production",
    throughput_rps: 420.0,
    error_rate: 6.2,
    p95_latency_ms: 280.0,
    is_inferred: false,
  },
  {
    id: "payment-service",
    name: "payment-service",
    type: "service",
    status: "critical",
    environment: "production",
    throughput_rps: 190.0,
    error_rate: 18.5,
    p95_latency_ms: 850.0,
    is_inferred: false,
  },
  {
    id: "auth-service",
    name: "auth-service",
    type: "service",
    status: "healthy",
    environment: "production",
    throughput_rps: 820.0,
    error_rate: 0.1,
    p95_latency_ms: 28.0,
    is_inferred: false,
  },
  {
    id: "notification-service",
    name: "notification-service",
    type: "service",
    status: "healthy",
    environment: "production",
    throughput_rps: 110.0,
    error_rate: 0.05,
    p95_latency_ms: 45.0,
    is_inferred: false,
  },
  // Inferred Infrastructure Nodes
  {
    id: "checkout-db",
    name: "checkout-db (PostgreSQL)",
    type: "database",
    status: "critical",
    environment: "production",
    throughput_rps: 380.0,
    error_rate: 22.0,
    p95_latency_ms: 1250.0,
    is_inferred: true,
  },
  {
    id: "redis-session",
    name: "redis-session (Redis)",
    type: "cache",
    status: "healthy",
    environment: "production",
    throughput_rps: 820.0,
    error_rate: 0.0,
    p95_latency_ms: 2.1,
    is_inferred: true,
  },
];

export const MOCK_TOPOLOGY_EDGES: TopologyEdge[] = [
  {
    id: "edge-gateway-order",
    source: "api-gateway",
    target: "order-service",
    call_volume: 25200,
    throughput_rps: 420.0,
    error_rate: 6.2,
    p95_latency_ms: 280.0,
    is_anomalous: true,
  },
  {
    id: "edge-gateway-auth",
    source: "api-gateway",
    target: "auth-service",
    call_volume: 49200,
    throughput_rps: 820.0,
    error_rate: 0.1,
    p95_latency_ms: 28.0,
    is_anomalous: false,
  },
  {
    id: "edge-gateway-notification",
    source: "api-gateway",
    target: "notification-service",
    call_volume: 6600,
    throughput_rps: 110.0,
    error_rate: 0.05,
    p95_latency_ms: 45.0,
    is_anomalous: false,
  },
  {
    id: "edge-order-payment",
    source: "order-service",
    target: "payment-service",
    call_volume: 11400,
    throughput_rps: 190.0,
    error_rate: 18.5,
    p95_latency_ms: 850.0,
    is_anomalous: true,
  },
  {
    id: "edge-payment-checkoutdb",
    source: "payment-service",
    target: "checkout-db",
    call_volume: 22800,
    throughput_rps: 380.0,
    error_rate: 22.0,
    p95_latency_ms: 1250.0,
    is_anomalous: true,
  },
  {
    id: "edge-auth-redissession",
    source: "auth-service",
    target: "redis-session",
    call_volume: 49200,
    throughput_rps: 820.0,
    error_rate: 0.0,
    p95_latency_ms: 2.1,
    is_anomalous: false,
  },
];

export const MOCK_TOPOLOGY_RESPONSE: ServiceTopologyResponse = {
  nodes: MOCK_TOPOLOGY_NODES,
  edges: MOCK_TOPOLOGY_EDGES,
  window_start: "2026-11-18T12:00:00Z",
  window_end: "2026-11-18T12:45:00Z",
};

// ============================================================================
// 3. Statistical Anomalies
// ============================================================================

export const MOCK_ANOMALIES: AnomalyItem[] = [
  {
    id: "anom-001",
    service_id: "srv-payment-service",
    service_name: "payment-service",
    metric: "latency_p95",
    severity: "critical",
    onset_time: "2026-11-18T12:21:00Z",
    observed_value: 850.0,
    baseline_median: 145.0,
    deviation_mad_multiple: 5.8,
    unit: "ms",
    is_active: true,
  },
  {
    id: "anom-002",
    service_id: "srv-payment-service",
    service_name: "payment-service",
    metric: "error_rate",
    severity: "critical",
    onset_time: "2026-11-18T12:22:00Z",
    observed_value: 18.5,
    baseline_median: 0.2,
    deviation_mad_multiple: 8.2,
    unit: "%",
    is_active: true,
  },
  {
    id: "anom-003",
    service_id: "srv-order-service",
    service_name: "order-service",
    metric: "latency_p95",
    severity: "warning",
    onset_time: "2026-11-18T12:23:00Z",
    observed_value: 280.0,
    baseline_median: 95.0,
    deviation_mad_multiple: 3.4,
    unit: "ms",
    is_active: true,
  },
  {
    id: "anom-004",
    service_id: "srv-api-gateway",
    service_name: "api-gateway",
    metric: "error_rate",
    severity: "warning",
    onset_time: "2026-11-18T12:24:00Z",
    observed_value: 4.8,
    baseline_median: 0.1,
    deviation_mad_multiple: 3.1,
    unit: "%",
    is_active: true,
  },
];

// ============================================================================
// 4. Incidents (High, Moderate, Further Investigation Required)
// ============================================================================

// Fixture 1: High Confidence (C = 0.94)
export const MOCK_INCIDENT_HIGH_CONFIDENCE: IncidentDetailResponse = {
  id: "inc-2026-001",
  title: "Checkout failure: PostgreSQL connection pool exhaustion on payment-db",
  status: "open",
  severity: "critical",
  root_cause_service: "payment-service",
  confidence: 0.94,
  confidence_label: "High Confidence",
  affected_services: ["payment-service", "order-service", "api-gateway"],
  started_at: "2026-11-18T12:21:00Z",
  resolved_at: undefined,
  hypothesis: {
    candidate_service: "payment-service",
    confidence: 0.94,
    confidence_breakdown: {
      c_temporal: 0.98,
      c_graph: 0.95,
      c_log: 0.92,
      c_metric: 0.91,
    },
    explanation:
      "Deepest anomalous callee in dependency path (gateway -> order -> payment -> checkout-db). Earliest onset anomaly observed at 12:21:00Z on payment-service (p95 850ms, +5.8x MAD). Correlated error logs indicate asyncpg pool timeout after 5000ms waiting for available connection.",
    is_conclusive: true,
  },
  evidence: [
    {
      id: "ev-001",
      evidence_type: "observed_fact",
      source: "metric",
      title: "Earliest Latency Anomaly Onset",
      description: "p95 latency on payment-service jumped from 145ms to 850ms at 12:21:00Z (earliest among all affected downstream services).",
      observed_at: "2026-11-18T12:21:00Z",
      payload_reference: { metric: "latency_p95", service: "payment-service", threshold: "5.8_mad" },
    },
    {
      id: "ev-002",
      evidence_type: "observed_fact",
      source: "graph",
      title: "Graph Sink Traversal",
      description: "payment-service is the deepest anomalous node directly upstream of the inferred checkout-db dependency.",
      observed_at: "2026-11-18T12:22:00Z",
      payload_reference: { edge_id: "edge-order-payment", target: "payment-service" },
    },
    {
      id: "ev-003",
      evidence_type: "correlated_evidence",
      source: "log",
      title: "Connection Pool Timeout Errors",
      description: "412 ERROR logs matched: 'asyncpg.exceptions.PoolTimeoutError: connection acquisition timed out after 5.0s'.",
      observed_at: "2026-11-18T12:22:30Z",
      payload_reference: { service: "payment-service", log_pattern: "PoolTimeoutError" },
    },
    {
      id: "ev-004",
      evidence_type: "inferred_hypothesis",
      source: "trace",
      title: "Connection Pool Starvation Inference",
      description: "Root cause inferred as database connection exhaustion in payment-service worker pool, cascading upstream 503s into order-service and gateway.",
      observed_at: "2026-11-18T12:23:00Z",
      payload_reference: { candidate: "payment-service", dependency: "checkout-db" },
    },
    {
      id: "ev-005",
      evidence_type: "suggested_remediation",
      source: "graph",
      title: "Recommended Action",
      description: "Increase max_connections in payment-service pool config or restart idle worker instances holding orphaned database connections.",
      observed_at: "2026-11-18T12:24:00Z",
      payload_reference: { action: "scale_pool", target: "payment-service" },
    },
  ],
  related_anomalies: MOCK_ANOMALIES.slice(0, 3),
  supporting_logs: [
    {
      timestamp: "2026-11-18T12:22:14.312Z",
      severity: "ERROR",
      service: "payment-service",
      trace_id: "4bf92f3577b34da6a3ce929d0e0e4736",
      message: "asyncpg.exceptions.PoolTimeoutError: unable to acquire connection in 5.0s [pool_size=20, active=20, waiters=14]",
    },
    {
      timestamp: "2026-11-18T12:22:15.109Z",
      severity: "ERROR",
      service: "payment-service",
      trace_id: "9f8e7d6c5b4a392817263544a3b2c1d0",
      message: "Transaction rollback failed: database connection dropped during checkout commit",
    },
    {
      timestamp: "2026-11-18T12:23:02.845Z",
      severity: "ERROR",
      service: "order-service",
      trace_id: "4bf92f3577b34da6a3ce929d0e0e4736",
      message: "HTTP 502 Bad Gateway received from upstream payment-service /v1/charge",
    },
  ],
  relevant_traces: [
    "4bf92f3577b34da6a3ce929d0e0e4736",
    "9f8e7d6c5b4a392817263544a3b2c1d0",
    "7a6b5c4d3e2f109848576839a1b2c3d4",
  ],
};

// Fixture 2: Moderate Confidence (C = 0.68)
export const MOCK_INCIDENT_MODERATE_CONFIDENCE: IncidentDetailResponse = {
  id: "inc-2026-002",
  title: "Auth token verification latency correlated with Redis memory pressure",
  status: "acknowledged",
  severity: "major",
  root_cause_service: "auth-service",
  confidence: 0.68,
  confidence_label: "Moderate Confidence",
  affected_services: ["auth-service", "api-gateway"],
  started_at: "2026-11-18T10:14:00Z",
  resolved_at: undefined,
  hypothesis: {
    candidate_service: "auth-service",
    confidence: 0.68,
    confidence_breakdown: {
      c_temporal: 0.72,
      c_graph: 0.80,
      c_log: 0.55,
      c_metric: 0.65,
    },
    explanation:
      "Onset at 10:14:00Z in auth-service token verification. Correlated with Redis session evictions (maxmemory-policy: volatile-lru), but log evidence shows only client-side socket timeouts rather than server-side errors.",
    is_conclusive: true,
  },
  evidence: [
    {
      id: "ev-101",
      evidence_type: "observed_fact",
      source: "metric",
      title: "Auth Latency Elevation",
      description: "p95 latency on auth-service elevated from 28ms to 142ms at 10:14:00Z.",
      observed_at: "2026-11-18T10:14:00Z",
      payload_reference: { metric: "latency_p95", service: "auth-service" },
    },
    {
      id: "ev-102",
      evidence_type: "correlated_evidence",
      source: "metric",
      title: "Redis Key Eviction Spike",
      description: "Redis session cache reported 4,200 evictions/min starting at 10:13:45Z.",
      observed_at: "2026-11-18T10:13:45Z",
      payload_reference: { node: "redis-session", metric: "evicted_keys" },
    },
    {
      id: "ev-103",
      evidence_type: "suggested_remediation",
      source: "graph",
      title: "Investigation Step",
      description: "Inspect Redis memory allocation and session TTL configuration in auth-service.",
      observed_at: "2026-11-18T10:16:00Z",
      payload_reference: { action: "inspect_cache" },
    },
  ],
  related_anomalies: [
    {
      id: "anom-010",
      service_id: "srv-auth-service",
      service_name: "auth-service",
      metric: "latency_p95",
      severity: "warning",
      onset_time: "2026-11-18T10:14:00Z",
      observed_value: 142.0,
      baseline_median: 28.0,
      deviation_mad_multiple: 3.8,
      unit: "ms",
      is_active: true,
    },
  ],
  supporting_logs: [
    {
      timestamp: "2026-11-18T10:15:22.100Z",
      severity: "WARN",
      service: "auth-service",
      trace_id: "11223344556677889900aabbccddeeff",
      message: "Redis session lookup delayed: socket timeout retry triggered for session token hash",
    },
  ],
  relevant_traces: ["11223344556677889900aabbccddeeff"],
};

// Fixture 3: Low Confidence / Further Investigation Required (C = 0.38)
export const MOCK_INCIDENT_LOW_CONFIDENCE: IncidentDetailResponse = {
  id: "inc-2026-003",
  title: "Intermittent 503 gateway drops with sparse trace evidence",
  status: "open",
  severity: "minor",
  root_cause_service: "api-gateway",
  confidence: 0.38,
  confidence_label: "Further investigation required",
  affected_services: ["api-gateway"],
  started_at: "2026-11-18T09:30:00Z",
  resolved_at: undefined,
  hypothesis: {
    candidate_service: "api-gateway",
    confidence: 0.38,
    confidence_breakdown: {
      c_temporal: 0.40,
      c_graph: 0.35,
      c_log: 0.30,
      c_metric: 0.45,
    },
    explanation:
      "Sparse telemetry evidence: 12 disconnected 503 drops over a 15-minute window with no downstream service anomaly correlation and no error logs found. Insufficient signal to establish deterministic root cause.",
    is_conclusive: false,
  },
  evidence: [
    {
      id: "ev-201",
      evidence_type: "observed_fact",
      source: "metric",
      title: "Transient Error Spike",
      description: "api-gateway observed 12 isolated 503 responses between 09:30:00Z and 09:45:00Z.",
      observed_at: "2026-11-18T09:30:00Z",
      payload_reference: { metric: "error_rate", service: "api-gateway" },
    },
    {
      id: "ev-202",
      evidence_type: "inferred_hypothesis",
      source: "log",
      title: "Sparse Signal Limitation",
      description: "Downstream services reported zero errors. No matching error logs recorded in ClickHouse.",
      observed_at: "2026-11-18T09:35:00Z",
      payload_reference: { reason: "unconclusive_evidence" },
    },
  ],
  related_anomalies: [],
  supporting_logs: [],
  relevant_traces: ["aabbccddeeff00112233445566778899"],
};

export const MOCK_INCIDENTS_LIST: IncidentItem[] = [
  {
    id: MOCK_INCIDENT_HIGH_CONFIDENCE.id,
    title: MOCK_INCIDENT_HIGH_CONFIDENCE.title,
    status: MOCK_INCIDENT_HIGH_CONFIDENCE.status,
    severity: MOCK_INCIDENT_HIGH_CONFIDENCE.severity,
    root_cause_service: MOCK_INCIDENT_HIGH_CONFIDENCE.root_cause_service,
    confidence: MOCK_INCIDENT_HIGH_CONFIDENCE.confidence,
    confidence_label: MOCK_INCIDENT_HIGH_CONFIDENCE.confidence_label,
    affected_services: MOCK_INCIDENT_HIGH_CONFIDENCE.affected_services,
    started_at: MOCK_INCIDENT_HIGH_CONFIDENCE.started_at,
    resolved_at: MOCK_INCIDENT_HIGH_CONFIDENCE.resolved_at,
  },
  {
    id: MOCK_INCIDENT_MODERATE_CONFIDENCE.id,
    title: MOCK_INCIDENT_MODERATE_CONFIDENCE.title,
    status: MOCK_INCIDENT_MODERATE_CONFIDENCE.status,
    severity: MOCK_INCIDENT_MODERATE_CONFIDENCE.severity,
    root_cause_service: MOCK_INCIDENT_MODERATE_CONFIDENCE.root_cause_service,
    confidence: MOCK_INCIDENT_MODERATE_CONFIDENCE.confidence,
    confidence_label: MOCK_INCIDENT_MODERATE_CONFIDENCE.confidence_label,
    affected_services: MOCK_INCIDENT_MODERATE_CONFIDENCE.affected_services,
    started_at: MOCK_INCIDENT_MODERATE_CONFIDENCE.started_at,
    resolved_at: MOCK_INCIDENT_MODERATE_CONFIDENCE.resolved_at,
  },
  {
    id: MOCK_INCIDENT_LOW_CONFIDENCE.id,
    title: MOCK_INCIDENT_LOW_CONFIDENCE.title,
    status: MOCK_INCIDENT_LOW_CONFIDENCE.status,
    severity: MOCK_INCIDENT_LOW_CONFIDENCE.severity,
    root_cause_service: MOCK_INCIDENT_LOW_CONFIDENCE.root_cause_service,
    confidence: MOCK_INCIDENT_LOW_CONFIDENCE.confidence,
    confidence_label: MOCK_INCIDENT_LOW_CONFIDENCE.confidence_label,
    affected_services: MOCK_INCIDENT_LOW_CONFIDENCE.affected_services,
    started_at: MOCK_INCIDENT_LOW_CONFIDENCE.started_at,
    resolved_at: MOCK_INCIDENT_LOW_CONFIDENCE.resolved_at,
  },
];

// ============================================================================
// 5. Overview Time-Series (60-minute simulated window)
// ============================================================================

export function generateOverviewSeries(pointsCount = 60): OverviewSeriesResponse {
  const points: OverviewTimeSeriesPoint[] = [];
  const baseTime = Date.now() - pointsCount * 60 * 1000;

  for (let i = 0; i < pointsCount; i++) {
    const time = new Date(baseTime + i * 60 * 1000).toISOString();
    // Simulate anomaly spike between minute 35 and 60
    const isSpike = i >= 35;
    const rps = isSpike ? 1420 + Math.sin(i) * 50 : 1500 + Math.sin(i) * 30;
    const error_rate = isSpike ? 4.5 + Math.random() * 2.5 : 0.15 + Math.random() * 0.1;
    const p95_latency_ms = isSpike ? 310 + Math.random() * 50 : 65 + Math.random() * 10;
    const availability = isSpike ? 95.5 - Math.random() * 1.5 : 99.85 + Math.random() * 0.1;
    const active_incidents = isSpike ? 2 : 1;

    points.push({
      timestamp: time,
      rps: parseFloat(rps.toFixed(1)),
      error_rate: parseFloat(error_rate.toFixed(2)),
      p95_latency_ms: parseFloat(p95_latency_ms.toFixed(1)),
      availability: parseFloat(availability.toFixed(2)),
      active_incidents,
    });
  }

  return {
    time_range: "1h",
    step_seconds: 60,
    points,
  };
}
