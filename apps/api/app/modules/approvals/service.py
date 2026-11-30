"""Maker-checker engine.

Modules register a handler per action (e.g. "access.grant_role"). Creating a
request stores the intended change; approving it runs the handler in the same
transaction, so either the action happens and the request is marked approved,
or neither happens.
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.errors import BusinessRuleError, ConflictError, NotFoundError, PermissionDeniedError
from app.core.request_meta import RequestMeta
from app.modules.approvals.models import ApprovalRequest, ApprovalStatus
from app.modules.audit import service as audit
from app.modules.identity.models import User
from app.modules.identity.principal import Principal

ApprovalHandler = Callable[
    [Session, ApprovalRequest, Principal, RequestMeta], dict[str, Any] | None
]

_HANDLERS: dict[str, ApprovalHandler] = {}


def register_handler(action: str, handler: ApprovalHandler) -> None:
    if action in _HANDLERS and _HANDLERS[action] is not handler:
        raise RuntimeError(f"Approval handler already registered for {action!r}")
    _HANDLERS[action] = handler


def create_request(
    db: Session,
    *,
    action: str,
    summary: str,
    payload: dict[str, Any],
    requested_by: User,
    meta: RequestMeta,
    entity_type: str | None = None,
    entity_id: str | None = None,
    target_user_id: uuid.UUID | None = None,
    note: str | None = None,
) -> ApprovalRequest:
    if action not in _HANDLERS:
        raise RuntimeError(f"No approval handler registered for {action!r}")
    request = ApprovalRequest(
        action=action,
        status=ApprovalStatus.PENDING,
        summary=summary,
        payload=payload,
        entity_type=entity_type,
        entity_id=entity_id,
        target_user_id=target_user_id,
        requested_by_id=requested_by.id,
        requested_at=utcnow(),
        request_note=note,
    )
    db.add(request)
    db.flush()
    audit.record(
        db,
        action="approval.requested",
        summary=f"Requested approval: {summary}",
        actor=requested_by,
        meta=meta,
        entity_type="approval_request",
        entity_id=request.id,
        changes={"action": action, "payload": payload},
    )
    return request


def _get_for_update(db: Session, request_id: uuid.UUID) -> ApprovalRequest:
    request = db.scalar(
        select(ApprovalRequest).where(ApprovalRequest.id == request_id).with_for_update()
    )
    if request is None:
        raise NotFoundError("Approval request not found.")
    if request.status != ApprovalStatus.PENDING:
        raise ConflictError(f"This request has already been {request.status}.")
    return request


def _check_decider(request: ApprovalRequest, decider: Principal) -> None:
    if request.requested_by_id == decider.user.id:
        raise PermissionDeniedError("You cannot approve or reject your own request.")
    if request.target_user_id == decider.user.id:
        raise PermissionDeniedError("You cannot decide a request that affects your own account.")


def approve(
    db: Session,
    request_id: uuid.UUID,
    *,
    decider: Principal,
    meta: RequestMeta,
    note: str | None = None,
) -> ApprovalRequest:
    request = _get_for_update(db, request_id)
    _check_decider(request, decider)
    handler = _HANDLERS.get(request.action)
    if handler is None:
        raise BusinessRuleError(f"Approvals for {request.action!r} are not supported.")

    request.result = handler(db, request, decider, meta)
    request.status = ApprovalStatus.APPROVED
    request.decided_by_id = decider.user.id
    request.decided_at = utcnow()
    request.decision_note = note
    audit.record(
        db,
        action="approval.approved",
        summary=f"Approved: {request.summary}",
        actor=decider.user,
        meta=meta,
        entity_type="approval_request",
        entity_id=request.id,
        changes={"note": note} if note else None,
    )
    return request


def reject(
    db: Session,
    request_id: uuid.UUID,
    *,
    decider: Principal,
    meta: RequestMeta,
    note: str,
) -> ApprovalRequest:
    request = _get_for_update(db, request_id)
    _check_decider(request, decider)
    request.status = ApprovalStatus.REJECTED
    request.decided_by_id = decider.user.id
    request.decided_at = utcnow()
    request.decision_note = note
    audit.record(
        db,
        action="approval.rejected",
        summary=f"Rejected: {request.summary}",
        actor=decider.user,
        meta=meta,
        entity_type="approval_request",
        entity_id=request.id,
        changes={"note": note},
    )
    return request


def cancel(
    db: Session, request_id: uuid.UUID, *, actor: Principal, meta: RequestMeta
) -> ApprovalRequest:
    request = _get_for_update(db, request_id)
    if request.requested_by_id != actor.user.id:
        raise PermissionDeniedError("Only the person who made the request can cancel it.")
    request.status = ApprovalStatus.CANCELLED
    request.decided_by_id = actor.user.id
    request.decided_at = utcnow()
    audit.record(
        db,
        action="approval.cancelled",
        summary=f"Cancelled: {request.summary}",
        actor=actor.user,
        meta=meta,
        entity_type="approval_request",
        entity_id=request.id,
    )
    return request


def get(db: Session, request_id: uuid.UUID) -> ApprovalRequest:
    request = db.get(ApprovalRequest, request_id)
    if request is None:
        raise NotFoundError("Approval request not found.")
    return request


@dataclass(frozen=True)
class ApprovalFilters:
    status: ApprovalStatus | None = None
    action: str | None = None
    requested_by_id: uuid.UUID | None = None


def query_requests(filters: ApprovalFilters) -> Select[ApprovalRequest]:
    stmt = select(ApprovalRequest).order_by(ApprovalRequest.requested_at.desc())
    if filters.status:
        stmt = stmt.where(ApprovalRequest.status == filters.status)
    if filters.action:
        stmt = stmt.where(ApprovalRequest.action == filters.action)
    if filters.requested_by_id:
        stmt = stmt.where(ApprovalRequest.requested_by_id == filters.requested_by_id)
    return stmt


def find_pending(
    db: Session, *, action: str, target_user_id: uuid.UUID, payload_key: str, payload_value: str
) -> ApprovalRequest | None:
    return db.scalar(
        select(ApprovalRequest).where(
            ApprovalRequest.status == ApprovalStatus.PENDING,
            ApprovalRequest.action == action,
            ApprovalRequest.target_user_id == target_user_id,
            ApprovalRequest.payload[payload_key].astext == payload_value,
        )
    )
