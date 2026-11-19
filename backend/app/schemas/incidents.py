from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field
from app.schemas.anomalies import AnomalyItem


class IncidentSeverity(str, Enum):
    critical = "critical"
    high = "high"
    medium = "medium"
    low = "low"


class IncidentStatus(str, Enum):
    open = "open"
    acknowledged = "acknowledged"
    resolved = "resolved"


class EvidenceType(str, Enum):
    observed_fact = "observed_fact"
    correlated_evidence = "correlated_evidence"
    inferred_hypothesis = "inferred_hypothesis"
    suggested_remediation = "suggested_remediation"


class EvidenceSource(str, Enum):
    metric = "metric"
    log = "log"
    trace = "trace"
    graph = "graph"


class EvidenceItem(BaseModel):
    id: str = Field(..., description="Unique evidence ID")
    evidence_type: EvidenceType = Field(..., description="Evidence classification tier")
    source: EvidenceSource = Field(..., description="Telemetry source modality")
    title: str = Field(..., description="Concise human-readable evidence title")
    description: str = Field(..., description="Detailed factual explanation")
    observed_at: str = Field(..., description="ISO 8601 occurrence timestamp")
    payload_reference: Dict[str, str] = Field(
        default_factory=dict,
        description="Pointers to trace_id, span_id, log_id, or metric window"
    )


class IncidentHypothesis(BaseModel):
    candidate_service: str = Field(..., description="Suspected root cause service or infrastructure node")
    confidence: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="Deterministic heuristic confidence score C in [0.0, 1.0]"
    )
    confidence_breakdown: Dict[str, float] = Field(
        ...,
        description="Score components: c_temporal, c_graph, c_log, c_metric"
    )
    explanation: str = Field(..., description="Deterministic explainable reasoning chain")
    is_conclusive: bool = Field(
        ...,
        description="True if confidence >= 0.5. False indicates 'Further investigation required'"
    )


class IncidentItem(BaseModel):
    id: str = Field(..., description="Unique incident identifier")
    title: str = Field(..., description="Incident title summarizing issue")
    status: IncidentStatus = Field(default=IncidentStatus.open, description="Current incident workflow state")
    severity: IncidentSeverity = Field(..., description="Incident severity level")
    root_cause_service: str = Field(..., description="Identified candidate root cause service")
    confidence: float = Field(..., ge=0.0, le=1.0, description="Heuristic RCA confidence score")
    confidence_label: str = Field(..., description="'High Confidence' | 'Moderate Confidence' | 'Further investigation required'")
    affected_services: List[str] = Field(..., description="List of services experiencing cascade anomalies")
    started_at: str = Field(..., description="ISO 8601 incident detection start time")
    resolved_at: Optional[str] = Field(default=None, description="ISO 8601 incident resolution time")


class IncidentDetailResponse(IncidentItem):
    hypothesis: IncidentHypothesis
    evidence: List[EvidenceItem] = Field(default_factory=list, description="Categorized evidence items")
    related_anomalies: List[AnomalyItem] = Field(default_factory=list, description="Statistical anomalies linked to this incident")
    supporting_logs: List[Dict[str, str]] = Field(default_factory=list, description="Top correlated error logs")
    relevant_traces: List[str] = Field(default_factory=list, description="Exemplar trace IDs illustrating failure path")
    assigned_user_id: Optional[str] = Field(None, description="User ID of current assignee")
    evidence_counts: Optional[Dict[str, int]] = Field(default_factory=dict, description="Total evidence counts and stored caps")


class IncidentListResponse(BaseModel):
    incidents: List[IncidentItem]
    total: int


class IncidentStatusUpdateRequest(BaseModel):
    status: IncidentStatus = Field(..., description="Target status ('open', 'acknowledged', 'resolved')")
    notes: Optional[str] = Field(None, max_length=1000, description="Optional transition note or reason")


class IncidentAssignRequest(BaseModel):
    assigned_user_id: Optional[str] = Field(None, description="UUID of assignee in organization, or null to unassign")


class IncidentEventItem(BaseModel):
    id: str = Field(..., description="Unique event ID")
    incident_id: str = Field(..., description="Parent incident ID")
    event_type: str = Field(..., description="Event type: 'created', 'status_change', 'assigned', 'unassigned', 'auto_resolved', 'regrouped', 'comment'")
    actor_id: Optional[str] = Field(None, description="User ID of acting user, or null if system-generated")
    actor_email: Optional[str] = Field(None, description="Email of acting user")
    data: Dict[str, Any] = Field(default_factory=dict, description="Contextual event payload")
    created_at: str = Field(..., description="ISO 8601 creation timestamp")


class IncidentTimelineResponse(BaseModel):
    incident_id: str
    events: List[IncidentEventItem]
    total: int
