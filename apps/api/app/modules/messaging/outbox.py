"""Queue emails and SMS in the caller's transaction.

The message is only sent if the transaction commits, and it is sent even if the
provider is down at that moment: the delivery worker retries it.
"""

import threading
import uuid

from sqlalchemy import event
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.email import EmailMessage
from app.core.sms import normalize_phone
from app.modules.messaging.models import (
    Channel,
    MessageStatus,
    OutboundAttachment,
    OutboundMessage,
)

# Set after a commit that queued something, so the worker sends it right away
# instead of waiting for its next poll.
wake_worker = threading.Event()

_LISTENING_KEY = "messaging.wake_listener"


def wake_after_commit(db: Session) -> None:
    if db.info.get(_LISTENING_KEY):
        return
    db.info[_LISTENING_KEY] = True

    def _on_commit(session: Session) -> None:
        session.info.pop(_LISTENING_KEY, None)
        wake_worker.set()

    def _on_rollback(session: Session, _previous: object) -> None:
        session.info.pop(_LISTENING_KEY, None)

    event.listen(db, "after_commit", _on_commit, once=True)
    event.listen(db, "after_soft_rollback", _on_rollback, once=True)


def enqueue_email(
    db: Session, message: EmailMessage, *, announcement_id: uuid.UUID | None = None
) -> OutboundMessage | None:
    to = message.to.strip()
    if not to:
        return None
    row = OutboundMessage(
        channel=Channel.EMAIL,
        status=MessageStatus.QUEUED,
        to=to,
        subject=message.subject[:300],
        body=message.text,
        category=message.category,
        sensitive=message.sensitive,
        announcement_id=announcement_id,
    )
    db.add(row)
    db.flush()
    for attachment in message.attachments:
        db.add(
            OutboundAttachment(
                message_id=row.id,
                filename=attachment.filename,
                mime_type=attachment.mime_type,
                content=attachment.content,
            )
        )
    wake_after_commit(db)
    return row


def enqueue_sms(
    db: Session,
    phone: str | None,
    text: str,
    *,
    category: str = "general",
    announcement_id: uuid.UUID | None = None,
) -> OutboundMessage | None:
    """Queue an SMS. Returns None (nothing queued) if the number isn't usable."""
    number = normalize_phone(phone, get_settings().sms_default_country_code)
    if number is None or not text.strip():
        return None
    row = OutboundMessage(
        channel=Channel.SMS,
        status=MessageStatus.QUEUED,
        to=number,
        body=text.strip(),
        category=category,
        announcement_id=announcement_id,
    )
    db.add(row)
    db.flush()
    wake_after_commit(db)
    return row


class OutboxEmailSender:
    """The EmailSender the app uses: queues instead of sending."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def send(self, message: EmailMessage) -> None:
        enqueue_email(self._db, message)
