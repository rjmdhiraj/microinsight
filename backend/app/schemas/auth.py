from typing import List, Optional
from pydantic import BaseModel, Field


class RegisterRequest(BaseModel):
    email: str = Field(..., max_length=255, description="User email address")
    password: str = Field(..., min_length=8, description="User password (min 8 characters)")
    full_name: Optional[str] = Field(default="User", description="User full name")


class RegisterResponse(BaseModel):
    status: str = "ok"
    message: str = "If this email is not already registered, a verification link has been sent."


class VerifyEmailRequest(BaseModel):
    token: str = Field(..., description="Email verification token")


class LoginRequest(BaseModel):
    email: str = Field(..., max_length=255)
    password: str


class LoginResponse(BaseModel):
    user_id: str
    email: str
    org_id: str
    role: str
    csrf_token: str


class PasswordResetRequest(BaseModel):
    email: str = Field(..., max_length=255)


class PasswordResetConfirmRequest(BaseModel):
    token: str
    new_password: str = Field(..., min_length=8)


class UserMeResponse(BaseModel):
    id: str
    email: str
    full_name: Optional[str]
    is_active: bool
    is_verified: bool
    org_id: str
    org_name: str
    role: str


class SessionItem(BaseModel):
    id: str
    ip_address: Optional[str] = None
    user_agent: Optional[str] = None
    created_at: str
    last_activity_at: str
    is_current: bool = False


class SessionListResponse(BaseModel):
    sessions: List[SessionItem]


class SwitchOrgRequest(BaseModel):
    org_id: str = Field(..., description="Target organization UUID to switch active session to")


class SwitchOrgResponse(BaseModel):
    status: str = "ok"
    org_id: str
    role: str
