from typing import List
from pydantic import BaseModel, Field


class OverviewTimeSeriesPoint(BaseModel):
    timestamp: str = Field(..., description="ISO 8601 bucket timestamp")
    rps: float = Field(..., ge=0.0, description="Requests per second")
    error_rate: float = Field(..., ge=0.0, le=100.0, description="Error rate percentage")
    p95_latency_ms: float = Field(..., ge=0.0, description="p95 latency in milliseconds")
    availability: float = Field(..., ge=0.0, le=100.0, description="System-wide availability percentage")
    active_incidents: int = Field(default=0, ge=0, description="Count of concurrently active incidents")


class OverviewSeriesResponse(BaseModel):
    time_range: str = Field(default="1h", description="Selected query duration (e.g. 1h, 6h, 24h, 7d)")
    step_seconds: int = Field(default=60, description="Bucket resolution in seconds")
    points: List[OverviewTimeSeriesPoint]
