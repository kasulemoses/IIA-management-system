"""Authentication: login, sessions, MFA, invitations and password resets."""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.config import Settings
from app.core.email import EmailSender
from app.core.errors import AppError, AuthenticationError, BusinessRuleError
from app.core.request_meta import RequestMeta
from app.core.security import (
    SecretBox,
    generate_recovery_codes,
    generate_token,
    hash_password,
    hash_token,
    new_totp_secret,
    normalize_recovery_code,
    password_needs_rehash,
    password_problems,
    totp_provisioning_uri,
    totp_qr_svg_data_uri,
    verify_password,
    verify_totp,
)
from app.modules.audit import service as audit
from app.modules.identity import emails
from app.modules.identity.models import ActionToken, TokenPurpose, User, UserSession

INVALID_CREDENTIALS = "Incorrect email or password."
LAST_SEEN_RESOLUTION = timedelta(minutes=1)


class WeakPasswordError(AppError):
    status_code = 422
    code = "weak_password"


class InvalidTokenError(AppError):
    status_code = 400
    code = "invalid_token"


class SessionState(StrEnum):
    ACTIVE = "active"
    MFA_REQUIRED = "mfa_required"  # password OK, waiting for the 6-digit code
    MFA_SETUP_REQUIRED = "mfa_setup_required"  # staff must enrol before doing anything


@dataclass(frozen=True)
class AuthContext:
    user: User
    session: UserSession
    state: SessionState


def check_password_strength(settings: Settings, password: str, *, email: str) -> None:
    problems = password_problems(password, min_length=settings.password_min_length, email=email)
    if problems:
        raise WeakPasswordError("Choose a stronger password.", details={"problems": problems})


# --- Sessions ----------------------------------------------------------------


def session_state(user: User, session: UserSession, settings: Settings) -> SessionState:
    if user.mfa_enabled and session.mfa_verified_at is None:
        return SessionState.MFA_REQUIRED
    if user.is_staff and settings.require_staff_mfa and not user.mfa_enabled:
        return SessionState.MFA_SETUP_REQUIRED
    return SessionState.ACTIVE


def create_session(
    db: Session, *, user: User, settings: Settings, meta: RequestMeta
) -> tuple[str, UserSession]:
    now = utcnow()
    raw = generate_token()
    session = UserSession(
        user_id=user.id,
        token_hash=hash_token(raw),
        expires_at=now + timedelta(hours=settings.session_absolute_hours),
        last_seen_at=now,
        ip_address=meta.ip_address,
        user_agent=meta.user_agent,
    )
    db.add(session)
    db.flush()
    return raw, session


def load_session(db: Session, raw_token: str, settings: Settings) -> AuthContext | None:
    now = utcnow()
    session = db.scalar(select(UserSession).where(UserSession.token_hash == hash_token(raw_token)))
    if session is None or session.revoked_at is not None or session.expires_at <= now:
        return None
    if session.last_seen_at + timedelta(minutes=settings.session_idle_minutes) <= now:
        session.revoked_at = now
        return None
    user = db.get(User, session.user_id)
    if user is None or not user.is_active:
        return None
    if now - session.last_seen_at >= LAST_SEEN_RESOLUTION:
        session.last_seen_at = now
    return AuthContext(user=user, session=session, state=session_state(user, session, settings))


def revoke_session(session: UserSession) -> None:
    if session.revoked_at is None:
        session.revoked_at = utcnow()


def revoke_user_sessions(
    db: Session, user_id: uuid.UUID, *, except_session_id: uuid.UUID | None = None
) -> None:
    stmt = (
        update(UserSession)
        .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )
    if except_session_id is not None:
        stmt = stmt.where(UserSession.id != except_session_id)
    db.execute(stmt)


def list_active_sessions(db: Session, user_id: uuid.UUID) -> list[UserSession]:
    now = utcnow()
    return list(
        db.scalars(
            select(UserSession)
            .where(
                UserSession.user_id == user_id,
                UserSession.revoked_at.is_(None),
                UserSession.expires_at > now,
            )
            .order_by(UserSession.last_seen_at.desc())
        )
    )


# --- Login -------------------------------------------------------------------


def _register_failure(db: Session, user: User, settings: Settings, now: datetime) -> None:
    user.failed_login_count += 1
    if user.failed_login_count >= settings.login_max_failures:
        user.locked_until = now + timedelta(minutes=settings.login_lockout_minutes)
        user.failed_login_count = 0


def login(
    db: Session, *, email: str, password: str, settings: Settings, meta: RequestMeta
) -> tuple[str, AuthContext]:
    now = utcnow()
    user = db.scalar(select(User).where(User.email == email.strip()))

    if user is not None and user.locked_until is not None and user.locked_until > now:
        audit.record(
            db,
            action="auth.login_blocked",
            summary=f"Login blocked for locked account {user.email}",
            actor=user,
            meta=meta,
            entity_type="user",
            entity_id=user.id,
        )
        db.commit()
        raise AuthenticationError(
            "Too many failed attempts. Try again later or reset your password."
        )

    valid = verify_password(user.password_hash if user else None, password)
    if user is None or not valid or not user.is_active:
        if user is not None and user.is_active:
            _register_failure(db, user, settings, now)
        audit.record(
            db,
            action="auth.login_failed",
            summary=f"Failed login for {email.strip()[:254]}",
            actor=user,
            actor_label=email.strip()[:254],
            meta=meta,
            entity_type="user" if user else None,
            entity_id=user.id if user else None,
        )
        db.commit()  # keep the failure count even though we raise
        raise AuthenticationError(INVALID_CREDENTIALS)

    assert user.password_hash is not None  # noqa: S101 - verified above
    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    user.failed_login_count = 0
    user.locked_until = None
    user.last_login_at = now
    raw, session = create_session(db, user=user, settings=settings, meta=meta)
    audit.record(
        db,
        action="auth.login",
        summary=f"{user.full_name} signed in",
        actor=user,
        meta=meta,
        entity_type="user",
        entity_id=user.id,
    )
    return raw, AuthContext(
        user=user, session=session, state=session_state(user, session, settings)
    )


def logout(db: Session, ctx: AuthContext, meta: RequestMeta) -> None:
    revoke_session(ctx.session)
    audit.record(
        db,
        action="auth.logout",
        summary=f"{ctx.user.full_name} signed out",
        actor=ctx.user,
        meta=meta,
        entity_type="user",
        entity_id=ctx.user.id,
    )


# --- MFA ---------------------------------------------------------------------


@dataclass(frozen=True)
class MfaSetup:
    secret: str
    otpauth_uri: str
    qr_svg_data_uri: str


def start_mfa_setup(db: Session, ctx: AuthContext, settings: Settings) -> MfaSetup:
    if ctx.user.mfa_enabled:
        raise BusinessRuleError("Two-step verification is already turned on.")
    box = SecretBox(settings.secret_key.get_secret_value())
    secret = new_totp_secret()
    ctx.user.mfa_pending_secret_encrypted = box.encrypt(secret)
    uri = totp_provisioning_uri(secret, account=ctx.user.email, issuer=settings.mfa_issuer)
    return MfaSetup(secret=secret, otpauth_uri=uri, qr_svg_data_uri=totp_qr_svg_data_uri(uri))


def enable_mfa(
    db: Session, ctx: AuthContext, *, code: str, settings: Settings, meta: RequestMeta
) -> list[str]:
    """Confirm the authenticator app works; returns one-time recovery codes."""
    user = ctx.user
    if user.mfa_enabled:
        raise BusinessRuleError("Two-step verification is already turned on.")
    if not user.mfa_pending_secret_encrypted:
        raise BusinessRuleError("Start two-step verification setup first.")
    box = SecretBox(settings.secret_key.get_secret_value())
    secret = box.decrypt(user.mfa_pending_secret_encrypted)
    now = utcnow()
    step = verify_totp(secret, code, at=now, last_used_step=None)
    if step is None:
        raise BusinessRuleError("That code is not correct. Check your authenticator app's time.")

    codes = generate_recovery_codes()
    user.mfa_secret_encrypted = user.mfa_pending_secret_encrypted
    user.mfa_pending_secret_encrypted = None
    user.mfa_enabled = True
    user.mfa_last_used_step = step
    user.mfa_recovery_code_hashes = [hash_token(c) for c in codes]
    ctx.session.mfa_verified_at = now
    revoke_user_sessions(db, user.id, except_session_id=ctx.session.id)
    audit.record(
        db,
        action="auth.mfa_enabled",
        summary=f"{user.full_name} turned on two-step verification",
        actor=user,
        meta=meta,
        entity_type="user",
        entity_id=user.id,
    )
    return codes


def verify_mfa(
    db: Session, ctx: AuthContext, *, code: str, settings: Settings, meta: RequestMeta
) -> AuthContext:
    """Complete login with an authenticator code or a recovery code."""
    user = ctx.user
    if ctx.state != SessionState.MFA_REQUIRED or not user.mfa_secret_encrypted:
        raise BusinessRuleError("Two-step verification is not pending for this session.")
    now = utcnow()
    method: str | None = None

    box = SecretBox(settings.secret_key.get_secret_value())
    step = verify_totp(
        box.decrypt(user.mfa_secret_encrypted), code, at=now, last_used_step=user.mfa_last_used_step
    )
    if step is not None:
        user.mfa_last_used_step = step
        method = "authenticator"
    else:
        digest = hash_token(normalize_recovery_code(code))
        if digest in user.mfa_recovery_code_hashes:
            user.mfa_recovery_code_hashes = [
                h for h in user.mfa_recovery_code_hashes if h != digest
            ]
            method = "recovery_code"

    if method is None:
        _register_failure(db, user, settings, now)
        if user.locked_until is not None and user.locked_until > now:
            revoke_session(ctx.session)
        audit.record(
            db,
            action="auth.mfa_failed",
            summary=f"Wrong verification code for {user.email}",
            actor=user,
            meta=meta,
            entity_type="user",
            entity_id=user.id,
        )
        db.commit()
        raise AuthenticationError("That code is not correct.")

    user.failed_login_count = 0
    ctx.session.mfa_verified_at = now
    audit.record(
        db,
        action="auth.mfa_verified",
        summary=f"{user.full_name} completed two-step verification",
        actor=user,
        meta=meta,
        entity_type="user",
        entity_id=user.id,
        changes={
            "method": method,
            "recovery_codes_left": len(user.mfa_recovery_code_hashes),
        },
    )
    return AuthContext(
        user=user, session=ctx.session, state=session_state(user, ctx.session, settings)
    )


def reset_mfa(db: Session, *, user: User, actor: User, meta: RequestMeta) -> None:
    """Admin action for a staff member who lost their phone."""
    user.mfa_enabled = False
    user.mfa_secret_encrypted = None
    user.mfa_pending_secret_encrypted = None
    user.mfa_last_used_step = None
    user.mfa_recovery_code_hashes = []
    revoke_user_sessions(db, user.id)
    audit.record(
        db,
        action="auth.mfa_reset",
        summary=f"Two-step verification reset for {user.full_name}",
        actor=actor,
        meta=meta,
        entity_type="user",
        entity_id=user.id,
    )


# --- Passwords & tokens ------------------------------------------------------


def issue_token(
    db: Session,
    *,
    user: User,
    purpose: TokenPurpose,
    ttl: timedelta,
    created_by: User | None = None,
) -> str:
    # Only the newest token of each kind works.
    db.execute(
        update(ActionToken)
        .where(
            ActionToken.user_id == user.id,
            ActionToken.purpose == purpose,
            ActionToken.used_at.is_(None),
        )
        .values(used_at=utcnow())
    )
    raw = generate_token()
    db.add(
        ActionToken(
            user_id=user.id,
            purpose=purpose,
            token_hash=hash_token(raw),
            expires_at=utcnow() + ttl,
            created_by_id=created_by.id if created_by else None,
        )
    )
    db.flush()
    return raw


def _consume_token(db: Session, raw: str, purpose: TokenPurpose) -> tuple[ActionToken, User]:
    token = db.scalar(
        select(ActionToken)
        .where(ActionToken.token_hash == hash_token(raw), ActionToken.purpose == purpose)
        .with_for_update()
    )
    now = utcnow()
    if token is None or token.used_at is not None or token.expires_at <= now:
        raise InvalidTokenError("This link is invalid or has expired. Please request a new one.")
    user = db.get(User, token.user_id)
    if user is None or not user.is_active:
        raise InvalidTokenError("This link is invalid or has expired. Please request a new one.")
    token.used_at = now
    return token, user


def _set_password(user: User, password: str) -> None:
    user.password_hash = hash_password(password)
    user.password_changed_at = utcnow()
    user.failed_login_count = 0
    user.locked_until = None


def change_password(
    db: Session,
    ctx: AuthContext,
    *,
    current_password: str,
    new_password: str,
    settings: Settings,
    meta: RequestMeta,
) -> None:
    if not verify_password(ctx.user.password_hash, current_password):
        raise BusinessRuleError("Your current password is not correct.")
    check_password_strength(settings, new_password, email=ctx.user.email)
    _set_password(ctx.user, new_password)
    revoke_user_sessions(db, ctx.user.id, except_session_id=ctx.session.id)
    audit.record(
        db,
        action="auth.password_changed",
        summary=f"{ctx.user.full_name} changed their password",
        actor=ctx.user,
        meta=meta,
        entity_type="user",
        entity_id=ctx.user.id,
    )


def request_password_reset(
    db: Session, *, email: str, settings: Settings, sender: EmailSender, meta: RequestMeta
) -> None:
    """Always succeeds from the caller's view, so emails can't be enumerated."""
    user = db.scalar(select(User).where(User.email == email.strip()))
    if user is None or not user.is_active or user.password_hash is None:
        return
    raw = issue_token(
        db,
        user=user,
        purpose=TokenPurpose.PASSWORD_RESET,
        ttl=timedelta(minutes=settings.password_reset_token_minutes),
    )
    audit.record(
        db,
        action="auth.password_reset_requested",
        summary=f"Password reset requested for {user.email}",
        actor=user,
        meta=meta,
        entity_type="user",
        entity_id=user.id,
    )
    sender.send(emails.password_reset(user, raw, settings))


def reset_password(
    db: Session, *, token: str, new_password: str, settings: Settings, meta: RequestMeta
) -> User:
    _, user = _consume_token(db, token, TokenPurpose.PASSWORD_RESET)
    check_password_strength(settings, new_password, email=user.email)
    _set_password(user, new_password)
    revoke_user_sessions(db, user.id)
    audit.record(
        db,
        action="auth.password_reset",
        summary=f"{user.full_name} reset their password",
        actor=user,
        meta=meta,
        entity_type="user",
        entity_id=user.id,
    )
    return user


def accept_invitation(
    db: Session, *, token: str, password: str, settings: Settings, meta: RequestMeta
) -> User:
    _, user = _consume_token(db, token, TokenPurpose.INVITE)
    check_password_strength(settings, password, email=user.email)
    _set_password(user, password)
    audit.record(
        db,
        action="auth.invitation_accepted",
        summary=f"{user.full_name} accepted their invitation",
        actor=user,
        meta=meta,
        entity_type="user",
        entity_id=user.id,
    )
    return user


# --- Lookups -----------------------------------------------------------------


def users_by_id(db: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, User]:
    if not ids:
        return {}
    return {u.id: u for u in db.scalars(select(User).where(User.id.in_(ids)))}
