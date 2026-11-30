import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class AuditEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    occurred_at: datetime
    actor_user_id: uuid.UUID | None
    actor_label: str
    action: str
    entity_type: str | None
    entity_id: str | None
    summary: str
    changes: dict[str, Any] | None
    ip_address: str | None
    request_id: str | None
