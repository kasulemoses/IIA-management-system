"""/staff/users: staff account administration and role grants."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from app.core.clock import utcnow
from app.core.email import EmailSender, get_email_sender
from app.core.pagination import Page, PageParams, get_page_params, paginate
from app.core.permissions import Permission
from app.core.request_meta import RequestMeta, get_request_meta
from app.modules.access import service as access
from app.modules.access.models import Role
from app.modules.access.presenters import present_grants
from app.modules.access.schemas import GrantCreate, GrantOut, RoleRef
from app.modules.approvals.presenters import present_approvals
from app.modules.identity import service as identity
from app.modules.identity.deps import AppSettings, DbSession, require
from app.modules.identity.models import User
from app.modules.identity.principal import Principal
from app.modules.identity.schemas import SessionOut
from app.modules.staff import service
from app.modules.staff.schemas import (
    GrantResult,
    StaffInvite,
    StaffInviteResult,
    StaffUpdate,
    StaffUserOut,
)

router = APIRouter(prefix="/staff/users", tags=["staff"])

Meta = Annotated[RequestMeta, Depends(get_request_meta)]
Sender = Annotated[EmailSender, Depends(get_email_sender)]
Reader = Annotated[Principal, Depends(require(Permission.STAFF_USERS_READ))]
Manager = Annotated[Principal, Depends(require(Permission.STAFF_USERS_MANAGE))]
GrantManager = Annotated[Principal, Depends(require(Permission.ACCESS_GRANTS_MANAGE))]


def _present(user: User, roles: list[Role]) -> StaffUserOut:
    return StaffUserOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        is_active=user.is_active,
        mfa_enabled=user.mfa_enabled,
        invitation_pending=not user.has_password,
        last_login_at=user.last_login_at,
        locked_until=user.locked_until
        if user.locked_until and user.locked_until > utcnow()
        else None,
        created_at=user.created_at,
        roles=[RoleRef.model_validate(r) for r in roles],
    )


def _present_one(db: DbSession, user: User) -> StaffUserOut:
    return _present(user, service.current_roles_for(db, [user.id])[user.id])


def _present_outcome(db: DbSession, outcome: access.GrantOutcome) -> GrantResult:
    if outcome.grant is not None:
        role = db.get(Role, outcome.grant.role_id)
        assert role is not None  # noqa: S101
        return GrantResult(grant=present_grants(db, [(outcome.grant, role)])[0])
    assert outcome.approval is not None  # noqa: S101
    return GrantResult(approval=present_approvals(db, [outcome.approval])[0])


@router.get("", response_model=Page[StaffUserOut])
def list_staff(
    db: DbSession,
    _: Reader,
    params: Annotated[PageParams, Depends(get_page_params)],
    q: str | None = None,
    is_active: bool | None = None,
) -> Page[StaffUserOut]:
    users, total = paginate(db, service.query_staff(q=q, is_active=is_active), params)
    roles = service.current_roles_for(db, [u.id for u in users])
    return Page(
        items=[_present(u, roles[u.id]) for u in users],
        total=total,
        page=params.page,
        page_size=params.page_size,
    )


@router.post("", response_model=StaffInviteResult, status_code=status.HTTP_201_CREATED)
def invite_staff(
    body: StaffInvite,
    db: DbSession,
    principal: Manager,
    settings: AppSettings,
    sender: Sender,
    meta: Meta,
) -> StaffInviteResult:
    result = service.invite(
        db,
        actor=principal,
        email=body.email,
        full_name=body.full_name,
        role_keys=body.roles,
        settings=settings,
        sender=sender,
        meta=meta,
    )
    return StaffInviteResult(
        user=_present_one(db, result.user),
        role_changes=[_present_outcome(db, o) for o in result.outcomes],
    )


@router.get("/{user_id}", response_model=StaffUserOut)
def get_staff(user_id: uuid.UUID, db: DbSession, _: Reader) -> StaffUserOut:
    return _present_one(db, service.get_staff(db, user_id))


@router.patch("/{user_id}", response_model=StaffUserOut)
def update_staff(
    user_id: uuid.UUID, body: StaffUpdate, db: DbSession, principal: Manager, meta: Meta
) -> StaffUserOut:
    user = service.update(
        db,
        actor=principal,
        user_id=user_id,
        full_name=body.full_name,
        is_active=body.is_active,
        meta=meta,
    )
    return _present_one(db, user)


@router.post("/{user_id}/invitation", status_code=status.HTTP_204_NO_CONTENT)
def resend_invitation(
    user_id: uuid.UUID,
    db: DbSession,
    principal: Manager,
    settings: AppSettings,
    sender: Sender,
    meta: Meta,
) -> None:
    service.resend_invitation(
        db, actor=principal, user_id=user_id, settings=settings, sender=sender, meta=meta
    )


@router.get("/{user_id}/sessions", response_model=list[SessionOut])
def list_sessions(user_id: uuid.UUID, db: DbSession, _: Manager) -> list[SessionOut]:
    service.get_staff(db, user_id)
    return [SessionOut.model_validate(s) for s in identity.list_active_sessions(db, user_id)]


@router.post("/{user_id}/sessions/revoke", status_code=status.HTTP_204_NO_CONTENT)
def revoke_sessions(user_id: uuid.UUID, db: DbSession, principal: Manager, meta: Meta) -> None:
    service.revoke_sessions(db, actor=principal, user_id=user_id, meta=meta)


@router.post("/{user_id}/password-reset", status_code=status.HTTP_204_NO_CONTENT)
def send_password_reset(
    user_id: uuid.UUID,
    db: DbSession,
    principal: Manager,
    settings: AppSettings,
    sender: Sender,
    meta: Meta,
) -> None:
    """Unlock a locked-out account and email the person a reset link."""
    service.unlock_and_send_reset(
        db, actor=principal, user_id=user_id, settings=settings, sender=sender, meta=meta
    )


@router.post("/{user_id}/mfa/reset", status_code=status.HTTP_204_NO_CONTENT)
def reset_mfa(user_id: uuid.UUID, db: DbSession, principal: Manager, meta: Meta) -> None:
    service.reset_mfa(db, actor=principal, user_id=user_id, meta=meta)


@router.get("/{user_id}/grants", response_model=list[GrantOut])
def list_grants(user_id: uuid.UUID, db: DbSession, _: Reader) -> list[GrantOut]:
    service.get_staff(db, user_id)
    return present_grants(db, access.list_grants(db, user_id))


@router.post(
    "/{user_id}/grants",
    response_model=GrantResult,
    status_code=status.HTTP_201_CREATED,
    responses={202: {"model": GrantResult, "description": "Waiting for approval"}},
)
def grant_role(
    user_id: uuid.UUID,
    body: GrantCreate,
    response: Response,
    db: DbSession,
    principal: GrantManager,
    meta: Meta,
) -> GrantResult:
    outcome = access.request_grant(
        db,
        actor=principal,
        request=access.GrantRequest(
            user_id=user_id,
            role_key=body.role_key,
            valid_from=body.valid_from,
            valid_until=body.valid_until,
            reason=body.reason,
        ),
        meta=meta,
    )
    if outcome.approval is not None:
        response.status_code = status.HTTP_202_ACCEPTED
    return _present_outcome(db, outcome)
