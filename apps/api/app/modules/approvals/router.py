"""/approvals: maker-checker inbox."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.core.pagination import Page, PageParams, get_page_params, paginate
from app.core.permissions import Permission
from app.core.request_meta import RequestMeta, get_request_meta
from app.modules.approvals import service
from app.modules.approvals.models import ApprovalStatus
from app.modules.approvals.presenters import present_approvals
from app.modules.approvals.schemas import ApprovalOut, ApproveBody, RejectBody
from app.modules.identity.deps import CurrentPrincipal, DbSession, require
from app.modules.identity.principal import Principal

router = APIRouter(prefix="/approvals", tags=["approvals"])

Meta = Annotated[RequestMeta, Depends(get_request_meta)]
Reader = Annotated[Principal, Depends(require(Permission.APPROVALS_READ))]
Decider = Annotated[Principal, Depends(require(Permission.APPROVALS_DECIDE))]


@router.get("", response_model=Page[ApprovalOut])
def list_approvals(
    db: DbSession,
    principal: CurrentPrincipal,
    params: Annotated[PageParams, Depends(get_page_params)],
    status: ApprovalStatus | None = None,
    action: str | None = None,
    mine: Annotated[bool, Query(description="Only requests I made")] = False,
) -> Page[ApprovalOut]:
    # Everyone may see their own requests; seeing others' needs approvals.read.
    if not mine and not principal.has(Permission.APPROVALS_READ):
        mine = True
    filters = service.ApprovalFilters(
        status=status, action=action, requested_by_id=principal.user.id if mine else None
    )
    rows, total = paginate(db, service.query_requests(filters), params)
    return Page(
        items=present_approvals(db, rows),
        total=total,
        page=params.page,
        page_size=params.page_size,
    )


@router.get("/{request_id}", response_model=ApprovalOut)
def get_approval(request_id: uuid.UUID, db: DbSession, principal: Reader) -> ApprovalOut:
    return present_approvals(db, [service.get(db, request_id)])[0]


@router.post("/{request_id}/approve", response_model=ApprovalOut)
def approve(
    request_id: uuid.UUID, body: ApproveBody, db: DbSession, principal: Decider, meta: Meta
) -> ApprovalOut:
    request = service.approve(db, request_id, decider=principal, meta=meta, note=body.note)
    return present_approvals(db, [request])[0]


@router.post("/{request_id}/reject", response_model=ApprovalOut)
def reject(
    request_id: uuid.UUID, body: RejectBody, db: DbSession, principal: Decider, meta: Meta
) -> ApprovalOut:
    request = service.reject(db, request_id, decider=principal, meta=meta, note=body.note)
    return present_approvals(db, [request])[0]


@router.post("/{request_id}/cancel", response_model=ApprovalOut)
def cancel(
    request_id: uuid.UUID, db: DbSession, principal: CurrentPrincipal, meta: Meta
) -> ApprovalOut:
    request = service.cancel(db, request_id, actor=principal, meta=meta)
    return present_approvals(db, [request])[0]
