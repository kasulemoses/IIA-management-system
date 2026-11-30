"""Fee catalog and membership categories.

Anything that sets or changes a price (new item, price change, new category
with fees) is a maker-checker request: it takes effect only when a second
person approves it.
"""

import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import BusinessRuleError, ConflictError, NotFoundError
from app.core.request_meta import RequestMeta
from app.modules.approvals import service as approvals
from app.modules.approvals.models import ApprovalRequest
from app.modules.audit import service as audit
from app.modules.billing.models import CatalogItem, ItemKind
from app.modules.billing.money import format_amount, q
from app.modules.identity.principal import Principal
from app.modules.membership.models import MembershipCategory

CATALOG_CHANGE = "billing.catalog_change"


# --- Queries -----------------------------------------------------------------


def list_items(db: Session, *, include_inactive: bool = True) -> list[CatalogItem]:
    stmt = select(CatalogItem).order_by(CatalogItem.kind, CatalogItem.name)
    if not include_inactive:
        stmt = stmt.where(CatalogItem.is_active.is_(True))
    return list(db.scalars(stmt))


def get_item(db: Session, item_id: uuid.UUID) -> CatalogItem:
    item = db.get(CatalogItem, item_id)
    if item is None:
        raise NotFoundError("Catalog item not found.")
    return item


def list_categories(db: Session) -> list[MembershipCategory]:
    return list(
        db.scalars(
            select(MembershipCategory).order_by(
                MembershipCategory.sort_order, MembershipCategory.name
            )
        )
    )


def get_category(db: Session, category_id: uuid.UUID) -> MembershipCategory:
    category = db.get(MembershipCategory, category_id)
    if category is None:
        raise NotFoundError("Membership category not found.")
    return category


def _pending_change_exists(db: Session, key: str, value: str) -> bool:
    return (
        db.scalar(
            select(ApprovalRequest.id).where(
                ApprovalRequest.status == "pending",
                ApprovalRequest.action == CATALOG_CHANGE,
                ApprovalRequest.payload[key].astext == value,
            )
        )
        is not None
    )


# --- Requests (maker) ----------------------------------------------------------


def request_new_item(
    db: Session, *, actor: Principal, data: dict[str, Any], meta: RequestMeta, note: str | None
) -> ApprovalRequest:
    code = str(data["code"]).strip().upper()
    if db.scalar(select(CatalogItem.id).where(CatalogItem.code == code)) is not None:
        raise ConflictError(f"An item with code {code} already exists.")
    if _pending_change_exists(db, "code", code):
        raise ConflictError(f"A request to create {code} is already waiting for approval.")
    ItemKind(data["kind"])  # validate
    price = q(data["unit_price"])
    payload = {
        "op": "create_item",
        "code": code,
        "name": data["name"],
        "description": data.get("description") or "",
        "kind": data["kind"],
        "unit_price": str(price),
        "tax_rate": str(q(data.get("tax_rate") or 0)),
        "allow_custom_amount": bool(data.get("allow_custom_amount")),
        "revenue_account": data.get("revenue_account"),
    }
    return approvals.create_request(
        db,
        action=CATALOG_CHANGE,
        summary=f"Add fee item {code} - {data['name']} at {format_amount(price)}",
        payload=payload,
        requested_by=actor.user,
        meta=meta,
        entity_type="catalog_item",
        note=note,
    )


def request_price_change(
    db: Session,
    *,
    actor: Principal,
    item_id: uuid.UUID,
    new_price: Decimal,
    meta: RequestMeta,
    note: str | None,
) -> ApprovalRequest:
    item = get_item(db, item_id)
    price = q(new_price)
    if price == item.unit_price:
        raise BusinessRuleError("The new price is the same as the current price.")
    if _pending_change_exists(db, "item_id", str(item.id)):
        raise ConflictError("A price change for this item is already waiting for approval.")
    return approvals.create_request(
        db,
        action=CATALOG_CHANGE,
        summary=(
            f"Change {item.name} from {format_amount(item.unit_price, item.currency)} "
            f"to {format_amount(price, item.currency)}"
        ),
        payload={
            "op": "update_price",
            "item_id": str(item.id),
            "old_price": str(item.unit_price),
            "new_price": str(price),
        },
        requested_by=actor.user,
        meta=meta,
        entity_type="catalog_item",
        entity_id=str(item.id),
        note=note,
    )


def request_new_category(
    db: Session, *, actor: Principal, data: dict[str, Any], meta: RequestMeta, note: str | None
) -> ApprovalRequest:
    code = str(data["code"]).strip().upper()
    if db.scalar(select(MembershipCategory.id).where(MembershipCategory.code == code)):
        raise ConflictError(f"A category with code {code} already exists.")
    if _pending_change_exists(db, "category_code", code):
        raise ConflictError(f"A request to create category {code} is already waiting.")
    fees = {k: str(q(data[k])) for k in ("joining_fee", "annual_fee", "reactivation_fee")}
    return approvals.create_request(
        db,
        action=CATALOG_CHANGE,
        summary=(
            f"Add membership category {data['name']}: joining {format_amount(Decimal(fees['joining_fee']))}, "
            f"annual {format_amount(Decimal(fees['annual_fee']))}"
        ),
        payload={
            "op": "create_category",
            "category_code": code,
            "name": data["name"],
            "description": data.get("description") or "",
            "requirements": data.get("requirements") or "",
            **fees,
        },
        requested_by=actor.user,
        meta=meta,
        entity_type="membership_category",
        note=note,
    )


# --- Direct edits (no price involved) ------------------------------------------


def update_item_details(
    db: Session, *, actor: Principal, item_id: uuid.UUID, changes: dict[str, Any], meta: RequestMeta
) -> CatalogItem:
    item = get_item(db, item_id)
    before = {k: getattr(item, k) for k in changes}
    for key, value in changes.items():
        setattr(item, key, value)
    diff = audit.diff(before, changes)
    if diff:
        audit.record(
            db,
            action="billing.item_updated",
            summary=f"Updated fee item {item.code}",
            actor=actor.user,
            meta=meta,
            entity_type="catalog_item",
            entity_id=item.id,
            changes={k: {"from": str(v["from"]), "to": str(v["to"])} for k, v in diff.items()},
        )
    return item


def update_category_details(
    db: Session,
    *,
    actor: Principal,
    category_id: uuid.UUID,
    changes: dict[str, Any],
    meta: RequestMeta,
) -> MembershipCategory:
    category = get_category(db, category_id)
    before = {k: getattr(category, k) for k in changes}
    for key, value in changes.items():
        setattr(category, key, value)
    diff = audit.diff(before, changes)
    if diff:
        audit.record(
            db,
            action="membership.category_updated",
            summary=f"Updated membership category {category.name}",
            actor=actor.user,
            meta=meta,
            entity_type="membership_category",
            entity_id=category.id,
            changes=diff,
        )
    return category


# --- Approval handler (checker) ------------------------------------------------


def _create_item(
    db: Session, *, code: str, name: str, kind: str, price: str, **extra: Any
) -> CatalogItem:
    item = CatalogItem(
        code=code,
        name=name,
        kind=kind,
        unit_price=Decimal(price),
        description=extra.get("description", ""),
        tax_rate=Decimal(extra.get("tax_rate", "0")),
        allow_custom_amount=extra.get("allow_custom_amount", False),
        revenue_account=extra.get("revenue_account"),
    )
    db.add(item)
    db.flush()
    return item


def _execute(
    db: Session, request: ApprovalRequest, decider: Principal, meta: RequestMeta
) -> dict[str, Any]:
    p = request.payload
    op = p["op"]
    if op == "create_item":
        if db.scalar(select(CatalogItem.id).where(CatalogItem.code == p["code"])):
            raise ConflictError(f"An item with code {p['code']} already exists.")
        item = _create_item(
            db,
            code=p["code"],
            name=p["name"],
            kind=p["kind"],
            price=p["unit_price"],
            description=p["description"],
            tax_rate=p["tax_rate"],
            allow_custom_amount=p["allow_custom_amount"],
            revenue_account=p.get("revenue_account"),
        )
        audit.record(
            db,
            action="billing.item_created",
            summary=f"Fee item {item.code} created at {format_amount(item.unit_price)}",
            actor=decider.user,
            meta=meta,
            entity_type="catalog_item",
            entity_id=item.id,
            changes={"approval_request_id": str(request.id)},
        )
        return {"item_id": str(item.id)}

    if op == "update_price":
        existing = db.scalar(
            select(CatalogItem).where(CatalogItem.id == uuid.UUID(p["item_id"])).with_for_update()
        )
        if existing is None:
            raise NotFoundError("Catalog item no longer exists.")
        if str(existing.unit_price) != p["old_price"]:
            raise ConflictError(
                "The price changed since this request was made. Ask for a new request."
            )
        existing.unit_price = Decimal(p["new_price"])
        audit.record(
            db,
            action="billing.price_changed",
            summary=(
                f"{existing.name} price changed from {format_amount(Decimal(p['old_price']))} "
                f"to {format_amount(existing.unit_price)}"
            ),
            actor=decider.user,
            meta=meta,
            entity_type="catalog_item",
            entity_id=existing.id,
            changes={
                "unit_price": {"from": p["old_price"], "to": p["new_price"]},
                "approval_request_id": str(request.id),
            },
        )
        return {"item_id": str(existing.id)}

    if op == "create_category":
        code = p["category_code"]
        if db.scalar(select(MembershipCategory.id).where(MembershipCategory.code == code)):
            raise ConflictError(f"A category with code {code} already exists.")
        name = p["name"]
        joining = _create_item(
            db,
            code=f"{code}-JOINING",
            name=f"Joining fee ({name})",
            kind=ItemKind.MEMBERSHIP_JOINING,
            price=p["joining_fee"],
        )
        annual = _create_item(
            db,
            code=f"{code}-ANNUAL",
            name=f"Annual subscription ({name})",
            kind=ItemKind.MEMBERSHIP_SUBSCRIPTION,
            price=p["annual_fee"],
        )
        reactivation = _create_item(
            db,
            code=f"{code}-REACTIVATION",
            name=f"Reactivation fee ({name})",
            kind=ItemKind.MEMBERSHIP_REACTIVATION,
            price=p["reactivation_fee"],
        )
        category = MembershipCategory(
            code=code,
            name=name,
            description=p["description"],
            requirements=p["requirements"],
            joining_fee_item_id=joining.id,
            annual_fee_item_id=annual.id,
            reactivation_fee_item_id=reactivation.id,
        )
        db.add(category)
        db.flush()
        audit.record(
            db,
            action="membership.category_created",
            summary=f"Membership category {name} created",
            actor=decider.user,
            meta=meta,
            entity_type="membership_category",
            entity_id=category.id,
            changes={"approval_request_id": str(request.id)},
        )
        return {"category_id": str(category.id)}

    raise BusinessRuleError(f"Unknown catalog change {op!r}.")


approvals.register_handler(CATALOG_CHANGE, _execute)
