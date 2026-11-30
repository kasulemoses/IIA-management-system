from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.core.errors import NotFoundError
from app.core.middleware import REQUEST_ID_HEADER


class Payload(BaseModel):
    amount: int


def _add_probe_routes(app: FastAPI) -> None:
    router = APIRouter(prefix="/probe")

    @router.get("/missing")
    def missing() -> None:
        raise NotFoundError("Member not found", details={"member_id": "abc"})

    @router.get("/boom")
    def boom() -> None:
        raise RuntimeError("secret internals")

    @router.post("/validate")
    def validate(payload: Payload) -> Payload:
        return payload

    app.include_router(router)


def test_app_error_uses_uniform_shape(app: FastAPI, client: TestClient) -> None:
    _add_probe_routes(app)
    response = client.get("/probe/missing")
    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "not_found"
    assert error["message"] == "Member not found"
    assert error["details"] == {"member_id": "abc"}
    assert error["request_id"] == response.headers[REQUEST_ID_HEADER]


def test_unknown_route_returns_not_found_shape(client: TestClient) -> None:
    response = client.get("/api/v1/does-not-exist")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_validation_error_lists_fields(app: FastAPI, client: TestClient) -> None:
    _add_probe_routes(app)
    response = client.post("/probe/validate", json={"amount": "not-a-number"})
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert error["details"][0]["loc"] == ["body", "amount"]


def test_unhandled_error_hides_internals(app: FastAPI, client: TestClient) -> None:
    _add_probe_routes(app)
    response = client.get("/probe/boom")
    assert response.status_code == 500
    error = response.json()["error"]
    assert error["code"] == "internal_error"
    assert "secret" not in error["message"]


def test_request_id_is_echoed_when_safe(client: TestClient) -> None:
    response = client.get("/api/v1/health", headers={REQUEST_ID_HEADER: "abc-123"})
    assert response.headers[REQUEST_ID_HEADER] == "abc-123"


def test_unsafe_request_id_is_replaced(client: TestClient) -> None:
    response = client.get("/api/v1/health", headers={REQUEST_ID_HEADER: "bad id\nx"})
    assert response.headers[REQUEST_ID_HEADER] != "bad id\nx"
    assert len(response.headers[REQUEST_ID_HEADER]) == 32
