"""Outgoing email.

Business code calls `sender.send(EmailMessage(...))`. In the running app the
sender is the outbox (`app.modules.messaging.outbox`): the message is saved in
the same transaction as the action, and the delivery worker hands it to a
transport below (SMTP, or the log).
"""

import logging
import smtplib
from dataclasses import dataclass, field
from email.message import EmailMessage as MimeMessage
from functools import lru_cache
from typing import Annotated, Protocol

from fastapi import Depends
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.db import get_db

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Attachment:
    filename: str
    content: bytes
    mime_type: str = "application/pdf"


@dataclass(frozen=True)
class EmailMessage:
    to: str
    subject: str
    text: str
    attachments: tuple[Attachment, ...] = ()
    # Message kind, shown on the staff Messages page (e.g. "renewal.reminder").
    category: str = "general"
    # Contains a sign-in or password link: staff can see it was sent, not its text.
    sensitive: bool = False


class EmailSender(Protocol):
    def send(self, message: EmailMessage) -> None: ...


class EmailTransport(Protocol):
    """Hands one message to a provider. Returns the provider's reference, if any."""

    name: str

    def deliver(self, message: EmailMessage) -> str | None: ...


class DeliveryError(Exception):
    """The provider refused the message. `permanent` = retrying will not help."""

    def __init__(self, message: str, *, permanent: bool = False) -> None:
        super().__init__(message)
        self.permanent = permanent


# --- Transports --------------------------------------------------------------


class ConsoleEmailSender:
    """Development, and production until email is set up: write emails to the log."""

    name = "console"

    def deliver(self, message: EmailMessage) -> str | None:
        names = ", ".join(a.filename for a in message.attachments) or "none"
        logger.info(
            "EMAIL to=%s subject=%s attachments=%s\n%s",
            message.to,
            message.subject,
            names,
            message.text,
        )
        return None

    def send(self, message: EmailMessage) -> None:
        self.deliver(message)


@dataclass
class MemoryEmailSender:
    """Tests: keep emails in a list."""

    outbox: list[EmailMessage] = field(default_factory=list)
    name: str = "memory"

    def deliver(self, message: EmailMessage) -> str | None:
        self.outbox.append(message)
        return None

    def send(self, message: EmailMessage) -> None:
        self.deliver(message)


class SmtpEmailSender:
    name = "smtp"

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def deliver(self, message: EmailMessage) -> str | None:
        s = self._settings
        mime = MimeMessage()
        mime["From"] = s.email_from
        mime["To"] = message.to
        mime["Subject"] = message.subject
        if s.email_reply_to:
            mime["Reply-To"] = s.email_reply_to
        mime.set_content(message.text)
        for attachment in message.attachments:
            maintype, subtype = attachment.mime_type.split("/", 1)
            mime.add_attachment(
                attachment.content,
                maintype=maintype,
                subtype=subtype,
                filename=attachment.filename,
            )
        try:
            with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=15) as smtp:
                if s.smtp_use_tls:
                    smtp.starttls()
                if s.smtp_username and s.smtp_password:
                    smtp.login(s.smtp_username, s.smtp_password.get_secret_value())
                smtp.send_message(mime)
        except smtplib.SMTPRecipientsRefused as exc:
            raise DeliveryError(f"Address refused: {exc}", permanent=True) from exc
        except (smtplib.SMTPException, OSError) as exc:
            raise DeliveryError(f"SMTP error: {exc}") from exc
        return mime.get("Message-ID")


@lru_cache
def _transport_for(backend: str) -> EmailTransport:
    settings = get_settings()
    if backend == "smtp":
        return SmtpEmailSender(settings)
    if backend == "memory":
        return MemoryEmailSender()
    return ConsoleEmailSender()


def get_email_transport() -> EmailTransport:
    """The transport the delivery worker uses."""
    return _transport_for(get_settings().email_backend)


def get_email_sender(db: Annotated[Session, Depends(get_db)]) -> EmailSender:
    """FastAPI dependency: queue emails in the request's own transaction."""
    # Imported here: the messaging module itself imports this one.
    from app.modules.messaging.outbox import OutboxEmailSender  # noqa: PLC0415

    return OutboxEmailSender(db)
