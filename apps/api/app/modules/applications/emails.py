"""Application emails. Moved to editable templates in the notifications phase."""

from urllib.parse import quote

from app.core.config import Settings
from app.core.email import EmailMessage
from app.modules.applications.models import Application


def _url(settings: Settings, path: str) -> str:
    return f"{settings.web_base_url.rstrip('/')}{path}"


def resume_link(settings: Settings, token: str) -> str:
    return _url(settings, f"/apply/resume?token={quote(token)}")


def started(app: Application, token: str, settings: Settings) -> EmailMessage:
    return EmailMessage(
        category="application.link",
        sensitive=True,
        to=app.email,
        subject=f"Your IIA Uganda membership application {app.reference}",
        text=(
            f"Hello {app.first_name},\n\n"
            "Thank you for starting your membership application. You can stop at any time "
            "and come back to it with this link:\n\n"
            f"{resume_link(settings, token)}\n\n"
            "Keep the link private: anyone who has it can open your application.\n\n"
            "IIA Uganda"
        ),
    )


def resume(app: Application, token: str, settings: Settings) -> EmailMessage:
    return EmailMessage(
        category="application.link",
        sensitive=True,
        to=app.email,
        subject=f"Continue your application {app.reference}",
        text=(
            f"Hello {app.first_name},\n\n"
            "Here is a new link to continue your IIA Uganda membership application. "
            "Earlier links no longer work.\n\n"
            f"{resume_link(settings, token)}\n\n"
            "If you did not ask for this, you can ignore this email.\n\n"
            "IIA Uganda"
        ),
    )


def submitted(app: Application, invoice_number: str | None, settings: Settings) -> EmailMessage:
    fee = (
        f"Invoice {invoice_number} for the application fee has been sent to you in a separate email. "
        "Your application is reviewed once it is paid.\n\n"
        if invoice_number
        else ""
    )
    return EmailMessage(
        category="application.submitted",
        to=app.email,
        subject=f"Application {app.reference} received",
        text=(
            f"Hello {app.first_name},\n\n"
            "We have received your membership application. We aim to decide within 7 days.\n\n"
            f"{fee}"
            "IIA Uganda"
        ),
    )


def to_staff(app: Application, to: str, settings: Settings, *, resubmitted: bool) -> EmailMessage:
    what = "corrected and resubmitted" if resubmitted else "submitted"
    return EmailMessage(
        category="application.staff_alert",
        to=to,
        subject=f"Membership application {app.reference} {what}",
        text=(
            f"{app.first_name} {app.last_name} ({app.email}) {what} a membership application.\n\n"
            f"Review it: {_url(settings, f'/staff/applications/{app.id}')}\n"
        ),
    )


def returned(app: Application, token: str, settings: Settings) -> EmailMessage:
    return EmailMessage(
        category="application.returned",
        sensitive=True,
        to=app.email,
        subject=f"Please update your application {app.reference}",
        text=(
            f"Hello {app.first_name},\n\n"
            "We need a few changes before we can review your application:\n\n"
            f"{app.return_message}\n\n"
            "Open your application here, make the changes and submit it again:\n"
            f"{resume_link(settings, token)}\n\n"
            "IIA Uganda"
        ),
    )


def approved(app: Application, settings: Settings) -> EmailMessage:
    return EmailMessage(
        category="application.approved",
        to=app.email,
        subject="Welcome to IIA Uganda: your application is approved",
        text=(
            f"Hello {app.first_name},\n\n"
            f"Your membership application {app.reference} has been approved. Welcome!\n\n"
            "You will receive two more emails: your first membership subscription invoice, "
            "and a link to activate your member portal account. Your membership number is "
            "issued by IIA Global and will appear in the portal once we receive it.\n\n"
            f"Member portal: {_url(settings, '/portal')}\n\n"
            "IIA Uganda"
        ),
    )


def rejected(app: Application, settings: Settings) -> EmailMessage:
    del settings
    return EmailMessage(
        category="application.rejected",
        to=app.email,
        subject=f"Your application {app.reference}",
        text=(
            f"Hello {app.first_name},\n\n"
            "Thank you for applying to IIA Uganda. We are unable to approve your application "
            "at this time.\n\n"
            f"Reason: {app.decision_note}\n\n"
            "If you have questions, please reply to this email or contact the secretariat.\n\n"
            "IIA Uganda"
        ),
    )
