"""/access: roles, permissions and revoking grants."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.permissions import PERMISSION_DESCRIPTIONS, Permission
from app.core.request_meta import RequestMeta, get_request_meta
from app.modules.access import service
from app.modules.access.models import Role
from app.modules.access.presenters import present_grants
from app.modules.access.schemas import ApproversOut, GrantOut, GrantRevoke, PermissionOut, RoleOut
from app.modules.identity.deps import DbSession, require
from app.modules.identity.principal import Principal

router = APIRouter(prefix="/access", tags=["access"])

Meta = Annotated[RequestMeta, Depends(get_request_meta)]
RoleReader = Annotated[Principal, Depends(require(Permission.ACCESS_ROLES_READ))]
GrantManager = Annotated[Principal, Depends(require(Permission.ACCESS_GRANTS_MANAGE))]


def _role_out(role: Role) -> RoleOut:
    return RoleOut(
        id=role.id,
        key=role.key,
        name=role.name,
        description=role.description,
        is_system=role.is_system,
        requires_approval=role.requires_approval,
        permissions=sorted(service.role_permissions(role)),
    )


@router.get("/permissions", response_model=list[PermissionOut])
def list_permissions(_: RoleReader) -> list[PermissionOut]:
    return [PermissionOut(key=p.value, description=PERMISSION_DESCRIPTIONS[p]) for p in Permission]


@router.get("/approvers", response_model=ApproversOut)
def list_approvers(db: DbSession, _: RoleReader) -> ApproversOut:
    """Who can approve requests. Fewer than two means approvals can get stuck."""
    people = service.approvers(db)
    return ApproversOut(count=len(people), names=[u.full_name for u in people])


@router.get("/roles", response_model=list[RoleOut])
def list_roles(db: DbSession, _: RoleReader) -> list[RoleOut]:
    return [_role_out(role) for role in service.list_roles(db)]


@router.post("/grants/{grant_id}/revoke", response_model=GrantOut)
def revoke_grant(
    grant_id: uuid.UUID, body: GrantRevoke, db: DbSession, principal: GrantManager, meta: Meta
) -> GrantOut:
    grant = service.revoke_grant(
        db, actor=principal, grant_id=grant_id, reason=body.reason, meta=meta
    )
    role = db.get(Role, grant.role_id)
    assert role is not None  # noqa: S101
    return present_grants(db, [(grant, role)])[0]
