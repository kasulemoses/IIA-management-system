import json
from datetime import timedelta
from typing import Any

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import travel, utcnow
from app.core.config import Settings
from app.core.email import (
    Attachment,
    DeliveryError,
    EmailMessage,
    FirestoreEmailSender,
    MemoryEmailSender,
    _fs_value,
)
from app.core.permissions import SystemRole
from app.core.sms import MemorySmsSender, normalize_phone
from app.modules.membership.models import Member
from app.modules.messaging import jobs, templates
from app.modules.messaging.delivery import deliver_now
from app.modules.messaging.models import (
    Channel,
    MessageStatus,
    OutboundMessage,
)
from app.modules.messaging.outbox import OutboxEmailSender, enqueue_email, enqueue_sms
from app.modules.portal.models import Notice
from app.modules.settings.service import get_org, local_today
from tests.factories import MakeStaff, SignIn

MSG = "/api/v1/messaging"
M = "/api/v1/members"
E = "/api/v1/events"


def _queued(db: Session, **where: Any) -> list[OutboundMessage]:
    stmt = select(OutboundMessage).order_by(OutboundMessage.created_at)
    for key, value in where.items():
        stmt = stmt.where(getattr(OutboundMessage, key) == value)
    return list(db.scalars(stmt))


# --- Outbox and delivery ---------------------------------------------------------


def test_outbox_queues_then_delivers_with_attachments(
    db_session: Session, settings: Settings
) -> None:
    OutboxEmailSender(db_session).send(
        EmailMessage(
            to="a@example.com",
            subject="Receipt",
            text="Thanks",
            attachments=(Attachment("r.pdf", b"%PDF-1"),),
            category="billing.receipt",
        )
    )
    [row] = _queued(db_session)
    assert row.status == MessageStatus.QUEUED and row.category == "billing.receipt"

    email, sms = MemoryEmailSender(), MemorySmsSender()
    deliver_now(db_session, [row.id], email=email, sms=sms, settings=settings)
    assert row.status == MessageStatus.SENT and row.backend == "memory"
    [sent] = email.outbox
    assert sent.to == "a@example.com"
    assert sent.attachments[0].content == b"%PDF-1"


class _Failing:
    name = "failing"

    def __init__(self, permanent: bool = False) -> None:
        self.permanent = permanent

    def deliver(self, message: EmailMessage) -> str | None:
        raise DeliveryError("provider down", permanent=self.permanent)


def test_failures_are_retried_later_then_given_up(db_session: Session, settings: Settings) -> None:
    row = enqueue_email(db_session, EmailMessage(to="b@example.com", subject="s", text="t"))
    assert row is not None
    sms = MemorySmsSender()
    deliver_now(db_session, [row.id], email=_Failing(), sms=sms, settings=settings)
    assert row.status == MessageStatus.QUEUED
    assert row.attempts == 1 and row.last_error == "provider down"
    assert row.next_attempt_at > utcnow()

    row.attempts = settings.outbox_max_attempts - 1
    deliver_now(db_session, [row.id], email=_Failing(), sms=sms, settings=settings)
    assert row.status == MessageStatus.FAILED


def test_permanent_failure_is_not_retried(db_session: Session, settings: Settings) -> None:
    row = enqueue_email(db_session, EmailMessage(to="c@example.com", subject="s", text="t"))
    assert row is not None
    deliver_now(
        db_session,
        [row.id],
        email=_Failing(permanent=True),
        sms=MemorySmsSender(),
        settings=settings,
    )
    assert row.status == MessageStatus.FAILED and row.attempts == 1


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("0772 123456", "+256772123456"),
        ("256772123456", "+256772123456"),
        ("+256 (772) 123-456", "+256772123456"),
        ("772123456", "+256772123456"),
        ("+254712345678", "+254712345678"),
        ("0772 1234", None),
        ("", None),
        (None, None),
    ],
)
def test_phone_numbers_are_normalised(raw: str | None, expected: str | None) -> None:
    assert normalize_phone(raw) == expected


def test_sms_without_a_usable_number_is_not_queued(db_session: Session) -> None:
    assert enqueue_sms(db_session, "12", "Hello") is None
    row = enqueue_sms(db_session, "0772123456", "Hello")
    assert row is not None and row.channel == Channel.SMS and row.to == "+256772123456"


def test_firestore_document_shape(settings: Settings) -> None:
    assert _fs_value({"to": "x", "a": ["y"]}) == {
        "mapValue": {
            "fields": {
                "to": {"stringValue": "x"},
                "a": {"arrayValue": {"values": [{"stringValue": "y"}]}},
            }
        }
    }

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    account = {
        "client_email": "svc@p.iam.gserviceaccount.com",
        "project_id": "p",
        "private_key": pem,
    }
    s = settings.model_copy(
        update={
            "firebase_service_account_json": type(settings.secret_key)(json.dumps(account)),
            "email_reply_to": "office@iia.test",
        }
    )
    sender = FirestoreEmailSender(s)
    calls: list[tuple[str, bytes]] = []

    def fake_post(url: str, body: bytes, content_type: str, token: str | None = None) -> Any:
        calls.append((url, body))
        if "oauth2" in url:
            return {"access_token": "tok", "expires_in": 3600}
        return {"name": "projects/p/databases/(default)/documents/mail/abc123"}

    sender._post = fake_post  # type: ignore[method-assign]
    ref = sender.deliver(
        EmailMessage(
            to="m@example.com",
            subject="Hi",
            text="Body",
            attachments=(Attachment("a.pdf", b"123"),),
        )
    )
    assert ref == "abc123"
    url, body = calls[-1]
    assert url.endswith("/projects/p/databases/(default)/documents/mail")
    fields = json.loads(body)["fields"]
    assert fields["to"] == {"stringValue": "m@example.com"}
    assert fields["replyTo"] == {"stringValue": "office@iia.test"}
    message = fields["message"]["mapValue"]["fields"]
    assert message["subject"] == {"stringValue": "Hi"}
    attachment = message["attachments"]["arrayValue"]["values"][0]["mapValue"]["fields"]
    assert attachment["encoding"] == {"stringValue": "base64"}

    with pytest.raises(DeliveryError) as too_big:
        sender.deliver(
            EmailMessage(
                to="m@example.com",
                subject="Big",
                text="x",
                attachments=(Attachment("big.pdf", b"0" * 800_000),),
            )
        )
    assert too_big.value.permanent


# --- Message log API -------------------------------------------------------------


def test_message_log_hides_secret_links_and_admin_can_retry(
    sign_in: SignIn, make_staff: MakeStaff, db_session: Session
) -> None:
    admin = sign_in(make_staff(SystemRole.SYSTEM_ADMIN))
    officer = sign_in(make_staff(SystemRole.MEMBERSHIP_OFFICER))
    events = sign_in(make_staff(SystemRole.EVENTS_OFFICER))
    secret = enqueue_email(
        db_session,
        EmailMessage(
            to="s@example.com", subject="Reset", text="https://x/reset?token=abc", sensitive=True
        ),
    )
    plain = enqueue_email(db_session, EmailMessage(to="p@example.com", subject="Hi", text="Hello"))
    assert secret and plain
    plain.status = MessageStatus.FAILED
    db_session.flush()

    assert events.get(f"{MSG}/messages").status_code == 403
    page = officer.get(f"{MSG}/messages").json()
    assert page["total"] == 2
    assert officer.get(f"{MSG}/messages/{secret.id}").json()["body"] is None
    assert officer.get(f"{MSG}/messages/{plain.id}").json()["body"] == "Hello"
    assert officer.get(f"{MSG}/messages", params={"status": "failed"}).json()["total"] == 1

    assert officer.post(f"{MSG}/messages/{plain.id}/retry").status_code == 403
    retried = admin.post(f"{MSG}/messages/{plain.id}/retry")
    assert retried.status_code == 200 and retried.json()["status"] == "queued"
    assert admin.post(f"{MSG}/messages/{plain.id}/cancel").json()["status"] == "cancelled"

    summary = officer.get(f"{MSG}/summary").json()
    assert summary["email_backend"] == "memory" or summary["email_backend"] == "console"


# --- Wording ---------------------------------------------------------------------


def test_wording_can_be_changed_checked_and_reset(sign_in: SignIn, make_staff: MakeStaff) -> None:
    management = sign_in(make_staff(SystemRole.MANAGEMENT))
    officer = sign_in(make_staff(SystemRole.MEMBERSHIP_OFFICER))
    listed = {t["key"]: t for t in management.get(f"{MSG}/templates").json()}
    assert "renewal.before" in listed and not listed["renewal.before"]["customised"]

    body = {
        "subject": "Time to renew, {first_name}",
        "body": "Hi {first_name}. {payment_details}",
        "sms_body": "",
        "enabled": True,
    }
    assert officer.put(f"{MSG}/templates/member.birthday", json=body).status_code == 403
    bad = management.put(f"{MSG}/templates/renewal.before", json={**body, "body": "Hi {name}"})
    assert bad.status_code == 422
    assert "{name}" in bad.json()["error"]["message"]
    bad_braces = management.put(f"{MSG}/templates/renewal.before", json={**body, "body": "Hi {"})
    assert bad_braces.status_code == 422

    saved = management.put(f"{MSG}/templates/renewal.before", json=body).json()
    assert saved["customised"] and saved["sms_body"] is None
    reset = management.delete(f"{MSG}/templates/renewal.before").json()
    assert not reset["customised"] and reset["subject"] == reset["default_subject"]


def test_unknown_placeholders_are_left_visible_not_crashing(db_session: Session) -> None:
    rendered = templates.render(db_session, "member.birthday", {"first_name": "Ann"})
    assert rendered.subject == "Happy birthday, Ann!"
    assert "{org_name}" in rendered.body  # nothing to fill it with in this call


# --- Daily jobs -------------------------------------------------------------------


@pytest.fixture
def office(sign_in: SignIn, make_staff: MakeStaff) -> TestClient:
    return sign_in(make_staff(SystemRole.MEMBERSHIP_OFFICER, SystemRole.FINANCE_OFFICER))


def _member(office: TestClient, last: str, **extra: Any) -> dict[str, Any]:
    r = office.post(M, json={"first_name": "Test", "last_name": last, **extra})
    assert r.status_code == 201, r.text
    data: dict[str, Any] = r.json()
    return data


def test_birthday_greetings_once_a_year(office: TestClient, db_session: Session) -> None:
    today = local_today()
    born = today.replace(year=1990) if not (today.month == 2 and today.day == 29) else today
    _member(office, "Birthday", email="bday@example.com", date_of_birth=born.isoformat())
    _member(office, "Other", email="other@example.com", date_of_birth="1990-01-01")

    assert jobs.send_birthday_greetings(db_session, today=today) >= 1
    sent = _queued(db_session, category="member.birthday")
    assert [m.to for m in sent] == ["bday@example.com"]
    assert sent[0].subject == "Happy birthday, Test!"
    assert jobs.send_birthday_greetings(db_session, today=today) == 0

    get_org(db_session).birthday_greetings = False
    assert jobs.send_birthday_greetings(db_session, today=today.replace(year=today.year + 1)) == 0


@pytest.fixture
def events(sign_in: SignIn, make_staff: MakeStaff) -> TestClient:
    return sign_in(make_staff(SystemRole.EVENTS_OFFICER))


def _event(events: TestClient, starts_in_days: float, price: str = "0") -> dict[str, Any]:
    start = utcnow() + timedelta(days=starts_in_days)
    event: dict[str, Any] = events.post(
        E,
        json={
            "title": "Audit Forum",
            "starts_at": start.isoformat(),
            "ends_at": (start + timedelta(hours=6)).isoformat(),
            "venue_name": "Speke Resort",
        },
    ).json()
    t = events.post(
        f"{E}/{event['id']}/ticket-types",
        json={"name": "Delegate", "audience": "non_member", "price": price},
    )
    assert t.status_code == 201, t.text
    assert events.post(f"{E}/{event['id']}/publish").status_code == 200
    event["ticket"] = t.json()["id"]
    return event


def _register(events: TestClient, event: dict[str, Any], *people: str) -> dict[str, Any]:
    r = events.post(
        f"{E}/{event['id']}/registrations",
        json={
            "booker_name": "Grace Booker",
            "booker_email": "booker@example.com",
            "booker_phone": "0772000111",
            "attendees": [
                {"ticket_type_id": event["ticket"], "full_name": p, "email": f"{p}@example.com"}
                for p in people
            ],
        },
    )
    assert r.status_code == 201, r.text
    data: dict[str, Any] = r.json()
    return data


def test_event_reminders_follow_the_schedule_once(events: TestClient, db_session: Session) -> None:
    get_org(db_session).event_reminder_days = [7, 1]
    event = _event(events, starts_in_days=6.5)
    _register(events, event, "ann", "bob")  # free tickets: confirmed straight away

    assert jobs.send_event_reminders(db_session) == 2
    reminders = _queued(db_session, category="event.reminder", channel="email")
    assert {m.to for m in reminders} == {"ann@example.com", "bob@example.com"}
    assert "Audit Forum" in reminders[0].subject
    assert "/t/" in reminders[0].body
    assert jobs.send_event_reminders(db_session) == 0  # same reminder point: nothing new

    with travel(timedelta(days=6)):
        assert jobs.send_event_reminders(db_session) == 2  # the 1-day reminder


def test_unpaid_registrations_get_payment_reminders_every_few_days(
    events: TestClient, db_session: Session
) -> None:
    get_org(db_session).event_payment_reminder_every_days = 3
    event = _event(events, starts_in_days=30, price="150000")
    registration = _register(events, event, "carl")
    assert registration["status"] == "pending_payment"

    assert jobs.send_payment_reminders(db_session) == 0  # too new
    with travel(timedelta(days=3, hours=1)):
        assert jobs.send_payment_reminders(db_session) == 1
        [reminder] = _queued(db_session, category="event.payment_reminder", channel="email")
        assert reminder.to == "booker@example.com"
        assert "150,000" in reminder.body
        assert _queued(db_session, category="event.payment_reminder", channel="sms")
        assert jobs.send_payment_reminders(db_session) == 0
    with travel(timedelta(days=4)):
        assert jobs.send_payment_reminders(db_session) == 0  # only a day since the last one
    with travel(timedelta(days=6, hours=2)):
        assert jobs.send_payment_reminders(db_session) == 1


def test_run_now_runs_every_job_and_reports(
    sign_in: SignIn, make_staff: MakeStaff, db_session: Session
) -> None:
    admin = sign_in(make_staff(SystemRole.SYSTEM_ADMIN))
    officer = sign_in(make_staff(SystemRole.MEMBERSHIP_OFFICER))
    assert officer.post(f"{MSG}/jobs/run").status_code == 403
    results = admin.post(f"{MSG}/jobs/run").json()
    assert set(results) == {j.key for j in jobs.JOBS}
    listed = officer.get(f"{MSG}/jobs").json()
    assert all(j["last_run_date"] == local_today().isoformat() for j in listed["jobs"])


# --- Announcements ----------------------------------------------------------------


def test_announcement_needs_a_second_person_and_reaches_the_audience(
    sign_in: SignIn, make_staff: MakeStaff, office: TestClient, db_session: Session
) -> None:
    writer = sign_in(make_staff(SystemRole.MEMBERSHIP_OFFICER))
    management = sign_in(make_staff(SystemRole.MANAGEMENT))
    today = local_today()
    for name, email, phone in (
        ("One", "one@example.com", "0772000001"),
        ("Two", "two@example.com", None),
        ("Three", None, "0772000003"),
    ):
        _member(office, name, email=email, phone=phone)
    # Make them all current members (status is derived from the paid-up date).

    for member in db_session.scalars(select(Member)):
        member.paid_through = today + timedelta(days=100)
    db_session.flush()

    draft = {
        "title": "AGM on Friday",
        "body": "The AGM is on Friday at 10am.",
        "sms_body": "IIA Uganda: AGM Friday 10am.",
        "audience": "good_standing",
        "send_email": True,
        "send_sms": True,
        "post_notice": True,
    }
    reach = writer.post(f"{MSG}/announcements/reach", json=draft).json()
    assert reach == {"people": 3, "emails": 2, "phones": 2}

    created = writer.post(f"{MSG}/announcements", json=draft)
    assert created.status_code == 201, created.text
    a = created.json()
    assert a["status"] == "draft"
    submitted = writer.post(f"{MSG}/announcements/{a['id']}/submit").json()
    assert submitted["status"] == "pending_approval"
    assert not _queued(db_session, category="announcement")
    # Can't be edited while waiting.
    assert writer.put(f"{MSG}/announcements/{a['id']}", json=draft).status_code == 409

    approval = submitted["approval_request_id"]
    assert writer.post(f"/api/v1/approvals/{approval}/approve", json={}).status_code == 403
    approved = management.post(f"/api/v1/approvals/{approval}/approve", json={})
    assert approved.status_code == 200, approved.text

    sent = writer.get(f"{MSG}/announcements/{a['id']}").json()
    assert sent["status"] == "sent"
    assert (sent["email_count"], sent["sms_count"]) == (2, 2)
    emails = _queued(db_session, category="announcement", channel="email")
    assert {m.to for m in emails} == {"one@example.com", "two@example.com"}
    assert emails[0].body.startswith("Dear Test,")
    notice = db_session.scalar(select(Notice).where(Notice.title == "AGM on Friday"))
    assert notice is not None and notice.published_at is not None


def test_rejected_announcement_can_be_edited_again(
    sign_in: SignIn, make_staff: MakeStaff, office: TestClient
) -> None:
    writer = sign_in(make_staff(SystemRole.MEMBERSHIP_OFFICER))
    management = sign_in(make_staff(SystemRole.MANAGEMENT))
    _member(office, "Solo", email="solo@example.com")
    draft = {"title": "Hello all", "body": "Text", "audience": "all_members"}
    a = writer.post(f"{MSG}/announcements", json=draft).json()
    submitted = writer.post(f"{MSG}/announcements/{a['id']}/submit").json()
    rejected = management.post(
        f"/api/v1/approvals/{submitted['approval_request_id']}/reject",
        json={"note": "Please add the venue"},
    )
    assert rejected.status_code == 200, rejected.text
    again = writer.get(f"{MSG}/announcements/{a['id']}").json()
    assert again["status"] == "rejected" and again["decision_note"] == "Please add the venue"
    assert writer.put(f"{MSG}/announcements/{a['id']}", json=draft).json()["status"] == "draft"


def test_announcement_rules(sign_in: SignIn, make_staff: MakeStaff) -> None:
    writer = sign_in(make_staff(SystemRole.EVENTS_OFFICER))
    checkin = sign_in(make_staff(SystemRole.CHECKIN_STAFF))
    base = {"title": "Hello", "body": "Text"}
    assert checkin.post(f"{MSG}/announcements", json=base).status_code == 403
    no_channel = {**base, "send_email": False}
    assert writer.post(f"{MSG}/announcements", json=no_channel).status_code == 422
    sms_without_text = {**base, "send_sms": True}
    assert writer.post(f"{MSG}/announcements", json=sms_without_text).status_code == 422
    event_without_event = {**base, "audience": "event_attendees"}
    assert writer.post(f"{MSG}/announcements", json=event_without_event).status_code == 422
    notice_to_lapsed = {**base, "audience": "not_good_standing", "post_notice": True}
    assert writer.post(f"{MSG}/announcements", json=notice_to_lapsed).status_code == 422
    empty = writer.post(f"{MSG}/announcements", json=base).json()
    # Nobody in the audience yet.
    assert writer.post(f"{MSG}/announcements/{empty['id']}/submit").status_code == 422
