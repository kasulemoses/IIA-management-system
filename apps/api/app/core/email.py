"""Outgoing email.

Phase 1 sends synchronously. A transactional outbox (retries, SMS, templates)
replaces the call sites in the notifications phase.
"""

import logging
import smtplib
from dataclasses import dataclass, field
from email.message import EmailMessage as MimeMessage
from functools import lru_cache
from typing import Protocol

from app.core.config import Settings, get_settings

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


class EmailSender(Protocol):
    def send(self, message: EmailMessage) -> None: ...


class ConsoleEmailSender:
    """Development: print emails to the log."""

    def send(self, message: EmailMessage) -> None:
        names = ", ".join(a.filename for a in message.attachments) or "none"
        logger.info(
            "EMAIL to=%s subject=%s attachments=%s\n%s",
            message.to,
            message.subject,
            names,
            message.text,
        )


@dataclass
class MemoryEmailSender:
    """Tests: keep emails in a list."""

    outbox: list[EmailMessage] = field(default_factory=list)

    def send(self, message: EmailMessage) -> None:
        self.outbox.append(message)


class SmtpEmailSender:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def send(self, message: EmailMessage) -> None:
        s = self._settings
        mime = MimeMessage()
        mime["From"] = s.email_from
        mime["To"] = message.to
        mime["Subject"] = message.subject
        mime.set_content(message.text)
        for attachment in message.attachments:
            maintype, subtype = attachment.mime_type.split("/", 1)
            mime.add_attachment(
                attachment.content,
                maintype=maintype,
                subtype=subtype,
                filename=attachment.filename,
            )
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=15) as smtp:
            if s.smtp_use_tls:
                smtp.starttls()
            if s.smtp_username and s.smtp_password:
                smtp.login(s.smtp_username, s.smtp_password.get_secret_value())
            smtp.send_message(mime)


@lru_cache
def _sender_for(backend: str) -> EmailSender:
    settings = get_settings()
    if backend == "smtp":
        return SmtpEmailSender(settings)
    if backend == "memory":
        return MemoryEmailSender()
    return ConsoleEmailSender()


def get_email_sender() -> EmailSender:
    """FastAPI dependency."""
    return _sender_for(get_settings().email_backend)
