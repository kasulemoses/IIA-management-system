import uuid
from datetime import datetime
from enum import StrEnum

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.modules.identity.schemas import UserRef


class PermissionOut(BaseModel):
    key: str
    description: str


class RoleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    key: str
    name: str
    description: str
    is_system: bool
    requires_approval: bool
    permissions: list[str]


class GrantStatus(StrEnum):
    ACTIVE = "active"
    SCHEDULED = "scheduled"
    EXPIRED = "expired"
    REVOKED = "revoked"


class RoleRef(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    key: str
    name: str


class GrantOut(BaseModel):
    id: uuid.UUID
    role: RoleRef
    status: GrantStatus
    valid_from: datetime
    valid_until: datetime | None
    reason: str | None
    granted_by: UserRef | None
    approval_request_id: uuid.UUID | None
    created_at: datetime
    revoked_at: datetime | None
    revoked_by: UserRef | None
    revoke_reason: str | None


class GrantCreate(BaseModel):
    role_key: str = Field(min_length=1, max_length=64)
    valid_from: AwareDatetime | None = None
    # Set to delegate access for a limited time; it ends automatically.
    valid_until: AwareDatetime | None = None
    reason: str | None = Field(default=None, max_length=1000)


class GrantRevoke(BaseModel):
    reason: str | None = Field(default=None, max_length=1000)


class ApproversOut(BaseModel):
    count: int
    names: list[str]
