"""FastAPI dependencies for authentication and authorisation."""

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.errors import AuthenticationError, PermissionDeniedError
from app.core.permissions import Permission
from app.modules.access.service import effective_permissions
from app.modules.identity.principal import Principal
from app.modules.identity.service import AuthContext, SessionState, load_session

DbSession = Annotated[Session, Depends(get_db)]
AppSettings = Annotated[Settings, Depends(get_settings)]


def get_auth_context(request: Request, db: DbSession, settings: AppSettings) -> AuthContext:
    """Any signed-in session, including one still waiting for two-step verification."""
    raw = request.cookies.get(settings.session_cookie_name)
    ctx = load_session(db, raw, settings) if raw else None
    if ctx is None:
        raise AuthenticationError("Please sign in.")
    return ctx


AnySession = Annotated[AuthContext, Depends(get_auth_context)]


def get_verified_session(ctx: AnySession) -> AuthContext:
    """Signed in and past two-step verification (may still need to enrol in MFA)."""
    if ctx.state == SessionState.MFA_REQUIRED:
        raise AuthenticationError("Enter your verification code to continue.")
    return ctx


VerifiedSession = Annotated[AuthContext, Depends(get_verified_session)]


def get_principal(ctx: AnySession, db: DbSession) -> Principal:
    """A fully signed-in staff user (password + two-step verification done).

    Member accounts use the portal's own dependency and never reach staff routes.
    """
    if ctx.state == SessionState.MFA_REQUIRED:
        raise AuthenticationError("Enter your verification code to continue.")
    if ctx.state == SessionState.MFA_SETUP_REQUIRED:
        raise PermissionDeniedError("Set up two-step verification to continue.")
    if not ctx.user.is_staff:
        raise PermissionDeniedError("This area is for IIA Uganda staff.")
    return Principal(
        user=ctx.user, session=ctx.session, permissions=effective_permissions(db, ctx.user.id)
    )


CurrentPrincipal = Annotated[Principal, Depends(get_principal)]


def require(*permissions: Permission) -> Callable[[Principal], Principal]:
    """Dependency factory: `principal: Annotated[Principal, Depends(require(P.X))]`."""

    def dependency(principal: CurrentPrincipal) -> Principal:
        missing = [p for p in permissions if p not in principal.permissions]
        if missing:
            raise PermissionDeniedError(
                "You do not have permission to do this.", details={"missing": missing}
            )
        return principal

    return dependency
