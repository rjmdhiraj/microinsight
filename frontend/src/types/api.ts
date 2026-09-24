/**
 * Auto-generated TypeScript definitions from MicroInsight OpenAPI Schema.
 * Do not edit manually. Run 'python infra/scripts/generate_ts_types.py' to regenerate.
 */

export type AnomalyMetric = "latency_p95" | "error_rate" | "throughput_rps" | "memory_bytes" | "cpu_usage";

export type AnomalySeverity = "critical" | "warning" | "info";

export type EvidenceSource = "metric" | "log" | "trace" | "graph";

export type EvidenceType = "observed_fact" | "correlated_evidence" | "inferred_hypothesis" | "suggested_remediation";

export type IncidentSeverity = "critical" | "major" | "minor";

export type IncidentStatus = "active" | "acknowledged" | "resolved" | "reopened";

export type NodeType = "service" | "database" | "cache" | "external";

export type ServiceStatus = "healthy" | "degraded" | "critical" | "unknown" | "maintenance";

export interface AnomalyItem {
  /** Unique anomaly detection event ID */
  id: string;
  /** Affected service ID */
  service_id: string;
  /** Affected canonical service name */
  service_name: string;
  /** Metric key triggering statistical anomaly */
  metric: AnomalyMetric;
  /** Severity computed from MAD multiple */
  severity: AnomalySeverity;
  /** ISO 8601 earliest onset timestamp (t_onset) */
  onset_time: string;
  /** Current observed anomalous metric value */
  observed_value: number;
  /** Rolling baseline median over matching time buckets */
  baseline_median: number;
  /** Robust z-score: |x - median| / (1.4826 * MAD) */
  deviation_mad_multiple: number;
  /** Unit of measurement (ms, %, req/s, MB) */
  unit?: string;
  /** True if anomaly persists in current 1-minute bucket */
  is_active?: boolean;
}

export interface AnomalyListResponse {
  anomalies: AnomalyItem[];
  total: number;
}

export interface EvidenceItem {
  /** Unique evidence ID */
  id: string;
  /** Evidence classification tier */
  evidence_type: EvidenceType;
  /** Telemetry source modality */
  source: EvidenceSource;
  /** Concise human-readable evidence title */
  title: string;
  /** Detailed factual explanation */
  description: string;
  /** ISO 8601 occurrence timestamp */
  observed_at: string;
  /** Pointers to trace_id, span_id, log_id, or metric window */
  payload_reference?: Record<string, string>;
}

export interface HTTPValidationError {
  detail?: ValidationError[];
}

export interface HealthResponse {
  status: string;
  service: string;
}

export interface IncidentDetailResponse {
  /** Unique incident identifier */
  id: string;
  /** Incident title summarizing issue */
  title: string;
  /** Current incident workflow state */
  status?: IncidentStatus;
  /** Incident severity level */
  severity: IncidentSeverity;
  /** Identified candidate root cause service */
  root_cause_service: string;
  /** Heuristic RCA confidence score */
  confidence: number;
  /** 'High Confidence' | 'Moderate Confidence' | 'Further investigation required' */
  confidence_label: string;
  /** List of services experiencing cascade anomalies */
  affected_services: string[];
  /** ISO 8601 incident detection start time */
  started_at: string;
  /** ISO 8601 incident resolution time */
  resolved_at?: string | unknown;
  hypothesis: IncidentHypothesis;
  /** Categorized evidence items */
  evidence?: EvidenceItem[];
  /** Statistical anomalies linked to this incident */
  related_anomalies?: AnomalyItem[];
  /** Top correlated error logs */
  supporting_logs?: Record<string, string>[];
  /** Exemplar trace IDs illustrating failure path */
  relevant_traces?: string[];
}

export interface IncidentHypothesis {
  /** Suspected root cause service or infrastructure node */
  candidate_service: string;
  /** Deterministic heuristic confidence score C in [0.0, 1.0] */
  confidence: number;
  /** Score components: c_temporal, c_graph, c_log, c_metric */
  confidence_breakdown: Record<string, number>;
  /** Deterministic explainable reasoning chain */
  explanation: string;
  /** True if confidence >= 0.5. False indicates 'Further investigation required' */
  is_conclusive: boolean;
}

export interface IncidentItem {
  /** Unique incident identifier */
  id: string;
  /** Incident title summarizing issue */
  title: string;
  /** Current incident workflow state */
  status?: IncidentStatus;
  /** Incident severity level */
  severity: IncidentSeverity;
  /** Identified candidate root cause service */
  root_cause_service: string;
  /** Heuristic RCA confidence score */
  confidence: number;
  /** 'High Confidence' | 'Moderate Confidence' | 'Further investigation required' */
  confidence_label: string;
  /** List of services experiencing cascade anomalies */
  affected_services: string[];
  /** ISO 8601 incident detection start time */
  started_at: string;
  /** ISO 8601 incident resolution time */
  resolved_at?: string | unknown;
}

export interface IncidentListResponse {
  incidents: IncidentItem[];
  total: number;
}

export interface OverviewSeriesResponse {
  /** Selected query duration (e.g. 1h, 6h, 24h, 7d) */
  time_range?: string;
  /** Bucket resolution in seconds */
  step_seconds?: number;
  points: OverviewTimeSeriesPoint[];
}

export interface OverviewTimeSeriesPoint {
  /** ISO 8601 bucket timestamp */
  timestamp: string;
  /** Requests per second */
  rps: number;
  /** Error rate percentage */
  error_rate: number;
  /** p95 latency in milliseconds */
  p95_latency_ms: number;
  /** System-wide availability percentage */
  availability: number;
  /** Count of concurrently active incidents */
  active_incidents?: number;
}

export interface ReadinessResponse {
  status: string;
  checks: Record<string, string>;
}

export interface ServiceDetail {
  /** Unique service identifier */
  id: string;
  /** Canonical service name */
  name: string;
  /** Environment tier (production, staging) */
  environment?: string;
  /** Current derived health status */
  status: ServiceStatus;
  /** Rolling 5-minute error rate percentage */
  error_rate: number;
  /** p95 latency in milliseconds */
  p95_latency_ms: number;
  /** Current throughput in requests per second */
  throughput_rps: number;
  /** Active running container/pod instances */
  instance_count?: number;
  /** ISO 8601 registration timestamp */
  created_at: string;
  /** ISO 8601 last telemetry update timestamp */
  updated_at: string;
  /** Downstream services called by this service */
  dependencies?: string[];
  /** Upstream services calling this service */
  callers?: string[];
}

export interface ServiceItem {
  /** Unique service identifier */
  id: string;
  /** Canonical service name */
  name: string;
  /** Environment tier (production, staging) */
  environment?: string;
  /** Current derived health status */
  status: ServiceStatus;
  /** Rolling 5-minute error rate percentage */
  error_rate: number;
  /** p95 latency in milliseconds */
  p95_latency_ms: number;
  /** Current throughput in requests per second */
  throughput_rps: number;
  /** Active running container/pod instances */
  instance_count?: number;
  /** ISO 8601 registration timestamp */
  created_at: string;
  /** ISO 8601 last telemetry update timestamp */
  updated_at: string;
}

export interface ServiceListResponse {
  services: ServiceItem[];
  total: number;
}

export interface ServiceTopologyResponse {
  nodes: TopologyNode[];
  edges: TopologyEdge[];
  /** ISO 8601 evaluation window start */
  window_start: string;
  /** ISO 8601 evaluation window end */
  window_end: string;
}

export interface TopologyEdge {
  /** Edge identifier (source->target) */
  id: string;
  /** Caller node ID */
  source: string;
  /** Callee node ID */
  target: string;
  /** Total call count in window */
  call_volume?: number;
  /** Call rate in RPS */
  throughput_rps?: number;
  /** Call error percentage */
  error_rate?: number;
  /** p95 round-trip latency in ms */
  p95_latency_ms?: number;
  /** True if edge latency or error rate is statistically anomalous */
  is_anomalous?: boolean;
}

export interface TopologyNode {
  /** Node identifier (e.g. service name or db cluster) */
  id: string;
  /** Display label */
  name: string;
  /** Service or inferred DB/cache/external node */
  type?: NodeType;
  /** Derived health status */
  status?: ServiceStatus;
  /** Environment tier */
  environment?: string;
  /** Aggregate RPS through node */
  throughput_rps?: number;
  /** Node error rate percentage */
  error_rate?: number;
  /** p95 execution duration in ms */
  p95_latency_ms?: number;
  /** True if inferred from span attributes (db.system, peer.service) */
  is_inferred?: boolean;
}

export interface ValidationError {
  loc: string | number[];
  msg: string;
  type: string;
  input?: unknown;
  ctx?: Record<string, unknown>;
}
