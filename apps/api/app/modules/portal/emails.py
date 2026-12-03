"""Member portal emails. Moved to editable templates in the notifications phase."""

from urllib.parse import quote

from app.core.config import Settings
from app.core.email import EmailMessage
from app.modules.membership.models import Member


def _url(settings: Settings, path: str) -> str:
    return f"{settings.web_base_url.rstrip('/')}{path}"


def activation(member: Member, email: str, token: str, settings: Settings) -> EmailMessage:
    link = _url(settings, f"/activate?token={quote(token)}")
    return EmailMessage(
        category="portal.activation",
        sensitive=True,
        to=email,
        subject="Activate your IIA Uganda member portal account",
        text=(
            f"Hello {member.first_name},\n\n"
            "Use the link below to choose a password for the IIA Uganda member portal. "
            "There you can see your membership status, invoices and receipts, event "
            "tickets and notices, and contact the secretariat.\n\n"
            f"{link}\n\n"
            f"The link expires in {settings.invite_token_hours} hours. "
            "If you did not ask for this, you can ignore this email.\n\n"
            "IIA Uganda"
        ),
    )


def already_active(member: Member, email: str, settings: Settings) -> EmailMessage:
    return EmailMessage(
        category="portal.account",
        to=email,
        subject="Your IIA Uganda member portal account",
        text=(
            f"Hello {member.first_name},\n\n"
            "Someone asked to activate a member portal account for this email address, "
            "but your account is already active. Sign in here:\n"
            f"{_url(settings, '/login')}\n\n"
            "If you have forgotten your password, use “Forgot your password?” on that page.\n\n"
            "IIA Uganda"
        ),
    )


def profile_change_decided(
    member: Member, email: str, *, approved: bool, note: str | None, settings: Settings
) -> EmailMessage:
    outcome = "approved and your record is updated" if approved else "not approved"
    reason = f"\n\nNote from the secretariat: {note}" if note else ""
    return EmailMessage(
        category="portal.profile_change",
        to=email,
        subject=f"Your profile change was {'approved' if approved else 'not approved'}",
        text=(
            f"Hello {member.first_name},\n\n"
            f"Your request to change your details was {outcome}.{reason}\n\n"
            f"See your profile: {_url(settings, '/portal/profile')}\n\n"
            "IIA Uganda"
        ),
    )


def profile_change_submitted(member: Member, to: str, settings: Settings) -> EmailMessage:
    return EmailMessage(
        category="portal.profile_change",
        to=to,
        subject=f"Profile change to review: {member.full_name}",
        text=(
            f"{member.full_name} asked to change their member details.\n\n"
            f"Review it: {_url(settings, '/staff/members/changes')}\n"
        ),
    )


def support_to_staff(
    *,
    reference: str,
    subject: str,
    member: Member,
    body: str,
    to: str,
    settings: Settings,
    new: bool,
    request_id: str,
) -> EmailMessage:
    what = "New support request" if new else "Member replied"
    return EmailMessage(
        category="support.staff_alert",
        to=to,
        subject=f"[{reference}] {what}: {subject}",
        text=(
            f"{what} from {member.full_name}.\n\n"
            f"{body}\n\n"
            f"Answer it: {_url(settings, f'/staff/support/{request_id}')}\n"
        ),
    )


def support_reply(
    *,
    reference: str,
    subject: str,
    member: Member,
    email: str,
    body: str,
    settings: Settings,
    request_id: str,
) -> EmailMessage:
    return EmailMessage(
        category="support.reply",
        to=email,
        subject=f"[{reference}] Reply from IIA Uganda: {subject}",
        text=(
            f"Hello {member.first_name},\n\n"
            "The secretariat has replied to your support request:\n\n"
            f"{body}\n\n"
            f"Reply or close the request in the portal: "
            f"{_url(settings, f'/portal/support/{request_id}')}\n\n"
            "IIA Uganda"
        ),
    )
