"""Single source of "now" so tests can move time (e.g. delegation expiry)."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

from app.core.config import get_settings

_offset = timedelta(0)


def utcnow() -> datetime:
    return datetime.now(UTC) + _offset


@contextmanager
def travel(delta: timedelta) -> Iterator[None]:
    """Test helper: shift `utcnow()` by `delta` inside the block."""
    global _offset  # noqa: PLW0603 - deliberate test hook
    previous = _offset
    _offset = previous + delta
    try:
        yield
    finally:
        _offset = previous


@lru_cache
def _zone(name: str) -> ZoneInfo:
    return ZoneInfo(name)


def local_zone() -> ZoneInfo:
    """The organisation's timezone (Africa/Kampala by default)."""
    return _zone(get_settings().timezone)


def local_time(value: datetime) -> datetime:
    """Convert to the organisation's timezone (Africa/Kampala by default)."""
    return value.astimezone(_zone(get_settings().timezone))


def format_local(value: datetime) -> str:
    """Human-readable local time for summaries, e.g. '07 Dec 2026 17:00 EAT'."""
    local = local_time(value)
    return f"{local:%d %b %Y %H:%M} {local.tzname()}"
