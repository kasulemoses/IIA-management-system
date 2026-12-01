"""Operational commands.

    python -m app.cli create-admin --email admin@example.org --name "Full Name"
    python -m app.cli invite-link --email admin@example.org

Creates the first system administrator (who also gets the Management role) and
prints a one-time link to set a password. Use it once per environment; after
that, administrators invite staff from the web app.
"""

import argparse
import sys
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.db import get_sessionmaker
from app.core.email import EmailSender, get_email_sender
from app.core.permissions import SystemRole
from app.core.request_meta import RequestMeta
from app.modules.access.service import bootstrap_grant
from app.modules.audit import service as audit
from app.modules.identity import emails
from app.modules.identity.models import TokenPurpose, User, UserType
from app.modules.identity.service import issue_token
from app.modules.renewals import service as renewals


class SetupError(Exception):
    pass


def create_admin(
    db: Session, *, email: str, name: str, settings: Settings, sender: EmailSender
) -> str:
    """Create the first administrator; returns their set-password link."""
    if db.scalar(select(User.id).where(User.email == email)) is not None:
        raise SetupError(f"An account with {email} already exists.")
    user = User(email=email, full_name=name, user_type=UserType.STAFF)
    db.add(user)
    db.flush()
    audit.record(
        db,
        action="staff.invited",
        summary=f"Created administrator {name} ({email}) during initial setup",
        actor_label="system:cli",
        entity_type="user",
        entity_id=user.id,
    )
    bootstrap_grant(db, user=user, role_key=SystemRole.SYSTEM_ADMIN)
    bootstrap_grant(db, user=user, role_key=SystemRole.MANAGEMENT)
    token = issue_token(
        db,
        user=user,
        purpose=TokenPurpose.INVITE,
        ttl=timedelta(hours=settings.invite_token_hours),
    )
    sender.send(emails.staff_invitation(user, token, settings, invited_by="System setup"))
    return emails.invitation_link(settings, token)


def new_invite_link(db: Session, *, email: str, settings: Settings) -> str:
    """Issue a fresh set-password link for a staff member who hasn't set one yet.

    Any earlier link for that person stops working.
    """
    user = db.scalar(select(User).where(User.email == email))
    if user is None or not user.is_staff:
        raise SetupError(f"No staff account for {email}.")
    if user.has_password:
        raise SetupError(
            f"{email} has already set a password. Use 'Forgot your password?' on the sign-in page."
        )
    token = issue_token(
        db,
        user=user,
        purpose=TokenPurpose.INVITE,
        ttl=timedelta(hours=settings.invite_token_hours),
    )
    audit.record(
        db,
        action="staff.invitation_resent",
        summary=f"New set-password link issued for {user.full_name} from the command line",
        actor_label="system:cli",
        entity_type="user",
        entity_id=user.id,
    )
    return emails.invitation_link(settings, token)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    admin = sub.add_parser(
        "create-admin", aliases=["create_admin"], help="Create the first system administrator"
    )
    admin.add_argument("--email", required=True)
    admin.add_argument("--name", required=True)
    invite = sub.add_parser(
        "invite-link",
        aliases=["invite_link"],
        help="Issue a new set-password link for a staff member (old links stop working)",
    )
    invite.add_argument("--email", required=True)
    reminders = sub.add_parser(
        "renewal-reminders",
        aliases=["renewal_reminders"],
        help="Email the renewal reminders due today (safe to run more than once a day)",
    )
    reminders.add_argument("--dry-run", action="store_true", help="List them without sending")
    args = parser.parse_args(argv)

    if args.command in {"create-admin", "create_admin"}:
        settings = get_settings()
        email, name = args.email.strip(), args.name.strip()
        try:
            with get_sessionmaker()() as db, db.begin():
                link = create_admin(
                    db, email=email, name=name, settings=settings, sender=get_email_sender()
                )
        except SetupError as exc:
            print(exc, file=sys.stderr)
            return 1
        print(f"Administrator {name} <{email}> created.")
        print(f"Set-password link (valid {settings.invite_token_hours} hours):\n{link}")
        return 0
    if args.command in {"invite-link", "invite_link"}:
        settings = get_settings()
        try:
            with get_sessionmaker()() as db, db.begin():
                link = new_invite_link(db, email=args.email.strip(), settings=settings)
        except SetupError as exc:
            print(exc, file=sys.stderr)
            return 1
        print(f"New set-password link (valid {settings.invite_token_hours} hours):\n{link}")
        return 0
    if args.command in {"renewal-reminders", "renewal_reminders"}:
        settings = get_settings()
        with get_sessionmaker()() as db, db.begin():
            due = renewals.send_reminders(
                db,
                settings=settings,
                sender=get_email_sender(),
                meta=RequestMeta(),
                dry_run=args.dry_run,
            )
        verb = "Would send" if args.dry_run else "Sent"
        print(f"{verb} {len(due)} renewal reminder(s).")
        for r in due:
            print(f"  {r.member.full_name} <{r.member.email}>: {renewals.describe(r)}")
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
