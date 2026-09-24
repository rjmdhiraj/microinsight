from enum import Enum
from typing import List
from pydantic import BaseModel, Field


class AnomalyMetric(str, Enum):
    latency_p95 = "latency_p95"
    error_rate = "error_rate"
    throughput_rps = "throughput_rps"
    memory_bytes = "memory_bytes"
    cpu_usage = "cpu_usage"


class AnomalySeverity(str, Enum):
    critical = "critical"
    warning = "warning"
    info = "info"


class AnomalyItem(BaseModel):
    id: str = Field(..., description="Unique anomaly detection event ID")
    service_id: str = Field(..., description="Affected service ID")
    service_name: str = Field(..., description="Affected canonical service name")
    metric: AnomalyMetric = Field(..., description="Metric key triggering statistical anomaly")
    severity: AnomalySeverity = Field(..., description="Severity computed from MAD multiple")
    onset_time: str = Field(..., description="ISO 8601 earliest onset timestamp (t_onset)")
    observed_value: float = Field(..., description="Current observed anomalous metric value")
    baseline_median: float = Field(..., description="Rolling baseline median over matching time buckets")
    deviation_mad_multiple: float = Field(..., description="Robust z-score: |x - median| / (1.4826 * MAD)")
    unit: str = Field(default="ms", description="Unit of measurement (ms, %, req/s, MB)")
    is_active: bool = Field(default=True, description="True if anomaly persists in current 1-minute bucket")


class AnomalyListResponse(BaseModel):
    anomalies: List[AnomalyItem]
    total: int
