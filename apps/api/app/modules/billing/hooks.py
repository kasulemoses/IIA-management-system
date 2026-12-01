"""Let other modules react to invoice status changes without billing knowing them.

Membership uses this: when a subscription invoice becomes paid the member's
period is marked paid; if the payment is reversed or the invoice voided, it is
undone. Listeners run in the same transaction as the change.

``sender`` is passed when the change happens in a request that can send email
(confirming a payment), so a listener can email the customer (event tickets).
"""

from collections.abc import Callable

from sqlalchemy.orm import Session

from app.core.email import EmailSender
from app.modules.billing.models import Invoice

InvoiceListener = Callable[[Session, Invoice, EmailSender | None], None]

_listeners: list[InvoiceListener] = []


def on_invoice_status_change(listener: InvoiceListener) -> InvoiceListener:
    if listener not in _listeners:
        _listeners.append(listener)
    return listener


def notify(db: Session, invoice: Invoice, sender: EmailSender | None = None) -> None:
    for listener in _listeners:
        listener(db, invoice, sender)
