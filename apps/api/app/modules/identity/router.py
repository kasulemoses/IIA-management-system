"""/auth: sign in, two-step verification, passwords, invitations."""

from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from app.core.email import EmailSender, get_email_sender
from app.core.request_meta import RequestMeta, get_request_meta
from app.modules.access.service import current_roles, effective_permissions
from app.modules.identity import service
from app.modules.identity.deps import AnySession, AppSettings, DbSession, VerifiedSession
from app.modules.identity.schemas import (
    ForgotPasswordRequest,
    LoginRequest,
    MeResponse,
    MeUser,
    MfaCodeRequest,
    MfaSetupResponse,
    PasswordChangeRequest,
    RecoveryCodesResponse,
    RoleSummary,
    TokenPasswordRequest,
)
from app.modules.identity.service import AuthContext, SessionState

router = APIRouter(prefix="/auth", tags=["auth"])

Meta = Annotated[RequestMeta, Depends(get_request_meta)]
Sender = Annotated[EmailSender, Depends(get_email_sender)]


def _set_cookie(response: Response, raw: str, settings: AppSettings) -> None:
    response.set_cookie(
        key=settings.session_cookie_name,
        value=raw,
        max_age=settings.session_absolute_hours * 3600,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


def _clear_cookie(response: Response, settings: AppSettings) -> None:
    response.delete_cookie(
        key=settings.session_cookie_name,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


def _me(db: DbSession, ctx: AuthContext) -> MeResponse:
    active = ctx.state == SessionState.ACTIVE
    return MeResponse(
        user=MeUser.model_validate(ctx.user),
        session_state=ctx.state,
        permissions=sorted(effective_permissions(db, ctx.user.id)) if active else [],
        roles=[RoleSummary.model_validate(r) for r in current_roles(db, ctx.user.id)]
        if active
        else [],
        recovery_codes_left=len(ctx.user.mfa_recovery_code_hashes),
    )


@router.post("/login", response_model=MeResponse)
def login(
    body: LoginRequest, response: Response, db: DbSession, settings: AppSettings, meta: Meta
) -> MeResponse:
    raw, ctx = service.login(
        db, email=body.email, password=body.password, settings=settings, meta=meta
    )
    _set_cookie(response, raw, settings)
    return _me(db, ctx)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    ctx: AnySession, response: Response, db: DbSession, settings: AppSettings, meta: Meta
) -> None:
    service.logout(db, ctx, meta)
    _clear_cookie(response, settings)


@router.get("/me", response_model=MeResponse)
def me(ctx: AnySession, db: DbSession) -> MeResponse:
    return _me(db, ctx)


@router.post("/mfa/verify", response_model=MeResponse)
def verify_mfa(
    body: MfaCodeRequest, ctx: AnySession, db: DbSession, settings: AppSettings, meta: Meta
) -> MeResponse:
    ctx = service.verify_mfa(db, ctx, code=body.code, settings=settings, meta=meta)
    return _me(db, ctx)


@router.post("/mfa/setup", response_model=MfaSetupResponse)
def start_mfa_setup(ctx: VerifiedSession, db: DbSession, settings: AppSettings) -> MfaSetupResponse:
    setup = service.start_mfa_setup(db, ctx, settings)
    return MfaSetupResponse(
        secret=setup.secret, otpauth_uri=setup.otpauth_uri, qr_svg_data_uri=setup.qr_svg_data_uri
    )


@router.post("/mfa/enable", response_model=RecoveryCodesResponse)
def enable_mfa(
    body: MfaCodeRequest, ctx: VerifiedSession, db: DbSession, settings: AppSettings, meta: Meta
) -> RecoveryCodesResponse:
    codes = service.enable_mfa(db, ctx, code=body.code, settings=settings, meta=meta)
    return RecoveryCodesResponse(recovery_codes=codes)


@router.post("/password/change", status_code=status.HTTP_204_NO_CONTENT)
def change_password(
    body: PasswordChangeRequest,
    ctx: VerifiedSession,
    db: DbSession,
    settings: AppSettings,
    meta: Meta,
) -> None:
    service.change_password(
        db,
        ctx,
        current_password=body.current_password,
        new_password=body.new_password,
        settings=settings,
        meta=meta,
    )


@router.post("/password/forgot", status_code=status.HTTP_202_ACCEPTED)
def forgot_password(
    body: ForgotPasswordRequest, db: DbSession, settings: AppSettings, sender: Sender, meta: Meta
) -> dict[str, str]:
    service.request_password_reset(
        db, email=body.email, settings=settings, sender=sender, meta=meta
    )
    return {"message": "If an account exists for that email, a reset link has been sent."}


@router.post("/password/reset", status_code=status.HTTP_204_NO_CONTENT)
def reset_password(
    body: TokenPasswordRequest, db: DbSession, settings: AppSettings, meta: Meta
) -> None:
    service.reset_password(
        db, token=body.token, new_password=body.password, settings=settings, meta=meta
    )


@router.post("/invitations/accept", status_code=status.HTTP_204_NO_CONTENT)
def accept_invitation(
    body: TokenPasswordRequest, db: DbSession, settings: AppSettings, meta: Meta
) -> None:
    service.accept_invitation(
        db, token=body.token, password=body.password, settings=settings, meta=meta
    )
