"""Write to and query the append-only activity log."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.core.request_meta import RequestMeta
from app.modules.audit.models import AuditEvent
from app.modules.identity.models import User

SYSTEM_ACTOR = "system"


def record(
    db: Session,
    *,
    action: str,
    summary: str,
    actor: User | None = None,
    actor_label: str | None = None,
    meta: RequestMeta | None = None,
    entity_type: str | None = None,
    entity_id: str | uuid.UUID | None = None,
    changes: dict[str, Any] | None = None,
) -> AuditEvent:
    """Add an audit event to the current transaction.

    It commits (or rolls back) together with the change it describes.
    """
    meta = meta or RequestMeta()
    event = AuditEvent(
        actor_user_id=actor.id if actor else None,
        actor_label=actor.email if actor else (actor_label or SYSTEM_ACTOR),
        action=action,
        summary=summary,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        changes=changes,
        ip_address=meta.ip_address,
        user_agent=meta.user_agent,
        request_id=meta.request_id,
    )
    db.add(event)
    return event


def diff(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    """{"field": {"from": x, "to": y}} for fields that changed."""
    return {
        key: {"from": before.get(key), "to": value}
        for key, value in after.items()
        if before.get(key) != value
    }


@dataclass(frozen=True)
class AuditFilters:
    actor_user_id: uuid.UUID | None = None
    action: str | None = None
    entity_type: str | None = None
    entity_id: str | None = None
    occurred_from: datetime | None = None
    occurred_to: datetime | None = None


def query_events(filters: AuditFilters) -> Select[AuditEvent]:
    stmt = select(AuditEvent).order_by(AuditEvent.occurred_at.desc(), AuditEvent.id.desc())
    if filters.actor_user_id:
        stmt = stmt.where(AuditEvent.actor_user_id == filters.actor_user_id)
    if filters.action:
        # "auth." matches every auth event; "auth.login" only that action.
        if filters.action.endswith("."):
            stmt = stmt.where(AuditEvent.action.startswith(filters.action, autoescape=True))
        else:
            stmt = stmt.where(AuditEvent.action == filters.action)
    if filters.entity_type:
        stmt = stmt.where(AuditEvent.entity_type == filters.entity_type)
    if filters.entity_id:
        stmt = stmt.where(AuditEvent.entity_id == filters.entity_id)
    if filters.occurred_from:
        stmt = stmt.where(AuditEvent.occurred_at >= filters.occurred_from)
    if filters.occurred_to:
        stmt = stmt.where(AuditEvent.occurred_at < filters.occurred_to)
    return stmt
