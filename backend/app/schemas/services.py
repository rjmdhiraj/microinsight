from enum import Enum
from typing import List, Optional
from pydantic import BaseModel, Field


class ServiceStatus(str, Enum):
    healthy = "healthy"
    degraded = "degraded"
    critical = "critical"
    unknown = "unknown"
    maintenance = "maintenance"


class ServiceItem(BaseModel):
    id: str = Field(..., description="Unique service identifier")
    name: str = Field(..., description="Canonical service name")
    environment: str = Field(default="production", description="Environment tier (production, staging)")
    status: ServiceStatus = Field(..., description="Current derived health status")
    error_rate: float = Field(..., ge=0.0, le=100.0, description="Rolling 5-minute error rate percentage")
    p95_latency_ms: float = Field(..., ge=0.0, description="p95 latency in milliseconds")
    throughput_rps: float = Field(..., ge=0.0, description="Current throughput in requests per second")
    instance_count: int = Field(default=1, ge=0, description="Active running container/pod instances")
    created_at: str = Field(..., description="ISO 8601 registration timestamp")
    updated_at: str = Field(..., description="ISO 8601 last telemetry update timestamp")


class ServiceDetail(ServiceItem):
    dependencies: List[str] = Field(default_factory=list, description="Downstream services called by this service")
    callers: List[str] = Field(default_factory=list, description="Upstream services calling this service")


class ServiceListResponse(BaseModel):
    services: List[ServiceItem]
    total: int
