/**
 * Auto-generated TypeScript definitions from MicroInsight OpenAPI Schema.
 * Do not edit manually. Run 'python infra/scripts/generate_ts_types.py' to regenerate.
 */

export type AnomalyMetric = "latency_p95" | "error_rate" | "throughput_rps" | "memory_bytes" | "cpu_usage";

export type AnomalySeverity = "critical" | "warning" | "info";

export type DestinationType = "slack" | "email" | "webhook";

export type EvidenceSource = "metric" | "log" | "trace" | "graph";

export type EvidenceType = "observed_fact" | "correlated_evidence" | "inferred_hypothesis" | "suggested_remediation";

export type IncidentSeverity = "critical" | "high" | "medium" | "low";

export type IncidentStatus = "open" | "acknowledged" | "resolved";

export type NodeType = "service" | "database" | "cache" | "external";

export type ServiceStatus = "healthy" | "degraded" | "critical" | "unknown" | "maintenance";

export interface AlertTestRequest {
  /** UUID of destination to test */
  destination_id: string;
}

export interface AlertTestResponse {
  success: boolean;
  status_code?: number | null;
  message: string;
  dispatched_at: string;
}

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

export interface ApiKeyItem {
  id: string;
  name: string;
  key_prefix: string;
  is_active: boolean;
  created_at: string;
  last_used_at?: string | null;
}

export interface ApiKeyListResponse {
  api_keys: ApiKeyItem[];
}

export interface CreateApiKeyRequest {
  name: string;
}

export interface CreateApiKeyResponse {
  id: string;
  name: string;
  key_prefix: string;
  /** Raw live API key displayed only once */
  api_key: string;
  created_at: string;
}

export interface CreateInviteRequest {
  email: string;
  role?: string;
}

export interface DeploymentEventRequest {
  /** Target service name */
  service_name: string;
  /** Deployed version or commit SHA */
  version: string;
  /** Optional service UUID if known */
  service_id?: string | null;
  /** Deployer, author, or CI pipeline */
  deployed_by?: string | null;
  /** Deployment timestamp (defaults to UTC now) */
  deployed_at?: string | null;
  /** Deployment environment */
  environment?: string | null;
  /** Arbitrary deployment metadata */
  metadata?: Record<string, unknown> | null;
}

export interface DeploymentEventResponse {
  id: string;
  org_id: string;
  service_id?: string | null;
  service_name: string;
  version: string;
  deployed_by?: string | null;
  deployed_at: string;
  metadata: Record<string, unknown>;
  created_at: string;
}

export interface DestinationCreateRequest {
  /** Human-readable destination name */
  name: string;
  /** Destination type: 'slack', 'email', 'webhook' */
  destination_type: DestinationType;
  /** Configuration payload (e.g. webhook_url, recipients, url) */
  config: Record<string, unknown>;
}

export interface DestinationResponse {
  id: string;
  org_id: string;
  destination_type: DestinationType;
  name: string;
  /** Redacted config safely omitting secrets */
  config_masked?: Record<string, unknown>;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface DestinationUpdateRequest {
  name?: string | null;
  config?: Record<string, unknown> | null;
  is_active?: boolean | null;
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

export interface IncidentAssignRequest {
  /** UUID of assignee in organization, or null to unassign */
  assigned_user_id?: string | null;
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
  resolved_at?: string | null;
  hypothesis: IncidentHypothesis;
  /** Categorized evidence items */
  evidence?: EvidenceItem[];
  /** Statistical anomalies linked to this incident */
  related_anomalies?: AnomalyItem[];
  /** Top correlated error logs */
  supporting_logs?: Record<string, string>[];
  /** Exemplar trace IDs illustrating failure path */
  relevant_traces?: string[];
  /** User ID of current assignee */
  assigned_user_id?: string | null;
  /** Total evidence counts and stored caps */
  evidence_counts?: Record<string, number> | null;
}

export interface IncidentEventItem {
  /** Unique event ID */
  id: string;
  /** Parent incident ID */
  incident_id: string;
  /** Event type: 'created', 'status_change', 'assigned', 'unassigned', 'auto_resolved', 'regrouped', 'comment' */
  event_type: string;
  /** User ID of acting user, or null if system-generated */
  actor_id?: string | null;
  /** Email of acting user */
  actor_email?: string | null;
  /** Contextual event payload */
  data?: Record<string, unknown>;
  /** ISO 8601 creation timestamp */
  created_at: string;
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
  resolved_at?: string | null;
}

export interface IncidentListResponse {
  incidents: IncidentItem[];
  total: number;
}

export interface IncidentStatusUpdateRequest {
  /** Target status ('open', 'acknowledged', 'resolved') */
  status: IncidentStatus;
  /** Optional transition note or reason */
  notes?: string | null;
}

export interface IncidentTimelineResponse {
  incident_id: string;
  events: IncidentEventItem[];
  total: number;
}

export interface IngestionCheckResponse {
  /** Ingestion health status: no_data_yet, wrong_key, data_without_service_name, data_without_trace_links, or success */
  status: string;
  /** Human-readable status advice or troubleshooting guidance */
  message: string;
  /** List of recognized microservice names */
  services?: string[];
  has_ingested_spans?: boolean;
  has_ingested_metrics?: boolean;
  has_ingested_logs?: boolean;
}

export interface InviteItem {
  id: string;
  email: string;
  role: string;
  expires_at: string;
  created_at: string;
}

export interface InviteListResponse {
  invites: InviteItem[];
}

export interface LogItem {
  id?: string | null;
  /** ISO 8601 UTC timestamp */
  timestamp: string;
  /** Service emitting the log */
  service_name: string;
  /** OTLP severity number (1-24) */
  severity_number?: number;
  /** Log severity text (DEBUG, INFO, WARN, ERROR) */
  severity_text?: string;
  /** Plain-text log message */
  body: string;
  /** Correlated trace identifier */
  trace_id?: string | null;
  /** Correlated span identifier */
  span_id?: string | null;
  /** Structured log attributes */
  attributes?: Record<string, unknown>;
  /** Resource attributes */
  resources?: Record<string, unknown>;
}

export interface LogListResponse {
  logs?: LogItem[];
  /** Total matching log count */
  total?: number;
  /** Cursor for pagination */
  next_cursor?: string | null;
}

export interface LoginRequest {
  email: string;
  password: string;
}

export interface LoginResponse {
  user_id: string;
  email: string;
  org_id: string;
  role: string;
  csrf_token: string;
}

export interface MetricListResponse {
  time_range: string;
  metrics?: MetricSeries[];
}

export interface MetricPoint {
  timestamp: string;
  value: number;
}

export interface MetricSeries {
  service_name: string;
  metric_name: string;
  unit?: string | null;
  points?: MetricPoint[];
}

export interface OrgDetailResponse {
  id: string;
  name: string;
  slug: string;
  is_active: boolean;
  created_at: string;
}

export interface OrgMemberItem {
  user_id: string;
  email: string;
  full_name?: string | null;
  role: string;
  joined_at: string;
}

export interface OrgMemberListResponse {
  members: OrgMemberItem[];
}

export interface OrgUpdateRequest {
  name?: string | null;
  slug?: string | null;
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

export interface PasswordResetConfirmRequest {
  token: string;
  new_password: string;
}

export interface PasswordResetRequest {
  email: string;
}

export interface PolicyCreateRequest {
  name: string;
  /** UUID of target alert destination */
  destination_id: string;
  /** Threshold severity: critical, high, medium, low */
  severity_threshold?: string;
  /** Deduplication cooldown window in minutes */
  cooldown_minutes?: number;
  /** Re-alert if unacknowledged after N minutes (0 to disable) */
  escalation_minutes?: number;
  is_enabled?: boolean;
}

export interface PolicyResponse {
  id: string;
  org_id: string;
  destination_id: string;
  destination_name?: string | null;
  name: string;
  severity_threshold: string;
  cooldown_minutes: number;
  escalation_minutes: number;
  is_enabled: boolean;
  created_at: string;
  updated_at: string;
}

export interface ReadinessResponse {
  status: string;
  checks: Record<string, string>;
}

export interface RegisterRequest {
  /** User email address */
  email: string;
  /** User password (min 8 characters) */
  password: string;
  /** User full name */
  full_name?: string | null;
}

export interface RegisterResponse {
  status?: string;
  message?: string;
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

export interface SessionItem {
  id: string;
  ip_address?: string | null;
  user_agent?: string | null;
  created_at: string;
  last_activity_at: string;
  is_current?: boolean;
}

export interface SessionListResponse {
  sessions: SessionItem[];
}

export interface SpanItem {
  span_id: string;
  parent_span_id?: string | null;
  service_name: string;
  span_name: string;
  span_kind: string;
  status_code: string;
  status_message?: string;
  duration_ns: number;
  duration_ms: number;
  start_time: string;
  end_time: string;
  attributes?: Record<string, unknown>;
  events?: Record<string, unknown>[];
  children?: SpanItem[];
}

export interface SwitchOrgRequest {
  /** Target organization UUID to switch active session to */
  org_id: string;
}

export interface SwitchOrgResponse {
  status?: string;
  org_id: string;
  role: string;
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

export interface TraceDetailResponse {
  trace_id: string;
  root_service: string;
  duration_ms: number;
  start_time: string;
  end_time: string;
  span_count: number;
  spans?: SpanItem[];
}

export interface UserMeResponse {
  id: string;
  email: string;
  full_name: string | null;
  is_active: boolean;
  is_verified: boolean;
  org_id: string;
  org_name: string;
  role: string;
}

export interface ValidationError {
  loc: string | number[];
  msg: string;
  type: string;
  input?: unknown;
  ctx?: Record<string, unknown>;
}

export interface VerifyEmailRequest {
  /** Email verification token */
  token: string;
}
