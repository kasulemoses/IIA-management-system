"""/settings: organisation details, numbering and payment instructions."""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.permissions import Permission
from app.core.request_meta import RequestMeta, get_request_meta
from app.modules.identity.deps import CurrentPrincipal, DbSession, require
from app.modules.identity.principal import Principal
from app.modules.settings import service
from app.modules.settings.schemas import MembershipYearOut, OrganisationOut, OrganisationUpdate

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("/organisation", response_model=OrganisationOut)
def get_organisation(db: DbSession, _: CurrentPrincipal) -> OrganisationOut:
    return OrganisationOut.model_validate(service.get_org(db))


@router.patch("/organisation", response_model=OrganisationOut)
def update_organisation(
    body: OrganisationUpdate,
    db: DbSession,
    principal: Annotated[Principal, Depends(require(Permission.SETTINGS_MANAGE))],
    meta: Annotated[RequestMeta, Depends(get_request_meta)],
) -> OrganisationOut:
    changes = body.model_dump(exclude_unset=True)
    org = service.update_org(db, actor=principal.user, changes=changes, meta=meta)
    return OrganisationOut.model_validate(org)


@router.get("/membership-year", response_model=MembershipYearOut)
def current_membership_year(db: DbSession, _: CurrentPrincipal) -> MembershipYearOut:
    year = service.membership_year_for(
        service.local_today(), service.get_org(db).membership_year_start_month
    )
    return MembershipYearOut(
        label=year.label, start=year.start.isoformat(), end=year.end.isoformat()
    )
