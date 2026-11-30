"""/audit-events: activity log viewer."""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.pagination import Page, PageParams, get_page_params, paginate
from app.core.permissions import Permission
from app.modules.audit.schemas import AuditEventOut
from app.modules.audit.service import AuditFilters, query_events
from app.modules.identity.deps import DbSession, require
from app.modules.identity.principal import Principal

router = APIRouter(prefix="/audit-events", tags=["audit"])


@router.get("", response_model=Page[AuditEventOut])
def list_events(
    db: DbSession,
    _: Annotated[Principal, Depends(require(Permission.AUDIT_READ))],
    params: Annotated[PageParams, Depends(get_page_params)],
    actor_user_id: uuid.UUID | None = None,
    action: str | None = None,
    entity_type: str | None = None,
    entity_id: str | None = None,
    occurred_from: datetime | None = None,
    occurred_to: datetime | None = None,
) -> Page[AuditEventOut]:
    filters = AuditFilters(
        actor_user_id=actor_user_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        occurred_from=occurred_from,
        occurred_to=occurred_to,
    )
    rows, total = paginate(db, query_events(filters), params)
    return Page(
        items=[AuditEventOut.model_validate(r) for r in rows],
        total=total,
        page=params.page,
        page_size=params.page_size,
    )
