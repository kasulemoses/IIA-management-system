import uuid
from datetime import date, datetime

from pydantic import BaseModel, Field

from app.modules.messaging.models import AnnouncementAudience


class MessageOut(BaseModel):
    id: uuid.UUID
    channel: str
    status: str
    to: str
    subject: str
    category: str
    sensitive: bool
    attempts: int
    last_error: str | None
    created_at: datetime
    sent_at: datetime | None
    next_attempt_at: datetime | None
    backend: str | None
    # True when the message was only written to the server log, not delivered.
    log_only: bool


class MessageDetail(MessageOut):
    body: str | None  # None for sensitive messages
    attachments: list[str]
    provider_ref: str | None


class DeliverySummary(BaseModel):
    email_backend: str
    sms_backend: str
    email_delivers: bool
    sms_delivers: bool
    queued: int
    failed: int
    sent_last_24h: int


class TemplateOut(BaseModel):
    key: str
    name: str
    description: str
    placeholders: dict[str, str]
    subject: str
    body: str
    sms_body: str | None
    enabled: bool
    customised: bool
    default_subject: str
    default_body: str
    default_sms_body: str | None
    updated_at: datetime | None


class TemplateUpdate(BaseModel):
    subject: str = Field(min_length=1, max_length=300)
    body: str = Field(min_length=1, max_length=10000)
    sms_body: str | None = Field(default=None, max_length=480)
    enabled: bool = True


class JobOut(BaseModel):
    key: str
    name: str
    last_run_date: date | None
    last_finished_at: datetime | None
    last_result: str | None


class JobsOut(BaseModel):
    daily_hour: int
    worker_running: bool
    jobs: list[JobOut]


class AnnouncementIn(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    body: str = Field(min_length=1, max_length=20000)
    sms_body: str | None = Field(default=None, max_length=480)
    audience: AnnouncementAudience = AnnouncementAudience.ALL_MEMBERS
    event_id: uuid.UUID | None = None
    send_email: bool = True
    send_sms: bool = False
    post_notice: bool = False


class ReachOut(BaseModel):
    people: int
    emails: int
    phones: int


class AnnouncementOut(BaseModel):
    id: uuid.UUID
    title: str
    body: str
    sms_body: str | None
    audience: str
    audience_label: str
    event_id: uuid.UUID | None
    event_title: str | None
    send_email: bool
    send_sms: bool
    post_notice: bool
    status: str
    approval_request_id: uuid.UUID | None
    decision_note: str | None
    email_count: int
    sms_count: int
    sent_at: datetime | None
    created_at: datetime
    created_by: str | None
    # Delivery progress of the queued messages (sent announcements).
    delivered: int
    failed: int
