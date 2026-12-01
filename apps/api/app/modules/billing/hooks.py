"""Let other modules react to invoice status changes without billing knowing them.

Membership uses this: when a subscription invoice becomes paid the member's
period is marked paid; if the payment is reversed or the invoice voided, it is
undone. Listeners run in the same transaction as the change.
"""

from collections.abc import Callable

from sqlalchemy.orm import Session

from app.modules.billing.models import Invoice

InvoiceListener = Callable[[Session, Invoice], None]

_listeners: list[InvoiceListener] = []


def on_invoice_status_change(listener: InvoiceListener) -> InvoiceListener:
    if listener not in _listeners:
        _listeners.append(listener)
    return listener


def notify(db: Session, invoice: Invoice) -> None:
    for listener in _listeners:
        listener(db, invoice)
