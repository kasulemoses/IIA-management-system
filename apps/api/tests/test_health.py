from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app import __version__


def test_liveness(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": __version__, "environment": "test"}


def test_readiness_checks_database(client: TestClient) -> None:
    response = client.get("/api/v1/health/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


def test_baseline_extensions_installed(db_session: Session) -> None:
    installed = set(db_session.scalars(text("SELECT extname FROM pg_extension")))
    assert {"citext", "pg_trgm"} <= installed
