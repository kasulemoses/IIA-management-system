"""Account emails. Moved to editable templates in the notifications phase."""

from urllib.parse import quote

from app.core.config import Settings
from app.core.email import EmailMessage
from app.modules.identity.models import User


def _link(settings: Settings, path: str, token: str) -> str:
    return f"{settings.web_base_url.rstrip('/')}{path}?token={quote(token)}"


def invitation_link(settings: Settings, token: str) -> str:
    return _link(settings, "/accept-invite", token)


def staff_invitation(
    user: User, token: str, settings: Settings, *, invited_by: str
) -> EmailMessage:
    link = invitation_link(settings, token)
    return EmailMessage(
        category="staff.invitation",
        sensitive=True,
        to=user.email,
        subject="You have been invited to the IIA Uganda staff portal",
        text=(
            f"Hello {user.full_name},\n\n"
            f"{invited_by} has created a staff account for you on the IIA Uganda "
            "management system.\n\n"
            f"Set your password here (the link expires in {settings.invite_token_hours} hours):\n"
            f"{link}\n\n"
            "You will then be asked to set up two-step verification with an authenticator app.\n\n"
            "If you were not expecting this, you can ignore this email.\n\n"
            "IIA Uganda"
        ),
    )


def password_reset(user: User, token: str, settings: Settings) -> EmailMessage:
    link = _link(settings, "/reset-password", token)
    return EmailMessage(
        category="auth.password_reset",
        sensitive=True,
        to=user.email,
        subject="Reset your IIA Uganda password",
        text=(
            f"Hello {user.full_name},\n\n"
            "We received a request to reset your password. Use this link within "
            f"{settings.password_reset_token_minutes} minutes:\n{link}\n\n"
            "If you did not ask for this, ignore this email; your password will not change.\n\n"
            "IIA Uganda"
        ),
    )
