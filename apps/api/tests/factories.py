"""Helpers for creating users and signed-in clients in tests."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

import pyotp
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.config import Settings
from app.core.permissions import SystemRole
from app.core.request_meta import RequestMeta
from app.core.security import SecretBox, hash_password
from app.modules.access.models import RoleGrant
from app.modules.access.service import get_role_by_key
from app.modules.identity.models import User, UserType
from app.modules.identity.service import create_session

DEFAULT_PASSWORD = "Correct-Horse-Battery-9"


@dataclass
class StaffAccount:
    user: User
    totp_secret: str | None
    password: str = DEFAULT_PASSWORD

    def current_code(self, at: datetime | None = None) -> str:
        assert self.totp_secret
        return pyotp.TOTP(self.totp_secret).at(at or utcnow())


MakeStaff = Callable[..., StaffAccount]


@pytest.fixture
def make_staff(db_session: Session, settings: Settings) -> MakeStaff:
    counter = iter(range(1, 10_000))

    def make(
        *roles: SystemRole,
        name: str | None = None,
        email: str | None = None,
        mfa: bool = True,
        password: str | None = DEFAULT_PASSWORD,
        valid_until: datetime | None = None,
    ) -> StaffAccount:
        n = next(counter)
        user = User(
            email=email or f"staff{n}@iia-uganda.org",
            full_name=name or f"Staff Member {n}",
            user_type=UserType.STAFF,
            password_hash=hash_password(password) if password else None,
        )
        secret = None
        if mfa:
            secret = pyotp.random_base32()
            user.mfa_enabled = True
            user.mfa_secret_encrypted = SecretBox(settings.secret_key.get_secret_value()).encrypt(
                secret
            )
        db_session.add(user)
        db_session.flush()
        for role_key in roles:
            db_session.add(
                RoleGrant(
                    user_id=user.id,
                    role_id=get_role_by_key(db_session, role_key).id,
                    valid_from=utcnow() - timedelta(minutes=1),
                    valid_until=valid_until,
                )
            )
        db_session.flush()
        return StaffAccount(user=user, totp_secret=secret)

    return make


SignIn = Callable[[StaffAccount], TestClient]


@pytest.fixture
def sign_in(
    db_session: Session, settings: Settings, client_factory: Callable[[], TestClient]
) -> SignIn:
    """A client with a fully verified session, skipping the login screens."""

    def sign(account: StaffAccount) -> TestClient:
        raw, session = create_session(
            db_session, user=account.user, settings=settings, meta=RequestMeta()
        )
        session.mfa_verified_at = utcnow()
        db_session.flush()
        c = client_factory()
        c.cookies.set(settings.session_cookie_name, raw)
        return c

    return sign
