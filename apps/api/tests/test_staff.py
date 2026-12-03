import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.cli import SetupError, create_admin, new_invite_link
from app.core.config import Settings
from app.core.email import MemoryEmailSender
from app.core.permissions import SystemRole
from app.modules.access.service import current_roles
from app.modules.identity.models import User
from tests.conftest import ClientFactory
from tests.factories import MakeStaff, SignIn

STAFF = "/api/v1/staff/users"


def _token(mailbox: MemoryEmailSender) -> str:
    line = next(x for x in mailbox.outbox[-1].text.splitlines() if "token=" in x)
    return line.split("token=", 1)[1]


def test_invite_accept_and_sign_in(
    sign_in: SignIn,
    make_staff: MakeStaff,
    client_factory: ClientFactory,
    mailbox: MemoryEmailSender,
) -> None:
    admin = sign_in(make_staff(SystemRole.SYSTEM_ADMIN))
    response = admin.post(
        STAFF,
        json={
            "email": "enock@iia-uganda.org",
            "full_name": "Enock Segayi",
            "roles": ["membership_officer"],
        },
    )
    assert response.status_code == 201
    body = response.json()
    assert body["user"]["invitation_pending"] is True
    assert body["user"]["roles"] == [{"key": "membership_officer", "name": "Membership officer"}]
    assert body["role_changes"][0]["grant"]["status"] == "active"
    assert mailbox.outbox[-1].to == "enock@iia-uganda.org"
    assert "http://web.test/accept-invite?token=" in mailbox.outbox[-1].text

    new_client = client_factory()
    accept = new_client.post(
        "/api/v1/auth/invitations/accept",
        json={"token": _token(mailbox), "password": "Membership-desk-passphrase-1"},
    )
    assert accept.status_code == 204

    login = new_client.post(
        "/api/v1/auth/login",
        json={"email": "ENOCK@iia-uganda.org", "password": "Membership-desk-passphrase-1"},
    )
    assert login.status_code == 200  # email match is case-insensitive
    assert login.json()["session_state"] == "mfa_setup_required"


def test_inviting_with_a_sensitive_role_creates_an_approval(
    sign_in: SignIn, make_staff: MakeStaff
) -> None:
    admin = sign_in(make_staff(SystemRole.SYSTEM_ADMIN))
    body = admin.post(
        STAFF,
        json={
            "email": "naswiba@iia-uganda.org",
            "full_name": "Naswiba Nakiyemba",
            "roles": ["finance_officer", "events_officer"],
        },
    ).json()
    finance, events = body["role_changes"]
    assert finance["approval"]["status"] == "pending"
    assert events["grant"]["role"]["key"] == "events_officer"
    assert [r["key"] for r in body["user"]["roles"]] == ["events_officer"]


def test_duplicate_email_is_rejected(sign_in: SignIn, make_staff: MakeStaff) -> None:
    existing = make_staff()
    admin = sign_in(make_staff(SystemRole.SYSTEM_ADMIN))
    response = admin.post(
        STAFF, json={"email": existing.user.email.upper(), "full_name": "Someone Else"}
    )
    assert response.status_code == 409


def test_staff_list_requires_permission_and_searches(
    sign_in: SignIn, make_staff: MakeStaff
) -> None:
    make_staff(name="Sulaiman Nsubuga")
    officer = sign_in(make_staff(SystemRole.CHECKIN_STAFF))
    assert officer.get(STAFF).status_code == 403

    admin = sign_in(make_staff(SystemRole.SYSTEM_ADMIN))
    found = admin.get(STAFF, params={"q": "sulaiman"}).json()
    assert found["total"] == 1
    assert found["items"][0]["full_name"] == "Sulaiman Nsubuga"


def test_deactivation_signs_the_person_out(sign_in: SignIn, make_staff: MakeStaff) -> None:
    admin = sign_in(make_staff(SystemRole.SYSTEM_ADMIN))
    leaver = make_staff(SystemRole.EVENTS_OFFICER)
    leaver_client = sign_in(leaver)
    assert leaver_client.get("/api/v1/auth/me").status_code == 200

    response = admin.patch(f"{STAFF}/{leaver.user.id}", json={"is_active": False})
    assert response.status_code == 200
    assert response.json()["is_active"] is False
    assert leaver_client.get("/api/v1/auth/me").status_code == 401


def test_cannot_deactivate_yourself(sign_in: SignIn, make_staff: MakeStaff) -> None:
    admin = make_staff(SystemRole.SYSTEM_ADMIN)
    response = sign_in(admin).patch(f"{STAFF}/{admin.user.id}", json={"is_active": False})
    assert response.status_code == 403


def test_reset_mfa_forces_re_enrolment(sign_in: SignIn, make_staff: MakeStaff) -> None:
    admin = sign_in(make_staff(SystemRole.SYSTEM_ADMIN))
    staff = make_staff(SystemRole.EVENTS_OFFICER)
    assert admin.post(f"{STAFF}/{staff.user.id}/mfa/reset").status_code == 204
    assert admin.get(f"{STAFF}/{staff.user.id}").json()["mfa_enabled"] is False
    assert sign_in(staff).get("/api/v1/auth/me").json()["session_state"] == "mfa_setup_required"


def test_resend_invitation_invalidates_the_old_link(
    sign_in: SignIn,
    make_staff: MakeStaff,
    client_factory: ClientFactory,
    mailbox: MemoryEmailSender,
) -> None:
    admin = sign_in(make_staff(SystemRole.SYSTEM_ADMIN))
    user_id = admin.post(
        STAFF, json={"email": "sn@iia-uganda.org", "full_name": "S Nsubuga"}
    ).json()["user"]["id"]
    old_token = _token(mailbox)
    assert admin.post(f"{STAFF}/{user_id}/invitation").status_code == 204
    new_token = _token(mailbox)

    c = client_factory()
    password = "Strong-passphrase-for-sn-9"
    old = c.post("/api/v1/auth/invitations/accept", json={"token": old_token, "password": password})
    assert old.status_code == 400
    new = c.post("/api/v1/auth/invitations/accept", json={"token": new_token, "password": password})
    assert new.status_code == 204


def test_cli_creates_first_admin_with_admin_and_management_roles(
    db_session: Session, settings: Settings
) -> None:
    outbox = MemoryEmailSender()
    link = create_admin(
        db_session, email="bn@iia-uganda.org", name="Bridgette", settings=settings, sender=outbox
    )
    assert link.startswith("http://web.test/accept-invite?token=")
    assert outbox.outbox[0].to == "bn@iia-uganda.org"

    user = db_session.scalar(select(User).where(User.email == "bn@iia-uganda.org"))
    assert user is not None
    assert {r.key for r in current_roles(db_session, user.id)} == {"system_admin", "management"}


def test_cli_refuses_duplicate_admin(db_session: Session, settings: Settings) -> None:
    kwargs = {"email": "bn@iia-uganda.org", "name": "B", "settings": settings}
    create_admin(db_session, sender=MemoryEmailSender(), **kwargs)  # type: ignore[arg-type]
    with pytest.raises(SetupError):
        create_admin(db_session, sender=MemoryEmailSender(), **kwargs)  # type: ignore[arg-type]


def test_cli_new_invite_link_replaces_the_old_one(
    db_session: Session, settings: Settings, client_factory: ClientFactory
) -> None:
    old = create_admin(
        db_session,
        email="bn@iia-uganda.org",
        name="B",
        settings=settings,
        sender=MemoryEmailSender(),
    )
    new = new_invite_link(db_session, email="BN@iia-uganda.org", settings=settings)
    assert new != old
    c = client_factory()
    password = "Fresh-admin-passphrase-42"
    for link, expected in ((old, 400), (new, 204)):
        token = link.split("token=", 1)[1]
        response = c.post(
            "/api/v1/auth/invitations/accept", json={"token": token, "password": password}
        )
        assert response.status_code == expected
    with pytest.raises(SetupError, match="already set a password"):
        new_invite_link(db_session, email="bn@iia-uganda.org", settings=settings)


def test_admin_unlocks_a_locked_account_and_sends_a_reset_link(
    sign_in: SignIn,
    make_staff: MakeStaff,
    client_factory: ClientFactory,
    mailbox: MemoryEmailSender,
    settings: Settings,
) -> None:
    admin = sign_in(make_staff(SystemRole.SYSTEM_ADMIN))
    staff = make_staff(SystemRole.EVENTS_OFFICER)
    c = client_factory()
    for _ in range(settings.login_max_failures):
        c.post(
            "/api/v1/auth/login", json={"email": staff.user.email, "password": "wrong-password-1"}
        )
    assert admin.get(f"{STAFF}/{staff.user.id}").json()["locked_until"] is not None

    assert admin.post(f"{STAFF}/{staff.user.id}/password-reset").status_code == 204
    assert admin.get(f"{STAFF}/{staff.user.id}").json()["locked_until"] is None
    assert mailbox.outbox[-1].to == staff.user.email
    token = _token(mailbox)

    # The old password works again straight away, and the emailed link sets a new one.
    login = c.post(
        "/api/v1/auth/login", json={"email": staff.user.email, "password": staff.password}
    )
    assert login.status_code == 200
    new_password = "Another-strong-passphrase-7"
    reset = c.post("/api/v1/auth/password/reset", json={"token": token, "password": new_password})
    assert reset.status_code == 204


def test_reset_link_is_refused_before_the_invitation_is_accepted(
    sign_in: SignIn, make_staff: MakeStaff
) -> None:
    admin = sign_in(make_staff(SystemRole.SYSTEM_ADMIN))
    invited = make_staff(SystemRole.EVENTS_OFFICER, password=None)
    assert admin.post(f"{STAFF}/{invited.user.id}/password-reset").status_code == 422


def test_only_managers_can_send_reset_links(sign_in: SignIn, make_staff: MakeStaff) -> None:
    officer = sign_in(make_staff(SystemRole.EVENTS_OFFICER))
    other = make_staff(SystemRole.EVENTS_OFFICER)
    assert officer.post(f"{STAFF}/{other.user.id}/password-reset").status_code == 403
