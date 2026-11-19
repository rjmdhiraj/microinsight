from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, field_validator

ALLOWED_SEVERITIES = ("critical", "high", "medium", "low")


class DestinationType(str, Enum):
    slack = "slack"
    email = "email"
    webhook = "webhook"


class DestinationCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=255, description="Human-readable destination name")
    destination_type: DestinationType = Field(..., description="Destination type: 'slack', 'email', 'webhook'")
    config: Dict[str, Any] = Field(..., description="Configuration payload (e.g. webhook_url, recipients, url)")


class DestinationUpdateRequest(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    config: Optional[Dict[str, Any]] = None
    is_active: Optional[bool] = None


class DestinationResponse(BaseModel):
    id: str
    org_id: str
    destination_type: DestinationType
    name: str
    config_masked: Dict[str, Any] = Field(default_factory=dict, description="Redacted config safely omitting secrets")
    is_active: bool
    created_at: str
    updated_at: str


class PolicyCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    destination_id: str = Field(..., description="UUID of target alert destination")
    severity_threshold: str = Field(default="medium", description="Threshold severity: critical, high, medium, low")
    cooldown_minutes: int = Field(default=60, ge=1, le=1440, description="Deduplication cooldown window in minutes")
    escalation_minutes: int = Field(default=0, ge=0, le=1440, description="Re-alert if unacknowledged after N minutes (0 to disable)")
    is_enabled: bool = Field(default=True)

    @field_validator("severity_threshold")
    @classmethod
    def validate_severity(cls, v: str) -> str:
        norm = v.lower().strip()
        if norm not in ALLOWED_SEVERITIES:
            raise ValueError(f"severity_threshold must be one of: {', '.join(ALLOWED_SEVERITIES)}")
        return norm


class PolicyUpdateRequest(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    destination_id: Optional[str] = None
    severity_threshold: Optional[str] = None
    cooldown_minutes: Optional[int] = Field(None, ge=1, le=1440)
    escalation_minutes: Optional[int] = Field(None, ge=0, le=1440)
    is_enabled: Optional[bool] = None

    @field_validator("severity_threshold")
    @classmethod
    def validate_severity_optional(cls, v: Optional[str]) -> Optional[str]:
        if v is not None:
            norm = v.lower().strip()
            if norm not in ALLOWED_SEVERITIES:
                raise ValueError(f"severity_threshold must be one of: {', '.join(ALLOWED_SEVERITIES)}")
            return norm
        return v


class PolicyResponse(BaseModel):
    id: str
    org_id: str
    destination_id: str
    destination_name: Optional[str] = None
    name: str
    severity_threshold: str
    cooldown_minutes: int
    escalation_minutes: int
    is_enabled: bool
    created_at: str
    updated_at: str


class AlertTestRequest(BaseModel):
    destination_id: str = Field(..., description="UUID of destination to test")


class AlertTestResponse(BaseModel):
    success: bool
    status_code: Optional[int] = None
    message: str
    dispatched_at: str
