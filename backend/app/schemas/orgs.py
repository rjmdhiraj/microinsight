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
    has_ingested_spans: bool
    has_ingested_metrics: bool
    has_ingested_logs: bool
