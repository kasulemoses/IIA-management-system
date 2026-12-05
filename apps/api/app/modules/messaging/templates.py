"""Editable wording for reminders and greetings.

Each message has built-in wording here. Staff can change it on the Messages
page; the change is stored in `message_templates` and "Reset" deletes it again.
Wording uses {placeholders}; only the ones listed for a message are allowed, so a
typo is caught when saving rather than when the message goes out.

Security emails (sign-in links, password resets) and receipts are not editable.
"""

import string
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import BusinessRuleError, NotFoundError
from app.modules.messaging.models import MessageTemplate

ORG = {"org_name": "The organisation's short name, e.g. IIA Uganda"}


@dataclass(frozen=True)
class TemplateDefinition:
    key: str
    name: str
    description: str
    subject: str
    body: str
    sms_body: str | None
    placeholders: dict[str, str] = field(default_factory=dict)


_RENEWAL_FIELDS = {
    **ORG,
    "first_name": "Member's first name",
    "full_name": "Member's full name",
    "paid_through": "Date the membership is paid up to",
    "membership_year": "The membership year to renew for, e.g. 2027/28",
    "grace_ends": "Last day in good standing after expiry",
    "payment_details": "The invoice balance, or how to renew, plus payment instructions",
    "portal_link": "Link to the member portal",
}

_EVENT_FIELDS = {
    **ORG,
    "first_name": "Attendee's first name",
    "event_title": "Event name",
    "event_dates": "Event dates",
    "venue": "Venue, or 'online'",
    "ticket_link": "Link to the attendee's ticket",
}

_PAYMENT_FIELDS = {
    **ORG,
    "first_name": "First name of the person who registered",
    "event_title": "Event name",
    "event_dates": "Event dates",
    "reference": "Registration reference",
    "amount_due": "Amount still to pay",
    "payment_details": "Invoice number and payment instructions",
}

DEFINITIONS: dict[str, TemplateDefinition] = {
    d.key: d
    for d in (
        TemplateDefinition(
            key="renewal.before",
            name="Renewal reminder (before expiry)",
            description="Sent on the reminder days before a membership's paid-up date.",
            subject="Your {org_name} membership is due for renewal on {paid_through}",
            body=(
                "Hello {first_name},\n\n"
                "Your membership is paid up to {paid_through}. Please renew for "
                "{membership_year} to stay in good standing.\n\n"
                "{payment_details}\n\n"
                "Member portal: {portal_link}\n\n"
                "{org_name}"
            ),
            sms_body=(
                "{org_name}: your membership is due for renewal on {paid_through}. "
                "Renew at {portal_link}"
            ),
            placeholders=_RENEWAL_FIELDS,
        ),
        TemplateDefinition(
            key="renewal.due_today",
            name="Renewal reminder (expiry day)",
            description="Sent on the day a membership's paid-up date is reached.",
            subject="Your {org_name} membership expires today",
            body=(
                "Hello {first_name},\n\n"
                "Your membership year ends today. Renew for {membership_year} to keep your "
                "member benefits, including member prices at events.\n\n"
                "{payment_details}\n\n"
                "Member portal: {portal_link}\n\n"
                "{org_name}"
            ),
            sms_body=(
                "{org_name}: your membership expires today. Renew at {portal_link} to stay "
                "in good standing."
            ),
            placeholders=_RENEWAL_FIELDS,
        ),
        TemplateDefinition(
            key="renewal.after",
            name="Renewal reminder (after expiry)",
            description="Sent on the reminder days after a membership has expired.",
            subject="Your {org_name} membership has expired",
            body=(
                "Hello {first_name},\n\n"
                "Your membership expired on {paid_through}. You stay in good standing until "
                "{grace_ends}; after that you are no longer in good standing and pay "
                "non-member prices.\n\n"
                "{payment_details}\n\n"
                "Member portal: {portal_link}\n\n"
                "{org_name}"
            ),
            sms_body=(
                "{org_name}: your membership expired on {paid_through}. Renew by "
                "{grace_ends} to stay in good standing: {portal_link}"
            ),
            placeholders=_RENEWAL_FIELDS,
        ),
        TemplateDefinition(
            key="event.reminder",
            name="Event reminder",
            description="Sent to confirmed attendees on the event reminder days before an event.",
            subject="Reminder: {event_title}, {event_dates}",
            body=(
                "Hello {first_name},\n\n"
                "This is a reminder that {event_title} takes place {event_dates}, {venue}.\n\n"
                "Your ticket (show the QR code at check-in): {ticket_link}\n\n"
                "We look forward to seeing you.\n\n"
                "{org_name}"
            ),
            sms_body=(
                "{org_name}: reminder, {event_title} is on {event_dates}, {venue}. "
                "Ticket: {ticket_link}"
            ),
            placeholders=_EVENT_FIELDS,
        ),
        TemplateDefinition(
            key="event.payment_reminder",
            name="Event payment reminder",
            description=(
                "Sent to people whose event registration is unpaid, every few days until "
                "they pay or the event starts."
            ),
            subject="Payment due for {event_title} ({reference})",
            body=(
                "Hello {first_name},\n\n"
                "Your registration {reference} for {event_title} ({event_dates}) is waiting "
                "for payment of {amount_due}. Your tickets are sent as soon as the payment "
                "is confirmed.\n\n"
                "{payment_details}\n\n"
                "{org_name}"
            ),
            sms_body=(
                "{org_name}: {amount_due} is due for {event_title} (ref {reference}). "
                "Tickets are sent once payment is confirmed."
            ),
            placeholders=_PAYMENT_FIELDS,
        ),
        TemplateDefinition(
            key="member.birthday",
            name="Birthday greeting",
            description="Sent to members on their birthday (needs a date of birth on record).",
            subject="Happy birthday, {first_name}!",
            body=(
                "Dear {first_name},\n\n"
                "Everyone at {org_name} wishes you a very happy birthday and a wonderful "
                "year ahead.\n\n"
                "Warm regards,\n{org_name}"
            ),
            sms_body=None,
            placeholders={**ORG, "first_name": "Member's first name", "full_name": "Full name"},
        ),
        TemplateDefinition(
            key="event.certificate",
            name="Attendance certificate",
            description=(
                "Sent with the certificate PDF after an event to attendees who were checked in "
                "and have paid."
            ),
            subject="Your certificate of attendance: {event_title}",
            body=(
                "Hello {first_name},\n\n"
                "Thank you for attending {event_title} ({event_dates}). Your certificate of "
                "attendance is attached ({cpd_hours}).\n\n"
                "Anyone can check that it is genuine by scanning its QR code or visiting:\n"
                "{verify_link}\n\n"
                "{org_name}"
            ),
            sms_body=None,
            placeholders={
                **ORG,
                "first_name": "Attendee's first name",
                "event_title": "Event name",
                "event_dates": "Event dates",
                "cpd_hours": "CPD hours awarded, e.g. '8 CPD hours'",
                "verify_link": "Link to check the certificate",
            },
        ),
        TemplateDefinition(
            key="cpd.behind",
            name="CPD reminder",
            description=(
                "Sent once a year, from the CPD reminder month, to members in good standing "
                "who have fewer CPD hours than the yearly target."
            ),
            subject="Your CPD hours for {year}",
            body=(
                "Dear {first_name},\n\n"
                "Our records show {hours} CPD hours for {year}, against the target of "
                "{target} hours. You need {remaining} more hours before the end of the year.\n\n"
                "IIA Uganda events count automatically. You can add other learning, such as "
                "courses and webinars, with a certificate or other evidence in the member "
                "portal: {portal_link}\n\n"
                "{org_name}"
            ),
            sms_body=None,
            placeholders={
                **ORG,
                "first_name": "Member's first name",
                "year": "The CPD year, e.g. 2026",
                "hours": "Approved CPD hours so far this year",
                "target": "Yearly target",
                "remaining": "Hours still needed",
                "portal_link": "Link to the member portal's CPD page",
            },
        ),
    )
}


@dataclass(frozen=True)
class Rendered:
    subject: str
    body: str
    sms: str | None
    enabled: bool


class _Missing(dict[str, str]):
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def _fields(text: str) -> set[str]:
    try:
        parsed = list(string.Formatter().parse(text))
    except ValueError as exc:
        raise BusinessRuleError(
            f"Check the curly brackets: {exc}. Use {{{{ and }}}} for a literal bracket."
        ) from exc
    names: set[str] = set()
    for _, name, spec, conversion in parsed:
        if name is None:
            continue
        if not name.isidentifier() or spec or conversion:
            raise BusinessRuleError(f"{{{name}}} is not a valid placeholder.")
        names.add(name)
    return names


def check_placeholders(definition: TemplateDefinition, *texts: str | None) -> None:
    for text in texts:
        if not text:
            continue
        unknown = _fields(text) - definition.placeholders.keys()
        if unknown:
            listed = ", ".join("{" + n + "}" for n in sorted(unknown))
            raise BusinessRuleError(f"Unknown placeholder {listed} in {definition.name}.")


def get_definition(key: str) -> TemplateDefinition:
    definition = DEFINITIONS.get(key)
    if definition is None:
        raise NotFoundError("No such message.")
    return definition


def render(db: Session, key: str, values: dict[str, str]) -> Rendered:
    definition = get_definition(key)
    custom = db.get(MessageTemplate, key)
    subject = custom.subject if custom else definition.subject
    body = custom.body if custom else definition.body
    sms = custom.sms_body if custom else definition.sms_body
    data = _Missing(values)
    return Rendered(
        subject=subject.format_map(data).replace("\n", " ").strip(),
        body=body.format_map(data),
        sms=sms.format_map(data).strip() if sms else None,
        enabled=custom.enabled if custom else True,
    )


def list_templates(db: Session) -> list[tuple[TemplateDefinition, MessageTemplate | None]]:
    custom = {t.key: t for t in db.scalars(select(MessageTemplate))}
    return [(d, custom.get(d.key)) for d in DEFINITIONS.values()]
