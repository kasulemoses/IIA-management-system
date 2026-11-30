import uuid
from datetime import datetime

from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.modules.access.models import Role, RoleGrant
from app.modules.access.schemas import GrantOut, GrantStatus, RoleRef
from app.modules.identity.schemas import UserRef
from app.modules.identity.service import users_by_id


def grant_status(grant: RoleGrant, at: datetime) -> GrantStatus:
    if grant.revoked_at is not None:
        return GrantStatus.REVOKED
    if grant.valid_until is not None and grant.valid_until <= at:
        return GrantStatus.EXPIRED
    if grant.valid_from > at:
        return GrantStatus.SCHEDULED
    return GrantStatus.ACTIVE


def present_grants(db: Session, rows: list[tuple[RoleGrant, Role]]) -> list[GrantOut]:
    now = utcnow()
    ids = {g.granted_by_id for g, _ in rows if g.granted_by_id}
    ids |= {g.revoked_by_id for g, _ in rows if g.revoked_by_id}
    users = users_by_id(db, ids)

    def ref(user_id: uuid.UUID | None) -> UserRef | None:
        user = users.get(user_id) if user_id else None
        return UserRef.model_validate(user) if user else None

    return [
        GrantOut(
            id=g.id,
            role=RoleRef.model_validate(role),
            status=grant_status(g, now),
            valid_from=g.valid_from,
            valid_until=g.valid_until,
            reason=g.reason,
            granted_by=ref(g.granted_by_id),
            approval_request_id=g.approval_request_id,
            created_at=g.created_at,
            revoked_at=g.revoked_at,
            revoked_by=ref(g.revoked_by_id),
            revoke_reason=g.revoke_reason,
        )
        for g, role in rows
    ]
