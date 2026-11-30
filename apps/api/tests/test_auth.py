from datetime import timedelta

import pyotp
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import clock
from app.core.config import Settings, get_settings
from app.core.email import MemoryEmailSender
from app.core.middleware import CSRF_HEADER
from app.core.permissions import SystemRole
from app.modules.audit.models import AuditEvent
from app.modules.identity.models import UserSession
from tests.conftest import ClientFactory
from tests.factories import DEFAULT_PASSWORD, MakeStaff, SignIn

LOGIN = "/api/v1/auth/login"
ME = "/api/v1/auth/me"


def _login(client: TestClient, email: str, password: str = DEFAULT_PASSWORD) -> Response:
    response: Response = client.post(LOGIN, json={"email": email, "password": password})
    return response


def _token_from(mailbox: MemoryEmailSender) -> str:
    link = next(line for line in mailbox.outbox[-1].text.splitlines() if "token=" in line)
    return link.split("token=", 1)[1]


# --- Login -------------------------------------------------------------------


def test_wrong_password_and_unknown_email_get_the_same_answer(
    client: TestClient, make_staff: MakeStaff
) -> None:
    staff = make_staff()
    wrong = _login(client, staff.user.email, "not-the-password")
    unknown = _login(client, "nobody@iia-uganda.org", "whatever-password")

    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["error"]["message"] == unknown.json()["error"]["message"]
    assert "iia_session" not in client.cookies


def test_account_locks_after_repeated_failures(
    client: TestClient, make_staff: MakeStaff, settings: Settings
) -> None:
    staff = make_staff()
    for _ in range(settings.login_max_failures):
        assert _login(client, staff.user.email, "wrong-password").status_code == 401

    locked = _login(client, staff.user.email)  # correct password, but locked
    assert locked.status_code == 401
    assert "Too many failed attempts" in locked.json()["error"]["message"]

    with clock.travel(timedelta(minutes=settings.login_lockout_minutes + 1)):
        assert _login(client, staff.user.email).status_code == 200


def test_login_failures_are_audited_even_though_the_request_fails(
    client: TestClient, make_staff: MakeStaff, db_session: Session
) -> None:
    staff = make_staff()
    _login(client, staff.user.email, "wrong-password")
    actions = db_session.scalars(
        select(AuditEvent.action).where(AuditEvent.actor_user_id == staff.user.id)
    ).all()
    assert "auth.login_failed" in actions


def test_deactivated_staff_cannot_sign_in(
    client: TestClient, make_staff: MakeStaff, db_session: Session
) -> None:
    staff = make_staff()
    staff.user.is_active = False
    db_session.flush()
    assert _login(client, staff.user.email).status_code == 401


# --- Two-step verification ---------------------------------------------------


def test_login_with_mfa_requires_code_before_any_access(
    client: TestClient, make_staff: MakeStaff
) -> None:
    staff = make_staff(SystemRole.SYSTEM_ADMIN)
    response = _login(client, staff.user.email)
    assert response.status_code == 200
    assert response.json()["session_state"] == "mfa_required"
    assert response.json()["permissions"] == []

    assert client.get("/api/v1/staff/users").status_code == 401

    bad = client.post("/api/v1/auth/mfa/verify", json={"code": "000000"})
    assert bad.status_code == 401

    ok = client.post("/api/v1/auth/mfa/verify", json={"code": staff.current_code()})
    assert ok.status_code == 200
    assert ok.json()["session_state"] == "active"
    assert "staff.users.manage" in ok.json()["permissions"]
    assert client.get("/api/v1/staff/users").status_code == 200


def test_a_code_cannot_be_replayed(client_factory: ClientFactory, make_staff: MakeStaff) -> None:
    staff = make_staff()
    code = staff.current_code()
    first, second = client_factory(), client_factory()

    _login(first, staff.user.email)
    assert first.post("/api/v1/auth/mfa/verify", json={"code": code}).status_code == 200

    _login(second, staff.user.email)
    assert second.post("/api/v1/auth/mfa/verify", json={"code": code}).status_code == 401


def test_staff_without_mfa_must_enrol_first(client: TestClient, make_staff: MakeStaff) -> None:
    staff = make_staff(SystemRole.MEMBERSHIP_OFFICER, mfa=False)
    response = _login(client, staff.user.email)
    assert response.json()["session_state"] == "mfa_setup_required"

    blocked = client.get("/api/v1/approvals")
    assert blocked.status_code == 403

    setup = client.post("/api/v1/auth/mfa/setup").json()
    assert setup["otpauth_uri"].startswith("otpauth://totp/")
    assert setup["qr_svg_data_uri"].startswith("data:image/svg+xml")

    wrong = client.post("/api/v1/auth/mfa/enable", json={"code": "123456"})
    assert wrong.status_code == 422

    code = pyotp.TOTP(setup["secret"]).now()
    enabled = client.post("/api/v1/auth/mfa/enable", json={"code": code})
    assert enabled.status_code == 200
    codes = enabled.json()["recovery_codes"]
    assert len(codes) == 10

    me = client.get(ME).json()
    assert me["session_state"] == "active"
    assert me["user"]["mfa_enabled"] is True
    assert client.get("/api/v1/approvals").status_code == 200


def test_recovery_code_works_exactly_once(
    client_factory: ClientFactory, make_staff: MakeStaff
) -> None:
    staff = make_staff(mfa=False)
    setup_client = client_factory()
    _login(setup_client, staff.user.email)
    secret = setup_client.post("/api/v1/auth/mfa/setup").json()["secret"]
    codes = setup_client.post(
        "/api/v1/auth/mfa/enable", json={"code": pyotp.TOTP(secret).now()}
    ).json()["recovery_codes"]

    first = client_factory()
    _login(first, staff.user.email)
    used = first.post("/api/v1/auth/mfa/verify", json={"code": codes[0].upper()})
    assert used.status_code == 200
    assert used.json()["recovery_codes_left"] == 9

    second = client_factory()
    _login(second, staff.user.email)
    assert second.post("/api/v1/auth/mfa/verify", json={"code": codes[0]}).status_code == 401


def test_staff_mfa_requirement_can_be_switched_off(
    app: FastAPI, client: TestClient, make_staff: MakeStaff, settings: Settings
) -> None:
    staff = make_staff(mfa=False)
    relaxed = settings.model_copy(update={"require_staff_mfa": False})
    app.dependency_overrides[get_settings] = lambda: relaxed
    assert _login(client, staff.user.email).json()["session_state"] == "active"


# --- Sessions ----------------------------------------------------------------


def test_logout_ends_the_session(client: TestClient, make_staff: MakeStaff) -> None:
    staff = make_staff()
    _login(client, staff.user.email)
    client.post("/api/v1/auth/mfa/verify", json={"code": staff.current_code()})
    assert client.get(ME).status_code == 200

    assert client.post("/api/v1/auth/logout").status_code == 204
    assert client.get(ME).status_code == 401


def test_session_cookie_is_http_only_and_lax(client: TestClient, make_staff: MakeStaff) -> None:
    staff = make_staff()
    response = _login(client, staff.user.email)
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=lax" in cookie


def test_idle_session_expires(sign_in: SignIn, make_staff: MakeStaff, settings: Settings) -> None:
    client = sign_in(make_staff())
    assert client.get(ME).status_code == 200
    with clock.travel(timedelta(minutes=settings.session_idle_minutes + 1)):
        assert client.get(ME).status_code == 401


def test_session_token_is_stored_hashed(
    client: TestClient, make_staff: MakeStaff, db_session: Session, settings: Settings
) -> None:
    staff = make_staff()
    _login(client, staff.user.email)
    raw = client.cookies[settings.session_cookie_name]
    stored = db_session.scalars(
        select(UserSession.token_hash).where(UserSession.user_id == staff.user.id)
    ).all()
    assert stored
    assert raw not in stored


def test_state_changing_requests_need_csrf_header(
    client_factory: ClientFactory, make_staff: MakeStaff
) -> None:
    staff = make_staff()
    client = client_factory()
    del client.headers[CSRF_HEADER]
    response = _login(client, staff.user.email)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "csrf_header_missing"
    assert response.headers["x-request-id"]


# --- Passwords ---------------------------------------------------------------


def test_password_reset_flow(
    client: TestClient,
    make_staff: MakeStaff,
    sign_in: SignIn,
    mailbox: MemoryEmailSender,
) -> None:
    staff = make_staff()
    other_device = sign_in(staff)

    accepted = client.post("/api/v1/auth/password/forgot", json={"email": staff.user.email})
    assert accepted.status_code == 202
    assert len(mailbox.outbox) == 1
    assert mailbox.outbox[0].to == staff.user.email
    token = _token_from(mailbox)
    assert "http://web.test/reset-password?token=" in mailbox.outbox[0].text

    new_password = "A-much-better-passphrase-42"
    reset = client.post(
        "/api/v1/auth/password/reset", json={"token": token, "password": new_password}
    )
    assert reset.status_code == 204

    assert other_device.get(ME).status_code == 401  # all sessions ended
    assert _login(client, staff.user.email, new_password).status_code == 200
    reused = client.post(
        "/api/v1/auth/password/reset", json={"token": token, "password": "Another-pass-phrase-7"}
    )
    assert reused.status_code == 400
    assert reused.json()["error"]["code"] == "invalid_token"


def test_forgot_password_does_not_reveal_unknown_emails(
    client: TestClient, mailbox: MemoryEmailSender
) -> None:
    response = client.post("/api/v1/auth/password/forgot", json={"email": "ghost@iia-uganda.org"})
    assert response.status_code == 202
    assert mailbox.outbox == []


def test_reset_token_expires(
    client: TestClient, make_staff: MakeStaff, mailbox: MemoryEmailSender, settings: Settings
) -> None:
    staff = make_staff()
    client.post("/api/v1/auth/password/forgot", json={"email": staff.user.email})
    token = _token_from(mailbox)
    with clock.travel(timedelta(minutes=settings.password_reset_token_minutes + 1)):
        response = client.post(
            "/api/v1/auth/password/reset",
            json={"token": token, "password": "A-much-better-passphrase-42"},
        )
    assert response.status_code == 400


def test_weak_passwords_are_rejected(sign_in: SignIn, make_staff: MakeStaff) -> None:
    staff = make_staff(email="naswiba@iia-uganda.org")
    client = sign_in(staff)
    for weak in ["short", "password1234", "naswiba-is-great-2026"]:
        response = client.post(
            "/api/v1/auth/password/change",
            json={"current_password": DEFAULT_PASSWORD, "new_password": weak},
        )
        assert response.status_code == 422, weak
        assert response.json()["error"]["code"] == "weak_password"
        assert response.json()["error"]["details"]["problems"]


def test_change_password_signs_out_other_devices(sign_in: SignIn, make_staff: MakeStaff) -> None:
    staff = make_staff()
    this_device, other_device = sign_in(staff), sign_in(staff)
    response = this_device.post(
        "/api/v1/auth/password/change",
        json={"current_password": DEFAULT_PASSWORD, "new_password": "Brand-new-passphrase-11"},
    )
    assert response.status_code == 204
    assert this_device.get(ME).status_code == 200
    assert other_device.get(ME).status_code == 401
