import uuid
from datetime import datetime

from pydantic import BaseModel, EmailStr, Field

from app.modules.access.schemas import GrantOut, RoleRef
from app.modules.approvals.schemas import ApprovalOut


class StaffUserOut(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    is_active: bool
    mfa_enabled: bool
    invitation_pending: bool
    last_login_at: datetime | None
    locked_until: datetime | None = None
    created_at: datetime
    roles: list[RoleRef]


class StaffInvite(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=200)
    roles: list[str] = Field(default_factory=list, max_length=10)


class StaffUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=200)
    is_active: bool | None = None


class GrantResult(BaseModel):
    """A role change either happened (`grant`) or awaits approval (`approval`)."""

    grant: GrantOut | None = None
    approval: ApprovalOut | None = None


class StaffInviteResult(BaseModel):
    user: StaffUserOut
    role_changes: list[GrantResult]
