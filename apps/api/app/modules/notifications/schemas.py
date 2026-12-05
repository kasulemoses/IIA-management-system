import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: str
    title: str
    body: str
    link: str | None
    created_at: datetime
    read_at: datetime | None


class NotificationsOut(BaseModel):
    unread: int
    unread_notices: int
    items: list[NotificationOut]


class MarkReadIn(BaseModel):
    """Leave `ids` out to mark everything read."""

    ids: list[uuid.UUID] | None = Field(default=None, max_length=100)


class MarkReadOut(BaseModel):
    marked: int
    unread: int
