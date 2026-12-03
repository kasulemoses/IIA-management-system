"""Outgoing email.

Business code calls `sender.send(EmailMessage(...))`. In the running app the
sender is the outbox (`app.modules.messaging.outbox`): the message is saved in
the same transaction as the action, and the delivery worker hands it to a
transport below (SMTP, the Firebase "Trigger Email" extension, or the log).
"""

import base64
import json
import logging
import smtplib
import threading
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from email.message import EmailMessage as MimeMessage
from functools import lru_cache
from typing import Annotated, Any, Protocol

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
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


# Firestore holds at most 1 MiB per document; leave room for the other fields.
FIRESTORE_MAX_ATTACHMENT_BYTES = 700 * 1024


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _fs_value(value: Any) -> dict[str, Any]:
    """Python value -> Firestore REST typed value."""
    if isinstance(value, str):
        return {"stringValue": value}
    if isinstance(value, dict):
        return {"mapValue": {"fields": {k: _fs_value(v) for k, v in value.items()}}}
    if isinstance(value, list):
        return {"arrayValue": {"values": [_fs_value(v) for v in value]}}
    raise TypeError(f"Unsupported Firestore value: {type(value)!r}")


class FirestoreEmailSender:
    """Writes each email to the collection watched by Firebase's "Trigger Email"
    extension, which sends it through the SMTP account configured there.

    Uses Firestore's REST API with a service account, so no Google SDK is needed.
    """

    name = "firestore"
    _scope = "https://www.googleapis.com/auth/datastore"

    def __init__(self, settings: Settings) -> None:
        if settings.firebase_service_account_json is None:
            raise RuntimeError("FIREBASE_SERVICE_ACCOUNT_JSON is not set.")
        account = json.loads(settings.firebase_service_account_json.get_secret_value())
        self._email = account["client_email"]
        self._project = account["project_id"]
        self._token_uri = account.get("token_uri", "https://oauth2.googleapis.com/token")
        key = serialization.load_pem_private_key(account["private_key"].encode(), password=None)
        if not isinstance(key, rsa.RSAPrivateKey):
            raise RuntimeError("The Firebase service account key must be an RSA key.")
        self._key = key
        self._settings = settings
        self._token: str | None = None
        self._token_expires = 0.0
        self._lock = threading.Lock()

    def _access_token(self) -> str:
        with self._lock:
            now = time.time()
            if self._token and now < self._token_expires - 60:
                return self._token
            header = _b64url(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
            claims = _b64url(
                json.dumps(
                    {
                        "iss": self._email,
                        "scope": self._scope,
                        "aud": self._token_uri,
                        "iat": int(now),
                        "exp": int(now) + 3600,
                    }
                ).encode()
            )
            signing_input = f"{header}.{claims}".encode()
            signature = self._key.sign(signing_input, padding.PKCS1v15(), hashes.SHA256())
            assertion = f"{header}.{claims}.{_b64url(signature)}"
            body = urllib.parse.urlencode(
                {
                    "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                    "assertion": assertion,
                }
            ).encode()
            data = self._post(self._token_uri, body, "application/x-www-form-urlencoded")
            self._token = str(data["access_token"])
            self._token_expires = now + float(data.get("expires_in", 3600))
            return self._token

    @staticmethod
    def _post(url: str, body: bytes, content_type: str, token: str | None = None) -> dict[str, Any]:
        headers = {"Content-Type": content_type}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        request = urllib.request.Request(url, data=body, headers=headers, method="POST")  # noqa: S310
        try:
            with urllib.request.urlopen(request, timeout=20) as response:  # noqa: S310
                result: dict[str, Any] = json.loads(response.read() or b"{}")
                return result
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode(errors="replace")[:500]
            # 4xx other than auth/rate limits will fail the same way next time.
            permanent = 400 <= exc.code < 500 and exc.code not in {401, 403, 408, 429}
            raise DeliveryError(f"Firebase HTTP {exc.code}: {detail}", permanent=permanent) from exc
        except (urllib.error.URLError, OSError) as exc:
            raise DeliveryError(f"Could not reach Firebase: {exc}") from exc

    def deliver(self, message: EmailMessage) -> str | None:
        size = sum(len(a.content) for a in message.attachments)
        if size > FIRESTORE_MAX_ATTACHMENT_BYTES:
            raise DeliveryError(
                f"Attachments total {size // 1024} KB; Firebase email allows about "
                f"{FIRESTORE_MAX_ATTACHMENT_BYTES // 1024} KB.",
                permanent=True,
            )
        mail: dict[str, Any] = {"subject": message.subject, "text": message.text}
        if message.attachments:
            mail["attachments"] = [
                {
                    "filename": a.filename,
                    "content": base64.b64encode(a.content).decode(),
                    "encoding": "base64",
                    "contentType": a.mime_type,
                }
                for a in message.attachments
            ]
        doc: dict[str, Any] = {"to": message.to, "message": mail}
        if self._settings.email_from:
            doc["from"] = self._settings.email_from
        if self._settings.email_reply_to:
            doc["replyTo"] = self._settings.email_reply_to
        collection = urllib.parse.quote(self._settings.firestore_mail_collection, safe="")
        url = (
            f"https://firestore.googleapis.com/v1/projects/{self._project}"
            f"/databases/(default)/documents/{collection}"
        )
        body = json.dumps({"fields": {k: _fs_value(v) for k, v in doc.items()}}).encode()
        result = self._post(url, body, "application/json", token=self._access_token())
        name = result.get("name")
        return str(name).rsplit("/", 1)[-1] if name else None


@lru_cache
def _transport_for(backend: str) -> EmailTransport:
    settings = get_settings()
    if backend == "smtp":
        return SmtpEmailSender(settings)
    if backend == "firestore":
        return FirestoreEmailSender(settings)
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
