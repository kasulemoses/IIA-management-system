"""Staff account administration."""

import uuid
from dataclasses import dataclass, field
from datetime import timedelta

from sqlalchemy import Select, or_, select
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.config import Settings
from app.core.email import EmailSender
from app.core.errors import BusinessRuleError, ConflictError, NotFoundError, PermissionDeniedError
from app.core.permissions import Permission, SystemRole
from app.core.request_meta import RequestMeta
from app.modules.access import service as access
from app.modules.access.models import Role, RoleGrant
from app.modules.audit import service as audit
from app.modules.identity import emails
from app.modules.identity import service as identity
from app.modules.identity.models import TokenPurpose, User, UserType
from app.modules.identity.principal import Principal


def query_staff(*, q: str | None, is_active: bool | None) -> Select[User]:
    stmt = select(User).where(User.user_type == UserType.STAFF).order_by(User.full_name)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(User.full_name.ilike(like), User.email.ilike(like)))
    if is_active is not None:
        stmt = stmt.where(User.is_active.is_(is_active))
    return stmt


def get_staff(db: Session, user_id: uuid.UUID) -> User:
    user = db.get(User, user_id)
    if user is None or not user.is_staff:
        raise NotFoundError("Staff member not found.")
    return user


def current_roles_for(db: Session, user_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[Role]]:
    result: dict[uuid.UUID, list[Role]] = {uid: [] for uid in user_ids}
    if not user_ids:
        return result
    rows = db.execute(
        select(RoleGrant.user_id, Role)
        .join(Role, Role.id == RoleGrant.role_id)
        .where(RoleGrant.user_id.in_(user_ids), access.grant_is_current(utcnow()))
        .order_by(Role.name)
    )
    for user_id, role in rows:
        if role not in result[user_id]:
            result[user_id].append(role)
    return result


@dataclass
class InviteResult:
    user: User
    outcomes: list[access.GrantOutcome] = field(default_factory=list)


def invite(
    db: Session,
    *,
    actor: Principal,
    email: str,
    full_name: str,
    role_keys: list[str],
    settings: Settings,
    sender: EmailSender,
    meta: RequestMeta,
) -> InviteResult:
    if role_keys and not actor.has(Permission.ACCESS_GRANTS_MANAGE):
        raise PermissionDeniedError("You can invite staff but not give them roles.")
    if db.scalar(select(User.id).where(User.email == email)) is not None:
        raise ConflictError("An account with this email already exists.")

    user = User(email=email, full_name=full_name.strip(), user_type=UserType.STAFF)
    db.add(user)
    db.flush()
    audit.record(
        db,
        action="staff.invited",
        summary=f"Invited {user.full_name} ({user.email}) as staff",
        actor=actor.user,
        meta=meta,
        entity_type="user",
        entity_id=user.id,
    )
    result = InviteResult(user=user)
    for key in dict.fromkeys(role_keys):  # de-duplicate, keep order
        result.outcomes.append(
            access.request_grant(
                db,
                actor=actor,
                request=access.GrantRequest(user_id=user.id, role_key=key),
                meta=meta,
            )
        )
    raw = identity.issue_token(
        db,
        user=user,
        purpose=TokenPurpose.INVITE,
        ttl=timedelta(hours=settings.invite_token_hours),
        created_by=actor.user,
    )
    sender.send(emails.staff_invitation(user, raw, settings, invited_by=actor.user.full_name))
    return result


def resend_invitation(
    db: Session,
    *,
    actor: Principal,
    user_id: uuid.UUID,
    settings: Settings,
    sender: EmailSender,
    meta: RequestMeta,
) -> None:
    user = get_staff(db, user_id)
    if user.has_password:
        raise BusinessRuleError("This person has already accepted their invitation.")
    if not user.is_active:
        raise BusinessRuleError("This staff account is deactivated.")
    raw = identity.issue_token(
        db,
        user=user,
        purpose=TokenPurpose.INVITE,
        ttl=timedelta(hours=settings.invite_token_hours),
        created_by=actor.user,
    )
    audit.record(
        db,
        action="staff.invitation_resent",
        summary=f"Resent invitation to {user.full_name}",
        actor=actor.user,
        meta=meta,
        entity_type="user",
        entity_id=user.id,
    )
    sender.send(emails.staff_invitation(user, raw, settings, invited_by=actor.user.full_name))


def update(
    db: Session,
    *,
    actor: Principal,
    user_id: uuid.UUID,
    full_name: str | None,
    is_active: bool | None,
    meta: RequestMeta,
) -> User:
    user = get_staff(db, user_id)
    before = {"full_name": user.full_name, "is_active": user.is_active}

    if full_name is not None:
        user.full_name = full_name.strip()
    if is_active is not None and is_active != user.is_active:
        if user.id == actor.user.id:
            raise PermissionDeniedError("You cannot deactivate your own account.")
        if (
            not is_active
            and access.count_permanent_admins(db, utcnow(), excluding_user=user.id) == 0
            and SystemRole.SYSTEM_ADMIN in {r.key for r in access.current_roles(db, user.id)}
        ):
            raise BusinessRuleError("At least one permanent system administrator must remain.")
        user.is_active = is_active
        if not is_active:
            identity.revoke_user_sessions(db, user.id)

    changes = audit.diff(before, {"full_name": user.full_name, "is_active": user.is_active})
    if changes:
        action = "staff.updated"
        if "is_active" in changes:
            action = "staff.activated" if user.is_active else "staff.deactivated"
        audit.record(
            db,
            action=action,
            summary=f"Updated staff account {user.full_name}",
            actor=actor.user,
            meta=meta,
            entity_type="user",
            entity_id=user.id,
            changes=changes,
        )
    return user


def revoke_sessions(
    db: Session, *, actor: Principal, user_id: uuid.UUID, meta: RequestMeta
) -> None:
    user = get_staff(db, user_id)
    identity.revoke_user_sessions(db, user.id)
    audit.record(
        db,
        action="staff.sessions_revoked",
        summary=f"Signed {user.full_name} out of all devices",
        actor=actor.user,
        meta=meta,
        entity_type="user",
        entity_id=user.id,
    )


def unlock_and_send_reset(
    db: Session,
    *,
    actor: Principal,
    user_id: uuid.UUID,
    settings: Settings,
    sender: EmailSender,
    meta: RequestMeta,
) -> None:
    """Lift a sign-in lockout and email the person a password reset link.

    The link goes only to their own email address: the administrator never
    sees it, so this can't be used to take over someone's account.
    """
    user = get_staff(db, user_id)
    if not user.is_active:
        raise BusinessRuleError("This staff account is deactivated. Reactivate it first.")
    if not user.has_password:
        raise BusinessRuleError(
            "This person hasn't set a password yet. Resend their invitation instead."
        )
    was_locked = user.locked_until is not None and user.locked_until > utcnow()
    user.failed_login_count = 0
    user.locked_until = None
    raw = identity.issue_token(
        db,
        user=user,
        purpose=TokenPurpose.PASSWORD_RESET,
        ttl=timedelta(minutes=settings.password_reset_token_minutes),
        created_by=actor.user,
    )
    audit.record(
        db,
        action="staff.password_reset_sent",
        summary=(
            f"{'Unlocked sign-in for' if was_locked else 'Sent a password reset link to'} "
            f"{user.full_name}{' and sent a password reset link' if was_locked else ''}"
        ),
        actor=actor.user,
        meta=meta,
        entity_type="user",
        entity_id=user.id,
    )
    sender.send(emails.password_reset(user, raw, settings))


def reset_mfa(db: Session, *, actor: Principal, user_id: uuid.UUID, meta: RequestMeta) -> None:
    user = get_staff(db, user_id)
    if user.id == actor.user.id:
        raise PermissionDeniedError(
            "Ask another administrator to reset your two-step verification."
        )
    identity.reset_mfa(db, user=user, actor=actor.user, meta=meta)
