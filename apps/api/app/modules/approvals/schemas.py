import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.modules.identity.schemas import UserRef


class ApprovalOut(BaseModel):
    id: uuid.UUID
    action: str
    status: str
    summary: str
    payload: dict[str, Any]
    entity_type: str | None
    entity_id: str | None
    target_user: UserRef | None
    requested_by: UserRef
    requested_at: datetime
    request_note: str | None
    decided_by: UserRef | None
    decided_at: datetime | None
    decision_note: str | None
    result: dict[str, Any] | None


class ApproveBody(BaseModel):
    note: str | None = Field(default=None, max_length=2000)


class RejectBody(BaseModel):
    note: str = Field(min_length=3, max_length=2000)
