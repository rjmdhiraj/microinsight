from enum import Enum
from typing import List
from pydantic import BaseModel, Field
from app.schemas.services import ServiceStatus


class NodeType(str, Enum):
    service = "service"
    database = "database"
    cache = "cache"
    external = "external"


class TopologyNode(BaseModel):
    id: str = Field(..., description="Node identifier (e.g. service name or db cluster)")
    name: str = Field(..., description="Display label")
    type: NodeType = Field(default=NodeType.service, description="Service or inferred DB/cache/external node")
    status: ServiceStatus = Field(default=ServiceStatus.healthy, description="Derived health status")
    environment: str = Field(default="production", description="Environment tier")
    throughput_rps: float = Field(default=0.0, ge=0.0, description="Aggregate RPS through node")
    error_rate: float = Field(default=0.0, ge=0.0, le=100.0, description="Node error rate percentage")
    p95_latency_ms: float = Field(default=0.0, ge=0.0, description="p95 execution duration in ms")
    is_inferred: bool = Field(default=False, description="True if inferred from span attributes (db.system, peer.service)")


class TopologyEdge(BaseModel):
    id: str = Field(..., description="Edge identifier (source->target)")
    source: str = Field(..., description="Caller node ID")
    target: str = Field(..., description="Callee node ID")
    call_volume: int = Field(default=0, ge=0, description="Total call count in window")
    throughput_rps: float = Field(default=0.0, ge=0.0, description="Call rate in RPS")
    error_rate: float = Field(default=0.0, ge=0.0, le=100.0, description="Call error percentage")
    p95_latency_ms: float = Field(default=0.0, ge=0.0, description="p95 round-trip latency in ms")
    is_anomalous: bool = Field(default=False, description="True if edge latency or error rate is statistically anomalous")


class ServiceTopologyResponse(BaseModel):
    nodes: List[TopologyNode]
    edges: List[TopologyEdge]
    window_start: str = Field(..., description="ISO 8601 evaluation window start")
    window_end: str = Field(..., description="ISO 8601 evaluation window end")
