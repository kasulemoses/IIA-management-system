"""Send queued messages, retrying failures with growing gaps."""

import logging
import uuid
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.clock import utcnow
from app.core.config import Settings
from app.core.email import Attachment, DeliveryError, EmailMessage, EmailTransport
from app.core.sms import SmsMessage, SmsTransport
from app.modules.messaging.models import (
    Channel,
    MessageStatus,
    OutboundAttachment,
    OutboundMessage,
)

logger = logging.getLogger(__name__)

# Wait before attempt 2, 3, ... (the last value repeats).
RETRY_DELAYS = (
    timedelta(minutes=1),
    timedelta(minutes=5),
    timedelta(minutes=15),
    timedelta(hours=1),
    timedelta(hours=3),
    timedelta(hours=6),
)


def retry_delay(attempts: int) -> timedelta:
    return RETRY_DELAYS[min(attempts - 1, len(RETRY_DELAYS) - 1)]


def _deliver_one(
    db: Session,
    row: OutboundMessage,
    *,
    email: EmailTransport,
    sms: SmsTransport,
    settings: Settings,
) -> None:
    row.attempts += 1
    try:
        if row.channel == Channel.EMAIL:
            attachments = db.scalars(
                select(OutboundAttachment).where(OutboundAttachment.message_id == row.id)
            ).all()
            ref = email.deliver(
                EmailMessage(
                    to=row.to,
                    subject=row.subject,
                    text=row.body,
                    attachments=tuple(
                        Attachment(a.filename, a.content, a.mime_type) for a in attachments
                    ),
                    category=row.category,
                    sensitive=row.sensitive,
                )
            )
            row.backend = email.name
        else:
            ref = sms.deliver(SmsMessage(to=row.to, text=row.body))
            row.backend = sms.name
    except Exception as exc:
        permanent = isinstance(exc, DeliveryError) and exc.permanent
        row.last_error = str(exc)[:2000] or exc.__class__.__name__
        if permanent or row.attempts >= settings.outbox_max_attempts:
            row.status = MessageStatus.FAILED
        else:
            row.next_attempt_at = utcnow() + retry_delay(row.attempts)
        logger.warning(
            "Message %s to %s failed (attempt %d): %s", row.id, row.to, row.attempts, exc
        )
        return
    row.status = MessageStatus.SENT
    row.sent_at = utcnow()
    row.provider_ref = ref[:300] if ref else None
    row.last_error = None


def deliver_due(
    sessions: sessionmaker[Session],
    *,
    email: EmailTransport,
    sms: SmsTransport,
    settings: Settings,
    limit: int = 50,
) -> int:
    """Send up to `limit` due messages; returns how many were attempted.

    Each message is locked (SKIP LOCKED) and committed on its own, so several
    servers can share the work and one slow provider call holds back nothing else.
    """
    attempted = 0
    while attempted < limit:
        with sessions() as db, db.begin():
            row = db.scalar(
                select(OutboundMessage)
                .where(
                    OutboundMessage.status == MessageStatus.QUEUED,
                    OutboundMessage.next_attempt_at <= utcnow(),
                )
                .order_by(OutboundMessage.next_attempt_at, OutboundMessage.created_at)
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            if row is None:
                return attempted
            _deliver_one(db, row, email=email, sms=sms, settings=settings)
        attempted += 1
    return attempted


def deliver_now(
    db: Session,
    message_ids: list[uuid.UUID],
    *,
    email: EmailTransport,
    sms: SmsTransport,
    settings: Settings,
) -> None:
    """Send specific queued messages in the caller's session (tests, CLI)."""
    rows = db.scalars(
        select(OutboundMessage)
        .where(
            OutboundMessage.id.in_(message_ids),
            OutboundMessage.status == MessageStatus.QUEUED,
        )
        .with_for_update()
    ).all()
    for row in rows:
        _deliver_one(db, row, email=email, sms=sms, settings=settings)
