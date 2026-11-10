from datetime import datetime
import json
from typing import Any, Dict, Optional
from pydantic import BaseModel, Field, field_validator


class DeploymentEventRequest(BaseModel):
    service_name: str = Field(..., min_length=1, max_length=128, description="Target service name")
    version: str = Field(..., min_length=1, max_length=64, description="Deployed version or commit SHA")
    service_id: Optional[str] = Field(None, description="Optional service UUID if known")
    deployed_by: Optional[str] = Field(None, max_length=128, description="Deployer, author, or CI pipeline")
    deployed_at: Optional[datetime] = Field(None, description="Deployment timestamp (defaults to UTC now)")
    environment: Optional[str] = Field("production", max_length=64, description="Deployment environment")
    metadata: Optional[Dict[str, Any]] = Field(default_factory=dict, description="Arbitrary deployment metadata")

    @field_validator("metadata")
    @classmethod
    def validate_metadata_size(cls, v: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        if v:
            encoded = json.dumps(v)
            if len(encoded) > 16384:  # 16 KB cap
                raise ValueError("Deployment metadata payload exceeds 16KB limit")
        return v


class DeploymentEventResponse(BaseModel):
    id: str
    org_id: str
    service_id: Optional[str] = None
    service_name: str
    version: str
    deployed_by: Optional[str] = None
    deployed_at: datetime
    metadata: Dict[str, Any]
    created_at: datetime
