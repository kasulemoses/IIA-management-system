"""/public/applications (applicants, by secret link) and /applications (staff)."""

import csv
import io
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Header, Query, Response, UploadFile, status
from fastapi.responses import StreamingResponse

from app.core.email import EmailSender, get_email_sender
from app.core.errors import BusinessRuleError
from app.core.pagination import Page, PageParams, get_page_params, paginate
from app.core.permissions import Permission
from app.core.request_meta import RequestMeta, get_request_meta
from app.modules.applications import service
from app.modules.applications.models import Application, ApplicationStatus, DocumentKind
from app.modules.applications.schemas import (
    ApplicantUpdate,
    ApplicantView,
    ApplicationCounts,
    ApplicationOut,
    ApplicationSummary,
    ChecklistUpdate,
    DecisionIn,
    GlobalIdIn,
    NotesIn,
    PublicCategory,
    RejectIn,
    ResumeIn,
    ReturnIn,
    StartIn,
    StartOut,
)
from app.modules.billing import invoice_service
from app.modules.billing.pdf import invoice_pdf
from app.modules.files import service as files
from app.modules.files.models import StoredFile
from app.modules.identity.deps import AppSettings, DbSession, require
from app.modules.identity.principal import Principal
from app.modules.settings.service import get_org

Meta = Annotated[RequestMeta, Depends(get_request_meta)]
Sender = Annotated[EmailSender, Depends(get_email_sender)]
Pages = Annotated[PageParams, Depends(get_page_params)]
Reviewer = Annotated[Principal, Depends(require(Permission.APPLICATIONS_REVIEW))]
Approver = Annotated[Principal, Depends(require(Permission.APPLICATIONS_APPROVE))]

TOKEN_HEADER = "X-Application-Token"  # noqa: S105 - header name, not a secret

public_router = APIRouter(prefix="/public", tags=["applications"])
router = APIRouter(prefix="/applications", tags=["applications"])


def _file_response(stored: StoredFile, *, inline: bool = True) -> Response:
    disposition = "inline" if inline else "attachment"
    return Response(
        content=stored.data,
        media_type=stored.content_type,
        headers={
            "Content-Disposition": f'{disposition}; filename="{stored.filename}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )


def current_application(
    db: DbSession, token: Annotated[str | None, Header(alias=TOKEN_HEADER)] = None
) -> Application:
    return service.by_token(db, token, lock=True)


Current = Annotated[Application, Depends(current_application)]


# --- Applicant ------------------------------------------------------------------------------


@public_router.get("/membership-categories", response_model=list[PublicCategory])
def list_categories(db: DbSession) -> list[PublicCategory]:
    return service.public_categories(db)


@public_router.post("/applications", response_model=StartOut, status_code=status.HTTP_201_CREATED)
def start_application(
    body: StartIn, db: DbSession, settings: AppSettings, sender: Sender, meta: Meta
) -> StartOut:
    return service.start(db, body, settings=settings, sender=sender, meta=meta)


@public_router.post("/applications/resume", status_code=status.HTTP_202_ACCEPTED)
def resume_application(
    body: ResumeIn, db: DbSession, settings: AppSettings, sender: Sender
) -> dict[str, str]:
    service.request_resume(db, email=str(body.email), settings=settings, sender=sender)
    return {"message": "If you have an application in progress, we have emailed you a link to it."}


@public_router.get("/applications/current", response_model=ApplicantView)
def my_application(app: Current, db: DbSession) -> ApplicantView:
    return service.applicant_view(db, app)


@public_router.patch("/applications/current", response_model=ApplicantView)
def save_application(body: ApplicantUpdate, app: Current, db: DbSession) -> ApplicantView:
    service.update(db, app, body)
    db.flush()
    return service.applicant_view(db, app)


@public_router.post("/applications/current/documents", response_model=ApplicantView)
async def upload_document(
    app: Current,
    db: DbSession,
    kind: Annotated[DocumentKind, Form()],
    file: Annotated[UploadFile, File()],
) -> ApplicantView:
    content = await file.read(files.MAX_BYTES + 1)
    service.add_document(db, app, kind=kind, content=content, filename=file.filename or "document")
    return service.applicant_view(db, app)


@public_router.delete("/applications/current/documents/{document_id}", response_model=ApplicantView)
def delete_document(document_id: uuid.UUID, app: Current, db: DbSession) -> ApplicantView:
    service.remove_document(db, app, document_id)
    return service.applicant_view(db, app)


@public_router.get("/applications/current/documents/{document_id}", response_class=Response)
def my_document(document_id: uuid.UUID, app: Current, db: DbSession) -> Response:
    return _file_response(service.document_file(db, app, document_id))


@public_router.post("/applications/current/submit", response_model=ApplicantView)
def submit_application(
    app: Current, db: DbSession, settings: AppSettings, sender: Sender, meta: Meta
) -> ApplicantView:
    service.submit(db, app, settings=settings, sender=sender, meta=meta)
    return service.applicant_view(db, app)


@public_router.post("/applications/current/withdraw", response_model=ApplicantView)
def withdraw_application(app: Current, db: DbSession, meta: Meta) -> ApplicantView:
    service.withdraw(db, app, meta=meta)
    return service.applicant_view(db, app)


@public_router.get("/applications/current/invoice.pdf", response_class=Response)
def my_invoice(app: Current, db: DbSession) -> Response:
    if app.invoice_id is None:
        raise BusinessRuleError("There is no invoice for this application yet.")
    invoice = invoice_service.get_invoice(db, app.invoice_id)
    content = invoice_pdf(get_org(db), invoice, invoice_service.get_lines(db, invoice.id))
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{invoice.number}.pdf"'},
    )


# --- Staff ------------------------------------------------------------------------------------


@router.get("", response_model=Page[ApplicationSummary])
def list_applications(
    db: DbSession,
    _: Reviewer,
    params: Pages,
    status_filter: Annotated[ApplicationStatus | None, Query(alias="status")] = None,
    q: str | None = None,
    overdue: bool = False,
) -> Page[ApplicationSummary]:
    rows, total = paginate(db, service.query(status=status_filter, q=q, overdue=overdue), params)
    return Page(
        items=service.summaries(db, rows), total=total, page=params.page, page_size=params.page_size
    )


@router.get("/counts", response_model=ApplicationCounts)
def application_counts(db: DbSession, _: Reviewer) -> ApplicationCounts:
    return ApplicationCounts.model_validate(service.counts(db))


def _csv(rows: list[list[str]], filename: str) -> StreamingResponse:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(service.EXPORT_COLUMNS)
    writer.writerows(rows)
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/iia-global.csv", response_class=StreamingResponse)
def iia_global_all(db: DbSession, _: Reviewer) -> StreamingResponse:
    """Every approved applicant, for checking. Doesn't change anything."""
    rows = [row for _id, row in service.export_rows(db, only_new=False)]
    return _csv(rows, "iia-global-all-approved.csv")


@router.post("/iia-global/export", response_class=StreamingResponse)
def iia_global_export(db: DbSession, principal: Reviewer, meta: Meta) -> StreamingResponse:
    """Approved applicants not yet sent to IIA Global; they are marked as sent."""
    exported = service.export_rows(db, only_new=True)
    service.mark_sent(db, [i for i, _row in exported], actor=principal.user, meta=meta)
    return _csv([row for _id, row in exported], "iia-global-new-members.csv")


@router.get("/{application_id}", response_model=ApplicationOut)
def get_application(application_id: uuid.UUID, db: DbSession, _: Reviewer) -> ApplicationOut:
    return service.detail(db, service.get(db, application_id))


@router.get("/{application_id}/documents/{document_id}", response_class=Response)
def get_document(
    application_id: uuid.UUID, document_id: uuid.UUID, db: DbSession, _: Reviewer
) -> Response:
    app = service.get(db, application_id)
    return _file_response(service.document_file(db, app, document_id))


@router.put("/{application_id}/checklist", response_model=ApplicationOut)
def update_checklist(
    application_id: uuid.UUID, body: ChecklistUpdate, db: DbSession, principal: Reviewer, meta: Meta
) -> ApplicationOut:
    app = service.get(db, application_id, lock=True)
    service.set_check(db, app, key=body.key, done=body.done, actor=principal.user, meta=meta)
    return service.detail(db, app)


@router.put("/{application_id}/notes", response_model=ApplicationOut)
def update_notes(
    application_id: uuid.UUID, body: NotesIn, db: DbSession, _: Reviewer
) -> ApplicationOut:
    app = service.get(db, application_id, lock=True)
    service.set_notes(app, body.reviewer_notes)
    return service.detail(db, app)


@router.post("/{application_id}/return", response_model=ApplicationOut)
def return_application(
    application_id: uuid.UUID,
    body: ReturnIn,
    db: DbSession,
    principal: Reviewer,
    settings: AppSettings,
    sender: Sender,
    meta: Meta,
) -> ApplicationOut:
    app = service.get(db, application_id, lock=True)
    service.return_for_correction(
        db,
        app,
        message=body.message,
        actor=principal.user,
        settings=settings,
        sender=sender,
        meta=meta,
    )
    return service.detail(db, app)


@router.post("/{application_id}/approve", response_model=ApplicationOut)
def approve_application(
    application_id: uuid.UUID,
    body: DecisionIn,
    db: DbSession,
    principal: Approver,
    settings: AppSettings,
    sender: Sender,
    meta: Meta,
) -> ApplicationOut:
    app = service.get(db, application_id, lock=True)
    service.approve(
        db, app, note=body.note, actor=principal, settings=settings, sender=sender, meta=meta
    )
    return service.detail(db, app)


@router.post("/{application_id}/reject", response_model=ApplicationOut)
def reject_application(
    application_id: uuid.UUID,
    body: RejectIn,
    db: DbSession,
    principal: Approver,
    settings: AppSettings,
    sender: Sender,
    meta: Meta,
) -> ApplicationOut:
    app = service.get(db, application_id, lock=True)
    service.reject(
        db,
        app,
        reason=body.reason,
        actor=principal.user,
        settings=settings,
        sender=sender,
        meta=meta,
    )
    return service.detail(db, app)


@router.put("/{application_id}/iia-global-id", response_model=ApplicationOut)
def set_iia_global_id(
    application_id: uuid.UUID, body: GlobalIdIn, db: DbSession, principal: Reviewer, meta: Meta
) -> ApplicationOut:
    app = service.get(db, application_id, lock=True)
    service.set_global_id(db, app, value=body.iia_global_id, actor=principal.user, meta=meta)
    return service.detail(db, app)
