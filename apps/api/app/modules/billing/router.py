"""/billing and /membership/categories endpoints."""

import json
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile, status

from app.core import csv_import
from app.core.email import EmailSender, get_email_sender
from app.core.errors import BusinessRuleError, PermissionDeniedError
from app.core.pagination import Page, PageParams, get_page_params, paginate
from app.core.permissions import Permission
from app.core.request_meta import RequestMeta, get_request_meta
from app.modules.approvals.presenters import present_approvals
from app.modules.billing import (
    catalog_service,
    exceptions_service,
    invoice_service,
    payment_service,
    reconciliation_service,
)
from app.modules.billing.models import (
    InvoiceStatus,
    PaymentMethod,
    PaymentStatus,
    StatementLineStatus,
    StatementSource,
)
from app.modules.billing.pdf import invoice_pdf
from app.modules.billing.presenters import (
    categories_out,
    imports_out,
    invoice_detail,
    invoice_summaries,
    lines_out,
    payments_out,
)
from app.modules.billing.schemas import (
    AllocateIn,
    ApprovalPending,
    BillingAttentionOut,
    CatalogItemCreate,
    CatalogItemOut,
    CatalogItemUpdate,
    CategoryCreate,
    CategoryOut,
    CategoryUpdate,
    CreatePaymentFromLine,
    IgnoreLine,
    InvoiceIn,
    InvoiceOut,
    InvoiceSummary,
    IssueOptions,
    MatchLine,
    PaymentIn,
    PaymentOut,
    PriceChange,
    RejectIn,
    StatementImportOut,
    StatementLineOut,
    StatementPreviewOut,
    VoidRequest,
)
from app.modules.identity.deps import CurrentPrincipal, DbSession, require
from app.modules.identity.principal import Principal
from app.modules.settings.service import get_org

router = APIRouter(tags=["billing"])

Meta = Annotated[RequestMeta, Depends(get_request_meta)]
Sender = Annotated[EmailSender, Depends(get_email_sender)]
Pages = Annotated[PageParams, Depends(get_page_params)]
Reader = Annotated[Principal, Depends(require(Permission.BILLING_READ))]
FeeManager = Annotated[Principal, Depends(require(Permission.BILLING_FEES_MANAGE))]
InvoiceManager = Annotated[Principal, Depends(require(Permission.BILLING_INVOICES_MANAGE))]
Recorder = Annotated[Principal, Depends(require(Permission.BILLING_PAYMENTS_RECORD))]
Confirmer = Annotated[Principal, Depends(require(Permission.BILLING_PAYMENTS_CONFIRM))]

PENDING_RESPONSE = {202: {"model": ApprovalPending, "description": "Sent for approval"}}


def _pending(db: DbSession, request: object) -> ApprovalPending:
    return ApprovalPending(approval=present_approvals(db, [request])[0])  # type: ignore[list-item]


def _pdf(content: bytes, filename: str) -> Response:
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )


def _can_see_catalog(principal: Principal) -> None:
    if not (
        principal.has(Permission.BILLING_READ) or principal.has(Permission.BILLING_FEES_MANAGE)
    ):
        raise PermissionDeniedError("You do not have permission to view fees.")


# --- Catalog -------------------------------------------------------------------


@router.get("/billing/catalog", response_model=list[CatalogItemOut])
def list_catalog(
    db: DbSession, principal: CurrentPrincipal, active_only: bool = False
) -> list[CatalogItemOut]:
    _can_see_catalog(principal)
    items = catalog_service.list_items(db, include_inactive=not active_only)
    return [CatalogItemOut.model_validate(i) for i in items]


@router.post(
    "/billing/catalog",
    response_model=ApprovalPending,
    status_code=status.HTTP_202_ACCEPTED,
)
def request_catalog_item(
    body: CatalogItemCreate, db: DbSession, principal: FeeManager, meta: Meta
) -> ApprovalPending:
    data = body.model_dump(exclude={"note"})
    request = catalog_service.request_new_item(
        db, actor=principal, data=data, meta=meta, note=body.note
    )
    return _pending(db, request)


@router.patch("/billing/catalog/{item_id}", response_model=CatalogItemOut)
def update_catalog_item(
    item_id: uuid.UUID, body: CatalogItemUpdate, db: DbSession, principal: FeeManager, meta: Meta
) -> CatalogItemOut:
    item = catalog_service.update_item_details(
        db, actor=principal, item_id=item_id, changes=body.model_dump(exclude_unset=True), meta=meta
    )
    return CatalogItemOut.model_validate(item)


@router.post(
    "/billing/catalog/{item_id}/price",
    response_model=ApprovalPending,
    status_code=status.HTTP_202_ACCEPTED,
)
def request_price_change(
    item_id: uuid.UUID, body: PriceChange, db: DbSession, principal: FeeManager, meta: Meta
) -> ApprovalPending:
    request = catalog_service.request_price_change(
        db, actor=principal, item_id=item_id, new_price=body.unit_price, meta=meta, note=body.note
    )
    return _pending(db, request)


# --- Membership categories -------------------------------------------------------


@router.get("/membership/categories", response_model=list[CategoryOut], tags=["membership"])
def list_categories(db: DbSession, _: CurrentPrincipal) -> list[CategoryOut]:
    return categories_out(db, catalog_service.list_categories(db))


@router.post(
    "/membership/categories",
    response_model=ApprovalPending,
    status_code=status.HTTP_202_ACCEPTED,
    tags=["membership"],
)
def request_category(
    body: CategoryCreate, db: DbSession, principal: FeeManager, meta: Meta
) -> ApprovalPending:
    request = catalog_service.request_new_category(
        db, actor=principal, data=body.model_dump(exclude={"note"}), meta=meta, note=body.note
    )
    return _pending(db, request)


@router.patch(
    "/membership/categories/{category_id}", response_model=CategoryOut, tags=["membership"]
)
def update_category(
    category_id: uuid.UUID, body: CategoryUpdate, db: DbSession, principal: FeeManager, meta: Meta
) -> CategoryOut:
    category = catalog_service.update_category_details(
        db,
        actor=principal,
        category_id=category_id,
        changes=body.model_dump(exclude_unset=True),
        meta=meta,
    )
    return categories_out(db, [category])[0]


# --- Invoices --------------------------------------------------------------------


def _invoice_input(body: InvoiceIn) -> invoice_service.InvoiceInput:
    return invoice_service.InvoiceInput(
        customer_name=body.customer_name,
        customer_email=body.customer_email,
        customer_phone=body.customer_phone,
        customer_address=body.customer_address,
        customer_tin=body.customer_tin,
        customer_reference=body.customer_reference,
        notes=body.notes,
        lines=[
            invoice_service.LineInput(
                catalog_item_id=line.catalog_item_id,
                description=line.description,
                quantity=line.quantity,
                unit_price=line.unit_price,
            )
            for line in body.lines
        ],
    )


@router.get("/billing/invoices", response_model=Page[InvoiceSummary])
def list_invoices(
    db: DbSession,
    _: Reader,
    params: Pages,
    status: InvoiceStatus | None = None,
    q: str | None = None,
    overdue: bool = False,
) -> Page[InvoiceSummary]:
    filters = invoice_service.InvoiceFilters(status=status, q=q, overdue=overdue)
    rows, total = paginate(db, invoice_service.query_invoices(filters), params)
    return Page(
        items=invoice_summaries(rows), total=total, page=params.page, page_size=params.page_size
    )


@router.post("/billing/invoices", response_model=InvoiceOut, status_code=status.HTTP_201_CREATED)
def create_invoice(
    body: InvoiceIn, db: DbSession, principal: InvoiceManager, meta: Meta
) -> InvoiceOut:
    invoice = invoice_service.create_draft(
        db, actor=principal.user, data=_invoice_input(body), meta=meta
    )
    return invoice_detail(db, invoice)


@router.get("/billing/invoices/{invoice_id}", response_model=InvoiceOut)
def get_invoice(invoice_id: uuid.UUID, db: DbSession, _: Reader) -> InvoiceOut:
    return invoice_detail(db, invoice_service.get_invoice(db, invoice_id))


@router.put("/billing/invoices/{invoice_id}", response_model=InvoiceOut)
def update_invoice(
    invoice_id: uuid.UUID, body: InvoiceIn, db: DbSession, principal: InvoiceManager, meta: Meta
) -> InvoiceOut:
    invoice = invoice_service.update_draft(
        db, actor=principal.user, invoice_id=invoice_id, data=_invoice_input(body), meta=meta
    )
    return invoice_detail(db, invoice)


@router.delete("/billing/invoices/{invoice_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_invoice(
    invoice_id: uuid.UUID, db: DbSession, principal: InvoiceManager, meta: Meta
) -> None:
    invoice_service.delete_draft(db, actor=principal.user, invoice_id=invoice_id, meta=meta)


@router.post("/billing/invoices/{invoice_id}/issue", response_model=InvoiceOut)
def issue_invoice(
    invoice_id: uuid.UUID,
    body: IssueOptions,
    db: DbSession,
    principal: InvoiceManager,
    sender: Sender,
    meta: Meta,
) -> InvoiceOut:
    invoice = invoice_service.issue(
        db,
        actor=principal.user,
        invoice_id=invoice_id,
        sender=sender,
        meta=meta,
        send_email=body.send_email,
    )
    return invoice_detail(db, invoice)


@router.post(
    "/billing/invoices/{invoice_id}/void",
    response_model=ApprovalPending,
    status_code=status.HTTP_202_ACCEPTED,
)
def request_void(
    invoice_id: uuid.UUID, body: VoidRequest, db: DbSession, principal: InvoiceManager, meta: Meta
) -> ApprovalPending:
    request = invoice_service.request_void(
        db, actor=principal, invoice_id=invoice_id, reason=body.reason, meta=meta
    )
    return _pending(db, request)


@router.get("/billing/invoices/{invoice_id}/pdf", response_class=Response)
def invoice_pdf_download(invoice_id: uuid.UUID, db: DbSession, _: Reader) -> Response:
    invoice = invoice_service.get_invoice(db, invoice_id)
    content = invoice_pdf(get_org(db), invoice, invoice_service.get_lines(db, invoice.id))
    return _pdf(content, f"{invoice.number or 'draft-invoice'}.pdf")


# --- Payments --------------------------------------------------------------------


@router.get("/billing/payments", response_model=Page[PaymentOut])
def list_payments(
    db: DbSession,
    _: Reader,
    params: Pages,
    status: PaymentStatus | None = None,
    method: PaymentMethod | None = None,
    q: str | None = None,
    invoice_id: uuid.UUID | None = None,
    unallocated: bool = False,
) -> Page[PaymentOut]:
    filters = payment_service.PaymentFilters(
        status=status, method=method, q=q, invoice_id=invoice_id, unallocated=unallocated
    )
    rows, total = paginate(db, payment_service.query_payments(filters), params)
    return Page(
        items=payments_out(db, rows), total=total, page=params.page, page_size=params.page_size
    )


@router.post("/billing/payments", response_model=PaymentOut, status_code=status.HTTP_201_CREATED)
def record_payment(body: PaymentIn, db: DbSession, principal: Recorder, meta: Meta) -> PaymentOut:
    payment = payment_service.record_payment(
        db,
        actor=principal.user,
        data=payment_service.PaymentInput(
            method=body.method,
            amount=body.amount,
            received_on=body.received_on,
            payer_name=body.payer_name,
            payer_phone=body.payer_phone,
            external_reference=body.external_reference,
            notes=body.notes,
            allocations=[
                payment_service.AllocationInput(invoice_id=a.invoice_id, amount=a.amount)
                for a in body.allocations
            ],
        ),
        meta=meta,
    )
    return payments_out(db, [payment])[0]


@router.get("/billing/payments/{payment_id}", response_model=PaymentOut)
def get_payment(payment_id: uuid.UUID, db: DbSession, _: Reader) -> PaymentOut:
    return payments_out(db, [payment_service.get_payment(db, payment_id)])[0]


@router.post("/billing/payments/{payment_id}/confirm", response_model=PaymentOut)
def confirm_payment(
    payment_id: uuid.UUID, db: DbSession, principal: Confirmer, sender: Sender, meta: Meta
) -> PaymentOut:
    payment = payment_service.confirm_payment(
        db, actor=principal, payment_id=payment_id, sender=sender, meta=meta
    )
    return payments_out(db, [payment])[0]


@router.post("/billing/payments/{payment_id}/reject", response_model=PaymentOut)
def reject_payment(
    payment_id: uuid.UUID, body: RejectIn, db: DbSession, principal: Confirmer, meta: Meta
) -> PaymentOut:
    payment = payment_service.reject_payment(
        db, actor=principal, payment_id=payment_id, reason=body.reason, meta=meta
    )
    return payments_out(db, [payment])[0]


@router.post("/billing/payments/{payment_id}/allocate", response_model=PaymentOut)
def allocate_credit(
    payment_id: uuid.UUID,
    body: AllocateIn,
    db: DbSession,
    principal: Confirmer,
    sender: Sender,
    meta: Meta,
) -> PaymentOut:
    payment_service.allocate_credit(
        db,
        actor=principal,
        payment_id=payment_id,
        invoice_id=body.invoice_id,
        amount=body.amount,
        meta=meta,
        sender=sender,
    )
    return payments_out(db, [payment_service.get_payment(db, payment_id)])[0]


@router.post(
    "/billing/payments/{payment_id}/reverse",
    response_model=ApprovalPending,
    status_code=status.HTTP_202_ACCEPTED,
)
def request_reversal(
    payment_id: uuid.UUID, body: RejectIn, db: DbSession, principal: Confirmer, meta: Meta
) -> ApprovalPending:
    request = payment_service.request_reversal(
        db, actor=principal, payment_id=payment_id, reason=body.reason, meta=meta
    )
    return _pending(db, request)


@router.get("/billing/payments/{payment_id}/receipt.pdf", response_class=Response)
def receipt_pdf_download(payment_id: uuid.UUID, db: DbSession, _: Reader) -> Response:
    payment = payment_service.get_payment(db, payment_id)
    receipt = payment_service.get_receipt_for_payment(db, payment.id)
    return _pdf(payment_service.render_receipt(db, receipt, payment), f"{receipt.number}.pdf")


# --- Statements ------------------------------------------------------------------


async def _read_upload(file: UploadFile) -> bytes:
    content = await file.read(csv_import.MAX_FILE_BYTES + 1)
    if not content:
        raise BusinessRuleError("The file is empty.")
    return content


@router.post("/billing/statements/preview", response_model=StatementPreviewOut)
async def preview_statement(
    _: Confirmer, file: Annotated[UploadFile, File(description="CSV statement")]
) -> StatementPreviewOut:
    result = reconciliation_service.preview(await _read_upload(file))
    return StatementPreviewOut(
        headers=result.headers,
        sample=result.sample,
        suggested_mapping=result.suggested_mapping,
        row_count=result.row_count,
    )


@router.post(
    "/billing/statements", response_model=StatementImportOut, status_code=status.HTTP_201_CREATED
)
async def import_statement(
    db: DbSession,
    principal: Confirmer,
    meta: Meta,
    file: Annotated[UploadFile, File(description="CSV statement")],
    source: Annotated[StatementSource, Form()],
    mapping: Annotated[str, Form(description='JSON, e.g. {"date": "Date", "amount": "Credit"}')],
) -> StatementImportOut:
    try:
        parsed = json.loads(mapping)
    except json.JSONDecodeError as exc:
        raise BusinessRuleError("The column mapping is not valid JSON.") from exc
    if not isinstance(parsed, dict):
        raise BusinessRuleError("The column mapping must be an object.")
    batch = reconciliation_service.import_statement(
        db,
        actor=principal,
        source=source,
        filename=file.filename or "statement.csv",
        content=await _read_upload(file),
        mapping=parsed,
        meta=meta,
    )
    return imports_out(db, [batch])[0]


@router.get("/billing/statements", response_model=Page[StatementImportOut])
def list_statements(db: DbSession, _: Reader, params: Pages) -> Page[StatementImportOut]:
    rows, total = paginate(db, reconciliation_service.query_imports(), params)
    return Page(
        items=imports_out(db, rows), total=total, page=params.page, page_size=params.page_size
    )


@router.get("/billing/statement-lines", response_model=Page[StatementLineOut])
def list_statement_lines(
    db: DbSession,
    _: Reader,
    params: Pages,
    import_id: uuid.UUID | None = None,
    status: StatementLineStatus | None = None,
) -> Page[StatementLineOut]:
    filters = reconciliation_service.LineFilters(import_id=import_id, status=status)
    rows, total = paginate(db, reconciliation_service.query_lines(filters), params)
    return Page(
        items=lines_out(db, rows), total=total, page=params.page, page_size=params.page_size
    )


@router.post("/billing/statement-lines/{line_id}/create-payment", response_model=PaymentOut)
def create_payment_from_line(
    line_id: uuid.UUID,
    body: CreatePaymentFromLine,
    db: DbSession,
    principal: Confirmer,
    sender: Sender,
    meta: Meta,
) -> PaymentOut:
    payment = reconciliation_service.create_payment_from_line(
        db,
        actor=principal,
        line_id=line_id,
        allocations=[
            payment_service.AllocationInput(invoice_id=a.invoice_id, amount=a.amount)
            for a in body.allocations
        ],
        sender=sender,
        meta=meta,
    )
    return payments_out(db, [payment])[0]


@router.post("/billing/statement-lines/{line_id}/match", response_model=StatementLineOut)
def match_statement_line(
    line_id: uuid.UUID, body: MatchLine, db: DbSession, principal: Confirmer, meta: Meta
) -> StatementLineOut:
    line = reconciliation_service.match_line_to_payment(
        db, actor=principal, line_id=line_id, payment_id=body.payment_id, meta=meta
    )
    return lines_out(db, [line])[0]


@router.post("/billing/statement-lines/{line_id}/ignore", response_model=StatementLineOut)
def ignore_statement_line(
    line_id: uuid.UUID, body: IgnoreLine, db: DbSession, principal: Confirmer, meta: Meta
) -> StatementLineOut:
    line = reconciliation_service.ignore_line(
        db, actor=principal, line_id=line_id, reason=body.reason, meta=meta
    )
    return lines_out(db, [line])[0]


# --- Attention -------------------------------------------------------------------


@router.get("/billing/attention", response_model=BillingAttentionOut)
def billing_attention(db: DbSession, _: Reader) -> BillingAttentionOut:
    return BillingAttentionOut.model_validate(exceptions_service.summary(db).__dict__)
