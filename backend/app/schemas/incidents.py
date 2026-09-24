from enum import Enum
from typing import Dict, List, Optional
from pydantic import BaseModel, Field
from app.schemas.anomalies import AnomalyItem


class IncidentSeverity(str, Enum):
    critical = "critical"
    major = "major"
    minor = "minor"


class IncidentStatus(str, Enum):
    active = "active"
    acknowledged = "acknowledged"
    resolved = "resolved"
    reopened = "reopened"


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
    status: IncidentStatus = Field(default=IncidentStatus.active, description="Current incident workflow state")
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


class IncidentListResponse(BaseModel):
    incidents: List[IncidentItem]
    total: int
