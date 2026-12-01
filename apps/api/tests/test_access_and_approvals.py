from datetime import timedelta

from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core import clock
from app.core.clock import utcnow
from app.core.permissions import SystemRole
from app.modules.access.models import RoleGrant
from app.modules.audit.models import AuditEvent
from tests.factories import MakeStaff, SignIn

ME = "/api/v1/auth/me"


def _grants_url(user_id: object) -> str:
    return f"/api/v1/staff/users/{user_id}/grants"


# --- Direct grants & delegation ----------------------------------------------


def test_admin_grants_a_role_that_needs_no_approval(sign_in: SignIn, make_staff: MakeStaff) -> None:
    admin = sign_in(make_staff(SystemRole.SYSTEM_ADMIN))
    officer = make_staff()

    response = admin.post(_grants_url(officer.user.id), json={"role_key": "events_officer"})
    assert response.status_code == 201
    grant = response.json()["grant"]
    assert grant["role"]["key"] == "events_officer"
    assert grant["status"] == "active"

    perms = sign_in(officer).get(ME).json()["permissions"]
    assert "events.manage" in perms


def test_delegated_access_ends_automatically(sign_in: SignIn, make_staff: MakeStaff) -> None:
    admin = sign_in(make_staff(SystemRole.SYSTEM_ADMIN))
    stand_in = make_staff(SystemRole.CHECKIN_STAFF)
    until = (utcnow() + timedelta(days=3)).isoformat()

    response = admin.post(
        _grants_url(stand_in.user.id),
        json={"role_key": "membership_officer", "valid_until": until, "reason": "Leave cover"},
    )
    assert response.status_code == 201

    stand_in_client = sign_in(stand_in)
    assert "applications.review" in stand_in_client.get(ME).json()["permissions"]

    with clock.travel(timedelta(days=3, minutes=1)):
        later = sign_in(stand_in)  # fresh session (old one would idle out)
        perms = later.get(ME).json()["permissions"]
        assert "applications.review" not in perms
        assert "checkin.scan" in perms  # permanent role unaffected
        grants = sign_in(make_staff(SystemRole.SYSTEM_ADMIN)).get(_grants_url(stand_in.user.id))
        statuses = {g["role"]["key"]: g["status"] for g in grants.json()}
        assert statuses["membership_officer"] == "expired"


def test_delegation_end_must_be_in_the_future(sign_in: SignIn, make_staff: MakeStaff) -> None:
    admin = sign_in(make_staff(SystemRole.SYSTEM_ADMIN))
    target = make_staff()
    past = (utcnow() - timedelta(hours=1)).isoformat()
    response = admin.post(
        _grants_url(target.user.id), json={"role_key": "events_officer", "valid_until": past}
    )
    assert response.status_code == 422


def test_cannot_change_own_roles(sign_in: SignIn, make_staff: MakeStaff) -> None:
    admin = make_staff(SystemRole.SYSTEM_ADMIN)
    response = sign_in(admin).post(_grants_url(admin.user.id), json={"role_key": "events_officer"})
    assert response.status_code == 403


def test_duplicate_grant_is_a_conflict(sign_in: SignIn, make_staff: MakeStaff) -> None:
    admin = sign_in(make_staff(SystemRole.SYSTEM_ADMIN))
    target = make_staff(SystemRole.EVENTS_OFFICER)
    response = admin.post(_grants_url(target.user.id), json={"role_key": "events_officer"})
    assert response.status_code == 409


def test_staff_without_permission_cannot_grant(sign_in: SignIn, make_staff: MakeStaff) -> None:
    officer = sign_in(make_staff(SystemRole.EVENTS_OFFICER))
    target = make_staff()
    response = officer.post(_grants_url(target.user.id), json={"role_key": "events_officer"})
    assert response.status_code == 403
    assert response.json()["error"]["details"]["missing"] == ["access.grants.manage"]


def test_revoking_a_role_removes_its_permissions(
    sign_in: SignIn, make_staff: MakeStaff, db_session: Session
) -> None:
    admin = sign_in(make_staff(SystemRole.SYSTEM_ADMIN))
    officer = make_staff(SystemRole.EVENTS_OFFICER)
    grant_id = db_session.scalar(select(RoleGrant.id).where(RoleGrant.user_id == officer.user.id))

    response = admin.post(f"/api/v1/access/grants/{grant_id}/revoke", json={"reason": "Moved"})
    assert response.status_code == 200
    assert response.json()["status"] == "revoked"
    assert sign_in(officer).get(ME).json()["permissions"] == []


def test_last_permanent_admin_cannot_be_removed(
    sign_in: SignIn, make_staff: MakeStaff, db_session: Session
) -> None:
    admin = make_staff(SystemRole.SYSTEM_ADMIN)
    manager = sign_in(make_staff(SystemRole.MANAGEMENT))
    grant_id = db_session.scalar(select(RoleGrant.id).where(RoleGrant.user_id == admin.user.id))

    response = manager.post(f"/api/v1/access/grants/{grant_id}/revoke", json={})
    assert response.status_code == 422
    assert "administrator must remain" in response.json()["error"]["message"]


def test_roles_endpoint_lists_system_roles_with_permissions(
    sign_in: SignIn, make_staff: MakeStaff
) -> None:
    roles = sign_in(make_staff(SystemRole.MANAGEMENT)).get("/api/v1/access/roles").json()
    by_key = {r["key"]: r for r in roles}
    assert by_key["finance_officer"]["requires_approval"] is True
    assert "billing.payments.confirm" in by_key["finance_officer"]["permissions"]
    assert by_key["checkin_staff"]["permissions"] == ["checkin.scan"]


# --- Maker-checker -----------------------------------------------------------


def test_sensitive_role_needs_a_second_person(sign_in: SignIn, make_staff: MakeStaff) -> None:
    maker = sign_in(make_staff(SystemRole.SYSTEM_ADMIN, name="Maker"))
    checker = sign_in(make_staff(SystemRole.MANAGEMENT, name="Checker"))
    finance = make_staff(name="Finance Person")

    response = maker.post(_grants_url(finance.user.id), json={"role_key": "finance_officer"})
    assert response.status_code == 202
    approval = response.json()["approval"]
    assert approval["status"] == "pending"
    assert approval["target_user"]["full_name"] == "Finance Person"
    assert "billing.read" not in sign_in(finance).get(ME).json()["permissions"]

    own = maker.post(f"/api/v1/approvals/{approval['id']}/approve", json={})
    assert own.status_code == 403

    approved = checker.post(f"/api/v1/approvals/{approval['id']}/approve", json={"note": "OK"})
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    assert approved.json()["decided_by"]["full_name"] == "Checker"
    assert approved.json()["result"]["grant_id"]

    assert "billing.payments.confirm" in sign_in(finance).get(ME).json()["permissions"]

    again = checker.post(f"/api/v1/approvals/{approval['id']}/approve", json={})
    assert again.status_code == 409


def test_target_cannot_approve_their_own_promotion(sign_in: SignIn, make_staff: MakeStaff) -> None:
    maker = sign_in(make_staff(SystemRole.SYSTEM_ADMIN))
    target = make_staff(SystemRole.MANAGEMENT)
    approval = maker.post(_grants_url(target.user.id), json={"role_key": "finance_officer"}).json()[
        "approval"
    ]
    response = sign_in(target).post(f"/api/v1/approvals/{approval['id']}/approve", json={})
    assert response.status_code == 403


def test_duplicate_pending_request_is_rejected(sign_in: SignIn, make_staff: MakeStaff) -> None:
    maker = sign_in(make_staff(SystemRole.SYSTEM_ADMIN))
    target = make_staff()
    assert (
        maker.post(_grants_url(target.user.id), json={"role_key": "finance_officer"}).status_code
        == 202
    )
    assert (
        maker.post(_grants_url(target.user.id), json={"role_key": "finance_officer"}).status_code
        == 409
    )


def test_reject_needs_a_reason_and_changes_nothing(sign_in: SignIn, make_staff: MakeStaff) -> None:
    maker = sign_in(make_staff(SystemRole.SYSTEM_ADMIN))
    checker = sign_in(make_staff(SystemRole.MANAGEMENT))
    target = make_staff()
    approval_id = maker.post(_grants_url(target.user.id), json={"role_key": "system_admin"}).json()[
        "approval"
    ]["id"]

    assert checker.post(f"/api/v1/approvals/{approval_id}/reject", json={}).status_code == 422
    rejected = checker.post(
        f"/api/v1/approvals/{approval_id}/reject", json={"note": "Not justified"}
    )
    assert rejected.json()["status"] == "rejected"
    assert sign_in(target).get(ME).json()["permissions"] == []


def test_only_the_requester_can_cancel(sign_in: SignIn, make_staff: MakeStaff) -> None:
    maker = sign_in(make_staff(SystemRole.SYSTEM_ADMIN))
    other = sign_in(make_staff(SystemRole.MANAGEMENT))
    target = make_staff()
    approval_id = maker.post(
        _grants_url(target.user.id), json={"role_key": "finance_officer"}
    ).json()["approval"]["id"]

    assert other.post(f"/api/v1/approvals/{approval_id}/cancel").status_code == 403
    cancelled = maker.post(f"/api/v1/approvals/{approval_id}/cancel")
    assert cancelled.json()["status"] == "cancelled"


def test_failed_execution_leaves_request_pending(
    sign_in: SignIn, make_staff: MakeStaff, db_session: Session
) -> None:
    maker = sign_in(make_staff(SystemRole.SYSTEM_ADMIN))
    checker = sign_in(make_staff(SystemRole.MANAGEMENT))
    target = make_staff()
    approval_id = maker.post(
        _grants_url(target.user.id), json={"role_key": "finance_officer"}
    ).json()["approval"]["id"]

    target.user.is_active = False  # deactivated before the checker gets to it
    db_session.flush()

    response = checker.post(f"/api/v1/approvals/{approval_id}/approve", json={})
    assert response.status_code == 422
    assert checker.get(f"/api/v1/approvals/{approval_id}").json()["status"] == "pending"


def test_approval_inbox_filters_by_status(sign_in: SignIn, make_staff: MakeStaff) -> None:
    maker = sign_in(make_staff(SystemRole.SYSTEM_ADMIN))
    checker = sign_in(make_staff(SystemRole.MANAGEMENT))
    maker.post(_grants_url(make_staff().user.id), json={"role_key": "finance_officer"})

    pending = checker.get("/api/v1/approvals", params={"status": "pending"}).json()
    assert pending["total"] == 1
    assert pending["items"][0]["action"] == "access.grant_role"
    assert checker.get("/api/v1/approvals", params={"status": "approved"}).json()["total"] == 0


def test_staff_without_approvals_read_only_see_their_own(
    sign_in: SignIn, make_staff: MakeStaff
) -> None:
    maker = sign_in(make_staff(SystemRole.SYSTEM_ADMIN))
    maker.post(_grants_url(make_staff().user.id), json={"role_key": "finance_officer"})
    checkin = sign_in(make_staff(SystemRole.CHECKIN_STAFF))
    assert checkin.get("/api/v1/approvals").json()["total"] == 0


# --- Audit log ---------------------------------------------------------------


def test_actions_are_audited_with_actor_and_request_id(
    sign_in: SignIn, make_staff: MakeStaff
) -> None:
    admin = sign_in(make_staff(SystemRole.SYSTEM_ADMIN, name="Bridgette"))
    target = make_staff()
    response = admin.post(_grants_url(target.user.id), json={"role_key": "events_officer"})

    events = admin.get(
        "/api/v1/audit-events", params={"entity_type": "user", "entity_id": str(target.user.id)}
    ).json()["items"]
    granted = next(e for e in events if e["action"] == "access.role_granted")
    assert granted["actor_label"] == admin.get(ME).json()["user"]["email"]
    assert granted["changes"]["role"] == "events_officer"
    assert granted["request_id"] == response.headers["x-request-id"]


def test_audit_action_prefix_filter(sign_in: SignIn, make_staff: MakeStaff) -> None:
    admin = sign_in(make_staff(SystemRole.SYSTEM_ADMIN))
    admin.post(_grants_url(make_staff().user.id), json={"role_key": "events_officer"})
    items = admin.get("/api/v1/audit-events", params={"action": "access."}).json()["items"]
    assert items
    assert all(e["action"].startswith("access.") for e in items)


def test_audit_log_requires_permission(sign_in: SignIn, make_staff: MakeStaff) -> None:
    officer = sign_in(make_staff(SystemRole.EVENTS_OFFICER))
    assert officer.get("/api/v1/audit-events").status_code == 403


def test_audit_log_is_append_only(db_session: Session, make_staff: MakeStaff) -> None:
    make_staff()
    db_session.add(AuditEvent(actor_label="t", action="test.event", summary="x"))
    db_session.flush()
    for statement in ("UPDATE audit_events SET summary = 'changed'", "DELETE FROM audit_events"):
        nested = db_session.begin_nested()
        try:
            db_session.execute(text(statement))
            raise AssertionError(f"{statement} should have been blocked")
        except DBAPIError as exc:
            assert "append-only" in str(exc)
        finally:
            nested.rollback()


def test_delegation_summary_uses_kampala_time(sign_in: SignIn, make_staff: MakeStaff) -> None:
    admin = sign_in(make_staff(SystemRole.SYSTEM_ADMIN))
    target = make_staff()
    admin.post(
        _grants_url(target.user.id),
        json={"role_key": "events_officer", "valid_until": "2099-12-07T17:00:00+03:00"},
    )
    events = admin.get("/api/v1/audit-events", params={"action": "access.role_granted"}).json()
    summary = events["items"][0]["summary"]
    assert summary.endswith("until 07 Dec 2099 17:00 EAT"), summary


def test_approvers_lists_people_who_can_decide(sign_in: SignIn, make_staff: MakeStaff) -> None:
    admin = make_staff(SystemRole.SYSTEM_ADMIN, name="Ada Admin")
    make_staff(SystemRole.MEMBERSHIP_OFFICER, name="Mo Member")
    make_staff(SystemRole.MANAGEMENT, name="Pending Person", password=None)  # invite not accepted
    client = sign_in(admin)
    body = client.get("/api/v1/access/approvers").json()
    assert body == {"count": 1, "names": ["Ada Admin"]}
    make_staff(SystemRole.MANAGEMENT, name="Bea Board")
    assert client.get("/api/v1/access/approvers").json()["count"] == 2
