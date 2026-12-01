"""Member portal logins: activation by the member or an invitation from staff.

A member's login is a `users` row (user_type=member) linked from `members.user_id`.
Its email always matches the member record's email.
"""

from datetime import timedelta
from enum import StrEnum

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.email import EmailSender
from app.core.errors import BusinessRuleError, ConflictError
from app.core.request_meta import RequestMeta
from app.modules.audit import service as audit
from app.modules.identity.models import TokenPurpose, User, UserType
from app.modules.identity.service import issue_token, revoke_user_sessions
from app.modules.membership.models import Lifecycle, Member
from app.modules.portal import emails


class PortalAccess(StrEnum):
    NONE = "none"  # no login yet
    INVITED = "invited"  # activation email sent, no password yet
    ACTIVE = "active"
    DISABLED = "disabled"


def access_state(user: User | None) -> PortalAccess:
    if user is None:
        return PortalAccess.NONE
    if not user.is_active:
        return PortalAccess.DISABLED
    return PortalAccess.ACTIVE if user.has_password else PortalAccess.INVITED


def login_for(db: Session, member: Member) -> User | None:
    return db.get(User, member.user_id) if member.user_id else None


def _ensure_login(db: Session, member: Member) -> User:
    user = login_for(db, member)
    if user is not None:
        return user
    if not member.email:
        raise BusinessRuleError("Add an email address to the member record first.")
    if db.scalar(select(User.id).where(User.email == member.email)):
        raise ConflictError(
            f"{member.email} is already used by a staff account. "
            "Use a different email for the member record."
        )
    user = User(email=member.email, full_name=member.full_name, user_type=UserType.MEMBER)
    db.add(user)
    db.flush()
    member.user_id = user.id
    return user


def invite(
    db: Session,
    member: Member,
    *,
    actor: User | None,
    settings: Settings,
    sender: EmailSender,
    meta: RequestMeta,
) -> User:
    """Create the login if needed and email an activation link."""
    if member.lifecycle == Lifecycle.DECEASED:
        raise BusinessRuleError("This member is recorded as deceased.")
    user = _ensure_login(db, member)
    if user.has_password:
        raise ConflictError("This member has already activated their portal account.")
    if not user.is_active:
        raise BusinessRuleError("Portal access is switched off for this member. Turn it on first.")
    token = issue_token(
        db,
        user=user,
        purpose=TokenPurpose.INVITE,
        ttl=timedelta(hours=settings.invite_token_hours),
        created_by=actor,
    )
    audit.record(
        db,
        action="portal.activation_sent",
        summary=f"Portal activation link sent to {member.full_name}",
        actor=actor,
        actor_label=None if actor else user.email,
        meta=meta,
        entity_type="member",
        entity_id=member.id,
    )
    sender.send(emails.activation(member, user.email, token, settings))
    return user


def request_activation(
    db: Session, *, email: str, settings: Settings, sender: EmailSender, meta: RequestMeta
) -> None:
    """Self-service. Looks the same to the caller whatever happens, so emails can't be probed."""
    member = db.scalar(select(Member).where(Member.email == email.strip()))
    if member is None or member.lifecycle == Lifecycle.DECEASED:
        return
    user = login_for(db, member)
    if user is not None and not user.is_active:
        return
    if user is not None and user.has_password:
        sender.send(emails.already_active(member, user.email, settings))
        return
    if user is None and db.scalar(select(User.id).where(User.email == member.email)):
        return  # the address belongs to a staff login
    invite(db, member, actor=None, settings=settings, sender=sender, meta=meta)


def set_access(
    db: Session, member: Member, *, enabled: bool, actor: User, meta: RequestMeta
) -> None:
    user = login_for(db, member)
    if user is None:
        raise BusinessRuleError("This member has no portal account yet.")
    if user.is_active == enabled:
        return
    user.is_active = enabled
    if not enabled:
        revoke_user_sessions(db, user.id)
    audit.record(
        db,
        action="portal.access_enabled" if enabled else "portal.access_disabled",
        summary=f"Portal access {'turned on' if enabled else 'switched off'} for "
        f"{member.full_name}",
        actor=actor,
        meta=meta,
        entity_type="member",
        entity_id=member.id,
    )
