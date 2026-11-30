"""Test fixtures.

Tests run against a real Postgres database (TEST_DATABASE_URL). The schema is
rebuilt from Alembic migrations once per session, and each test runs inside a
transaction that is rolled back afterwards, so tests never see each other's data.
"""

import os
from collections.abc import Callable, Iterator

import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session

from app.core.config import Environment, Settings, get_settings
from app.core.db import get_db
from app.core.email import MemoryEmailSender, get_email_sender
from app.core.middleware import CSRF_HEADER
from app.main import create_app

API_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture(scope="session")
def settings() -> Settings:
    url = os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://localhost:5432/iia_test")
    return Settings(
        _env_file=None,
        environment=Environment.TEST,
        database_url=url,
        cors_origins=["http://testserver"],
        email_backend="memory",
        web_base_url="http://web.test",
    )


@pytest.fixture(scope="session")
def engine(settings: Settings) -> Iterator[Engine]:
    engine = create_engine(settings.database_url)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))

    cfg = Config(os.path.join(API_ROOT, "alembic.ini"))
    cfg.attributes["database_url"] = settings.database_url
    command.upgrade(cfg, "head")

    yield engine
    engine.dispose()


@pytest.fixture
def db_session(engine: Engine) -> Iterator[Session]:
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(
        bind=connection,
        join_transaction_mode="create_savepoint",
        expire_on_commit=False,
    )
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture
def mailbox() -> MemoryEmailSender:
    return MemoryEmailSender()


@pytest.fixture
def app(settings: Settings, db_session: Session, mailbox: MemoryEmailSender) -> FastAPI:
    application = create_app(settings)

    def _override_db() -> Iterator[Session]:
        # Mirror get_db: a request's changes are kept on success, undone on error.
        nested = db_session.begin_nested()
        try:
            yield db_session
        except Exception:
            if nested.is_active:
                nested.rollback()
            raise
        if nested.is_active:
            nested.commit()

    application.dependency_overrides[get_db] = _override_db
    application.dependency_overrides[get_settings] = lambda: settings
    application.dependency_overrides[get_email_sender] = lambda: mailbox
    return application


ClientFactory = Callable[[], TestClient]


@pytest.fixture
def client_factory(app: FastAPI) -> Iterator[ClientFactory]:
    """Each call returns an independent browser (own cookie jar)."""
    clients: list[TestClient] = []

    def make() -> TestClient:
        c = TestClient(app, raise_server_exceptions=False, headers={CSRF_HEADER: "test"})
        c.__enter__()
        clients.append(c)
        return c

    yield make
    for c in clients:
        c.__exit__(None, None, None)


@pytest.fixture
def client(client_factory: ClientFactory) -> TestClient:
    return client_factory()


pytest_plugins = ["tests.factories"]
