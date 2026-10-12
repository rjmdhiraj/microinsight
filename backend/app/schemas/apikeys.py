from typing import List, Optional
from pydantic import BaseModel, Field


class ApiKeyItem(BaseModel):
    id: str
    name: str
    key_prefix: str
    is_active: bool
    created_at: str
    last_used_at: Optional[str] = None


class ApiKeyListResponse(BaseModel):
    api_keys: List[ApiKeyItem]


class CreateApiKeyRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)


class CreateApiKeyResponse(BaseModel):
    id: str
    name: str
    key_prefix: str
    api_key: str = Field(..., description="Raw live API key displayed only once")
    created_at: str
