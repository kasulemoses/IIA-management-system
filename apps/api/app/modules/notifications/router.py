"""/portal/notifications: the member's bell."""

from typing import Annotated

from fastapi import APIRouter, Query

from app.modules.identity.deps import DbSession
from app.modules.notifications import service
from app.modules.notifications.schemas import (
    MarkReadIn,
    MarkReadOut,
    NotificationOut,
    NotificationsOut,
)
from app.modules.portal import service as portal
from app.modules.portal.router import Me

router = APIRouter(prefix="/portal/notifications", tags=["portal"])


@router.get("", response_model=NotificationsOut)
def my_notifications(
    me: Me, db: DbSession, limit: Annotated[int, Query(ge=1, le=service.LIST_LIMIT)] = 20
) -> NotificationsOut:
    return NotificationsOut(
        unread=service.unread_count(db, me.member.id),
        unread_notices=portal.unread_count(
            db, me.member, good_standing=portal.standing(db, me.member).good_standing
        ),
        items=[NotificationOut.model_validate(n) for n in service.latest(db, me.member.id, limit)],
    )


@router.post("/read", response_model=MarkReadOut)
def mark_read(body: MarkReadIn, me: Me, db: DbSession) -> MarkReadOut:
    marked = service.mark_read(db, me.member.id, body.ids)
    return MarkReadOut(marked=marked, unread=service.unread_count(db, me.member.id))
