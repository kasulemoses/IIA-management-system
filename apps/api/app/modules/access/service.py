"""Roles, role grants (including time-limited delegations) and effective permissions."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import ColumnElement, and_, func, or_, select
from sqlalchemy.orm import Session

from app.core.clock import format_local, utcnow
from app.core.errors import BusinessRuleError, ConflictError, NotFoundError, PermissionDeniedError
from app.core.permissions import SYSTEM_ROLE_PERMISSIONS, Permission, SystemRole
from app.core.request_meta import RequestMeta
from app.modules.access.models import Role, RoleGrant
from app.modules.approvals import service as approvals
from app.modules.approvals.models import ApprovalRequest
from app.modules.audit import service as audit
from app.modules.identity.models import User, UserType
from app.modules.identity.principal import Principal

GRANT_ROLE_ACTION = "access.grant_role"


# --- Roles -------------------------------------------------------------------


def role_permissions(role: Role) -> frozenset[str]:
    if role.is_system:
        try:
            return SYSTEM_ROLE_PERMISSIONS[SystemRole(role.key)]
        except ValueError:  # system role no longer defined in code
            return frozenset()
    return frozenset(role.permissions)


def list_roles(db: Session) -> list[Role]:
    return list(db.scalars(select(Role).order_by(Role.is_system.desc(), Role.name)))


def get_role_by_key(db: Session, key: str) -> Role:
    role = db.scalar(select(Role).where(Role.key == key))
    if role is None:
        raise NotFoundError(f"Role {key!r} not found.")
    return role


# --- Grants ------------------------------------------------------------------


def grant_is_current(at: datetime) -> ColumnElement[bool]:
    """SQL condition: grant is in force at time `at`."""
    return and_(
        RoleGrant.revoked_at.is_(None),
        RoleGrant.valid_from <= at,
        or_(RoleGrant.valid_until.is_(None), RoleGrant.valid_until > at),
    )


def grant_not_finished(at: datetime) -> ColumnElement[bool]:
    """SQL condition: grant is current or scheduled to start later."""
    return and_(
        RoleGrant.revoked_at.is_(None),
        or_(RoleGrant.valid_until.is_(None), RoleGrant.valid_until > at),
    )


def effective_permissions(
    db: Session, user_id: uuid.UUID, at: datetime | None = None
) -> frozenset[str]:
    at = at or utcnow()
    roles = db.scalars(
        select(Role)
        .join(RoleGrant, RoleGrant.role_id == Role.id)
        .where(RoleGrant.user_id == user_id, grant_is_current(at))
    )
    permissions: set[str] = set()
    for role in roles:
        permissions |= role_permissions(role)
    return frozenset(permissions)


def current_roles(db: Session, user_id: uuid.UUID, at: datetime | None = None) -> list[Role]:
    at = at or utcnow()
    return list(
        db.scalars(
            select(Role)
            .join(RoleGrant, RoleGrant.role_id == Role.id)
            .where(RoleGrant.user_id == user_id, grant_is_current(at))
            .distinct()
            .order_by(Role.name)
        )
    )


def list_grants(db: Session, user_id: uuid.UUID) -> list[tuple[RoleGrant, Role]]:
    rows = db.execute(
        select(RoleGrant, Role)
        .join(Role, Role.id == RoleGrant.role_id)
        .where(RoleGrant.user_id == user_id)
        .order_by(RoleGrant.created_at.desc())
    )
    return [(grant, role) for grant, role in rows]


@dataclass(frozen=True)
class GrantRequest:
    user_id: uuid.UUID
    role_key: str
    valid_from: datetime | None = None
    valid_until: datetime | None = None
    reason: str | None = None


@dataclass(frozen=True)
class GrantOutcome:
    """Either the grant was made, or it is waiting for approval."""

    grant: RoleGrant | None = None
    approval: ApprovalRequest | None = None


def _validate_grant(
    db: Session, *, user: User, role: Role, valid_from: datetime, valid_until: datetime | None
) -> None:
    if not user.is_staff:
        raise BusinessRuleError("Roles can only be given to staff accounts.")
    if not user.is_active:
        raise BusinessRuleError("This staff account is deactivated.")
    now = utcnow()
    if valid_until is not None:
        if valid_until <= now:
            raise BusinessRuleError("The end date must be in the future.")
        if valid_until <= valid_from:
            raise BusinessRuleError("The end date must be after the start date.")
    overlapping = db.scalar(
        select(RoleGrant.id).where(
            RoleGrant.user_id == user.id,
            RoleGrant.role_id == role.id,
            grant_not_finished(now),
            or_(RoleGrant.valid_until.is_(None), RoleGrant.valid_until > valid_from),
            *([RoleGrant.valid_from < valid_until] if valid_until is not None else []),
        )
    )
    if overlapping is not None:
        raise ConflictError(f"{user.full_name} already has the {role.name} role for this period.")


def _describe_period(valid_from: datetime, valid_until: datetime | None) -> str:
    if valid_until is None:
        return ""
    return f" until {format_local(valid_until)}"


def _create_grant(
    db: Session,
    *,
    user: User,
    role: Role,
    valid_from: datetime,
    valid_until: datetime | None,
    reason: str | None,
    granted_by: User,
    meta: RequestMeta,
    approval_request_id: uuid.UUID | None = None,
) -> RoleGrant:
    grant = RoleGrant(
        user_id=user.id,
        role_id=role.id,
        valid_from=valid_from,
        valid_until=valid_until,
        reason=reason,
        granted_by_id=granted_by.id,
        approval_request_id=approval_request_id,
    )
    db.add(grant)
    db.flush()
    kind = "Delegated" if valid_until else "Granted"
    audit.record(
        db,
        action="access.role_granted",
        summary=(
            f"{kind} {role.name} to {user.full_name}{_describe_period(valid_from, valid_until)}"
        ),
        actor=granted_by,
        meta=meta,
        entity_type="user",
        entity_id=user.id,
        changes={
            "role": role.key,
            "valid_from": valid_from.isoformat(),
            "valid_until": valid_until.isoformat() if valid_until else None,
            "reason": reason,
            "approval_request_id": str(approval_request_id) if approval_request_id else None,
        },
    )
    return grant


def request_grant(
    db: Session, *, actor: Principal, request: GrantRequest, meta: RequestMeta
) -> GrantOutcome:
    """Grant a role, or open an approval request if the role needs one."""
    user = db.get(User, request.user_id)
    if user is None:
        raise NotFoundError("Staff member not found.")
    if user.id == actor.user.id:
        raise PermissionDeniedError("You cannot change your own roles.")
    role = get_role_by_key(db, request.role_key)
    valid_from = request.valid_from or utcnow()
    _validate_grant(
        db, user=user, role=role, valid_from=valid_from, valid_until=request.valid_until
    )

    if not role.requires_approval:
        grant = _create_grant(
            db,
            user=user,
            role=role,
            valid_from=valid_from,
            valid_until=request.valid_until,
            reason=request.reason,
            granted_by=actor.user,
            meta=meta,
        )
        return GrantOutcome(grant=grant)

    if approvals.find_pending(
        db,
        action=GRANT_ROLE_ACTION,
        target_user_id=user.id,
        payload_key="role_key",
        payload_value=role.key,
    ):
        raise ConflictError(f"A request to give {user.full_name} the {role.name} role is pending.")

    payload: dict[str, Any] = {
        "user_id": str(user.id),
        "role_key": role.key,
        "valid_from": request.valid_from.isoformat() if request.valid_from else None,
        "valid_until": request.valid_until.isoformat() if request.valid_until else None,
        "reason": request.reason,
    }
    kind = "Delegate" if request.valid_until else "Grant"
    approval = approvals.create_request(
        db,
        action=GRANT_ROLE_ACTION,
        summary=(
            f"{kind} {role.name} to {user.full_name}"
            f"{_describe_period(valid_from, request.valid_until)}"
        ),
        payload=payload,
        requested_by=actor.user,
        meta=meta,
        entity_type="user",
        entity_id=str(user.id),
        target_user_id=user.id,
        note=request.reason,
    )
    return GrantOutcome(approval=approval)


def _execute_grant_approval(
    db: Session, request: ApprovalRequest, decider: Principal, meta: RequestMeta
) -> dict[str, Any]:
    payload = request.payload
    user = db.get(User, uuid.UUID(payload["user_id"]))
    if user is None:
        raise NotFoundError("Staff member no longer exists.")
    role = get_role_by_key(db, payload["role_key"])
    valid_from_raw = payload.get("valid_from")
    valid_until_raw = payload.get("valid_until")
    # A grant requested without a start date starts when it is approved.
    valid_from = datetime.fromisoformat(valid_from_raw) if valid_from_raw else utcnow()
    valid_until = datetime.fromisoformat(valid_until_raw) if valid_until_raw else None
    _validate_grant(db, user=user, role=role, valid_from=valid_from, valid_until=valid_until)

    requester = db.get(User, request.requested_by_id)
    assert requester is not None  # noqa: S101 - FK guarantees it
    grant = _create_grant(
        db,
        user=user,
        role=role,
        valid_from=valid_from,
        valid_until=valid_until,
        reason=payload.get("reason"),
        granted_by=requester,
        meta=meta,
        approval_request_id=request.id,
    )
    return {"grant_id": str(grant.id)}


approvals.register_handler(GRANT_ROLE_ACTION, _execute_grant_approval)


def count_permanent_admins(
    db: Session,
    at: datetime,
    *,
    excluding: uuid.UUID | None = None,
    excluding_user: uuid.UUID | None = None,
) -> int:
    """Active users holding a permanent (non-delegated) system admin grant."""
    conditions = []
    if excluding is not None:
        conditions.append(RoleGrant.id != excluding)
    if excluding_user is not None:
        conditions.append(RoleGrant.user_id != excluding_user)
    return (
        db.scalar(
            select(func.count(func.distinct(RoleGrant.user_id)))
            .join(Role, Role.id == RoleGrant.role_id)
            .join(User, User.id == RoleGrant.user_id)
            .where(
                Role.key == SystemRole.SYSTEM_ADMIN,
                User.is_active.is_(True),
                grant_is_current(at),
                RoleGrant.valid_until.is_(None),
                *conditions,
            )
        )
        or 0
    )


def revoke_grant(
    db: Session, *, actor: Principal, grant_id: uuid.UUID, reason: str | None, meta: RequestMeta
) -> RoleGrant:
    row = db.execute(
        select(RoleGrant, Role)
        .join(Role, Role.id == RoleGrant.role_id)
        .where(RoleGrant.id == grant_id)
        .with_for_update(of=RoleGrant)
    ).first()
    if row is None:
        raise NotFoundError("Role grant not found.")
    grant, role = row
    if grant.revoked_at is not None:
        raise ConflictError("This role has already been removed.")
    if grant.user_id == actor.user.id:
        raise PermissionDeniedError("You cannot change your own roles.")
    now = utcnow()
    if (
        role.key == SystemRole.SYSTEM_ADMIN
        and grant.valid_until is None
        and count_permanent_admins(db, now, excluding=grant.id) == 0
    ):
        raise BusinessRuleError("At least one permanent system administrator must remain.")

    grant.revoked_at = now
    grant.revoked_by_id = actor.user.id
    grant.revoke_reason = reason
    user = db.get(User, grant.user_id)
    audit.record(
        db,
        action="access.role_revoked",
        summary=f"Removed {role.name} from {user.full_name if user else grant.user_id}",
        actor=actor.user,
        meta=meta,
        entity_type="user",
        entity_id=grant.user_id,
        changes={"role": role.key, "grant_id": str(grant.id), "reason": reason},
    )
    return grant


def bootstrap_grant(db: Session, *, user: User, role_key: SystemRole) -> RoleGrant:
    """Used only by the CLI to create the first administrator (no approver exists yet)."""
    role = get_role_by_key(db, role_key)
    grant = RoleGrant(
        user_id=user.id, role_id=role.id, valid_from=utcnow(), reason="Initial setup (CLI)"
    )
    db.add(grant)
    db.flush()
    audit.record(
        db,
        action="access.role_granted",
        summary=f"Granted {role.name} to {user.full_name} during initial setup",
        actor_label="system:cli",
        entity_type="user",
        entity_id=user.id,
        changes={"role": role.key},
    )
    return grant


def approvers(db: Session, at: datetime | None = None) -> list[User]:
    """Active staff who have set a password and can currently decide approval requests.

    Maker-checker needs at least two of them: nobody may approve their own request.
    """
    at = at or utcnow()
    holders = db.scalars(
        select(User)
        .join(RoleGrant, RoleGrant.user_id == User.id)
        .where(
            User.user_type == UserType.STAFF,
            User.is_active.is_(True),
            User.password_hash.is_not(None),
            grant_is_current(at),
        )
        .distinct()
        .order_by(User.full_name)
    )
    return [
        u for u in holders if Permission.APPROVALS_DECIDE in effective_permissions(db, u.id, at)
    ]
