from pydantic import BaseModel, Field
from typing import List, Dict, Any, Optional


class LogItem(BaseModel):
    id: Optional[str] = None
    timestamp: str = Field(..., description="ISO 8601 UTC timestamp")
    service_name: str = Field(..., description="Service emitting the log")
    severity_number: int = Field(9, description="OTLP severity number (1-24)")
    severity_text: str = Field("INFO", description="Log severity text (DEBUG, INFO, WARN, ERROR)")
    body: str = Field(..., description="Plain-text log message")
    trace_id: Optional[str] = Field(None, description="Correlated trace identifier")
    span_id: Optional[str] = Field(None, description="Correlated span identifier")
    attributes: Dict[str, Any] = Field(default_factory=dict, description="Structured log attributes")
    resources: Dict[str, Any] = Field(default_factory=dict, description="Resource attributes")


class LogListResponse(BaseModel):
    logs: List[LogItem] = Field(default_factory=list)
    total: int = Field(0, description="Total matching log count")
    next_cursor: Optional[str] = Field(None, description="Cursor for pagination")


class SpanItem(BaseModel):
    span_id: str
    parent_span_id: Optional[str] = None
    service_name: str
    span_name: str
    span_kind: str
    status_code: str
    status_message: str = ""
    duration_ns: int
    duration_ms: float
    start_time: str
    end_time: str
    attributes: Dict[str, Any] = Field(default_factory=dict)
    events: List[Dict[str, Any]] = Field(default_factory=list)
    children: List["SpanItem"] = Field(default_factory=list)


class TraceDetailResponse(BaseModel):
    trace_id: str
    root_service: str
    duration_ms: float
    start_time: str
    end_time: str
    span_count: int
    spans: List[SpanItem] = Field(default_factory=list)


class MetricPoint(BaseModel):
    timestamp: str
    value: float


class MetricSeries(BaseModel):
    service_name: str
    metric_name: str
    unit: Optional[str] = None
    points: List[MetricPoint] = Field(default_factory=list)


class MetricListResponse(BaseModel):
    time_range: str
    metrics: List[MetricSeries] = Field(default_factory=list)
