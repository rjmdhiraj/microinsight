from typing import List, Optional
from pydantic import BaseModel, Field


class OrgDetailResponse(BaseModel):
    id: str
    name: str
    slug: str
    is_active: bool
    created_at: str


class OrgUpdateRequest(BaseModel):
    name: Optional[str] = None
    slug: Optional[str] = None


class OrgMemberItem(BaseModel):
    user_id: str
    email: str
    full_name: Optional[str] = None
    role: str
    joined_at: str


class OrgMemberListResponse(BaseModel):
    members: List[OrgMemberItem]


class CreateInviteRequest(BaseModel):
    email: str = Field(..., max_length=255)
    role: str = Field(default="Member", pattern="^(Owner|Member)$")


class InviteItem(BaseModel):
    id: str
    email: str
    role: str
    expires_at: str
    created_at: str


class InviteListResponse(BaseModel):
    invites: List[InviteItem]


class IngestionCheckResponse(BaseModel):
    status: str = Field(description="Ingestion health status: no_data_yet, wrong_key, data_without_service_name, data_without_trace_links, or success")
    message: str = Field(description="Human-readable status advice or troubleshooting guidance")
    services: List[str] = Field(default_factory=list, description="List of recognized microservice names")
    has_ingested_spans: bool = False
    has_ingested_metrics: bool = False
    has_ingested_logs: bool = False
