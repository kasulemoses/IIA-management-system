"""Outgoing SMS.

Like email, SMS goes through the outbox (`app.modules.messaging.outbox`) and the
delivery worker hands it to a transport. Until Afro SMS grants API access the
only real transport is `console`, which writes the text to the server log.
"""

import logging
import re
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Protocol

from app.core.config import get_settings

logger = logging.getLogger(__name__)

# Uganda numbers are 9 digits after the country code; other countries vary.
_DIGITS = re.compile(r"\D+")


def normalize_phone(raw: str | None, default_country_code: str = "256") -> str | None:
    """Return the number in international form (+256772123456), or None if it
    cannot be a mobile number. Accepts 0772 123456, 256772123456, +256 772-123456.
    """
    if not raw:
        return None
    text = raw.strip()
    digits = _DIGITS.sub("", text)
    if text.startswith("+"):
        number = digits
    elif text.startswith("00"):
        number = digits[2:]
    elif digits.startswith("0"):
        number = default_country_code + digits[1:]
    elif digits.startswith(default_country_code):
        number = digits
    elif len(digits) == 9:  # 772123456 with the leading 0 left off
        number = default_country_code + digits
    else:
        number = digits
    if not 10 <= len(number) <= 15:
        return None
    if number.startswith("256") and len(number) != 12:
        return None
    return f"+{number}"


@dataclass(frozen=True)
class SmsMessage:
    to: str
    text: str


class SmsTransport(Protocol):
    name: str

    def deliver(self, message: SmsMessage) -> str | None: ...


class ConsoleSmsSender:
    name = "console"

    def deliver(self, message: SmsMessage) -> str | None:
        logger.info("SMS to=%s (%d chars)\n%s", message.to, len(message.text), message.text)
        return None


@dataclass
class MemorySmsSender:
    outbox: list[SmsMessage] = field(default_factory=list)
    name: str = "memory"

    def deliver(self, message: SmsMessage) -> str | None:
        self.outbox.append(message)
        return None


@lru_cache
def _transport_for(backend: str) -> SmsTransport:
    if backend == "memory":
        return MemorySmsSender()
    return ConsoleSmsSender()


def get_sms_transport() -> SmsTransport:
    return _transport_for(get_settings().sms_backend)
