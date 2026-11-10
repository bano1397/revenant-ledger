"""App wiring: lifespan recovery, size-limit middleware, route inventory.

Validates: Requirements 1.9, 2.13, 5.5, 9.13
"""

import pytest
from fastapi.testclient import TestClient
from starlette.routing import Mount

from app import dependencies
from app.config import BODY_SLACK_BYTES, MAX_IMAGE_BYTES, MAX_IMPORT_BYTES
from app.main import app


class _Runner:
    def __init__(self) -> None:
        self.kicks = 0

    def kick(self) -> None:
        self.kicks += 1


@pytest.fixture
def recovery_spy(monkeypatch):
    """Record recover() calls and runner kicks without touching a database."""
    from app.services import import_service

    runner = _Runner()
    calls: list[object] = []
    monkeypatch.setattr(import_service, "recover", lambda factory: calls.append(factory) or 0)
    monkeypatch.setattr(dependencies, "get_session_factory", lambda: "factory")
    monkeypatch.setattr(dependencies, "get_import_runner", lambda *a, **k: runner)
    return calls, runner


def test_startup_recovery_runs_when_enabled(monkeypatch, recovery_spy):
    calls, runner = recovery_spy
    monkeypatch.setenv("PAGE_REVIEW_RECOVER_ON_STARTUP", "true")
    with TestClient(app):
        pass
    assert calls == ["factory"]
    assert runner.kicks == 1


def test_startup_recovery_skipped_when_disabled(monkeypatch, recovery_spy):
    calls, runner = recovery_spy
    monkeypatch.setenv("PAGE_REVIEW_RECOVER_ON_STARTUP", "false")
    with TestClient(app):
        pass
    assert calls == []
    assert runner.kicks == 0


def test_startup_recovery_failure_does_not_block_startup(monkeypatch, recovery_spy):
    from app.services import import_service

    monkeypatch.setenv("PAGE_REVIEW_RECOVER_ON_STARTUP", "true")

    def boom(_factory):
        raise RuntimeError("no schema")

    monkeypatch.setattr(import_service, "recover", boom)
    with TestClient(app) as client:
        assert client.get("/openapi.json").status_code == 200


@pytest.mark.parametrize(
    ("path", "limit", "code"),
    [
        ("/pages", MAX_IMAGE_BYTES, "IMAGE_TOO_LARGE"),
        ("/imports", MAX_IMPORT_BYTES, "IMPORT_TOO_LARGE"),
    ],
)
def test_oversize_content_length_returns_standard_413(path, limit, code):
    client = TestClient(app)
    resp = client.post(
        path,
        content=b"x",
        headers={"Content-Length": str(limit + BODY_SLACK_BYTES + 1)},
    )
    # The declared length exceeds the limit; the body sent is irrelevant.
    assert resp.status_code == 413
    body = resp.json()
    assert body["error_code"] == code
    assert body["message"] and body["message_ur"]


EXPECTED_ROUTES = {
    ("POST", "/pages"),
    ("GET", "/pages"),
    ("GET", "/pages/{page_id}"),
    ("POST", "/pages/{page_id}/read"),
    ("GET", "/pages/{page_id}/image"),
    ("GET", "/pages/{page_id}/rows"),
    ("GET", "/pages/{page_id}/rows/{row_id}"),
    ("PATCH", "/pages/{page_id}/rows/{row_id}"),
    ("POST", "/pages/{page_id}/rows/{row_id}/confirm"),
    ("POST", "/pages/{page_id}/rows/{row_id}/reject"),
    ("POST", "/pages/{page_id}/rows/{row_id}/restore"),
    ("GET", "/pages/{page_id}/rows/{row_id}/crop"),
    ("GET", "/pages/{page_id}/rows/{row_id}/customer-matches"),
    ("POST", "/pages/{page_id}/rows/{row_id}/customer"),
    ("GET", "/customer-matches"),
    ("POST", "/pages/{page_id}/confirm-all"),
    ("GET", "/pages/{page_id}/audit-report"),
    ("POST", "/imports"),
    ("GET", "/imports/{import_id}"),
    ("POST", "/imports/{import_id}/resume"),
    ("POST", "/imports/{import_id}/audit-reports"),
}


def test_route_table_has_every_endpoint_and_no_static_mount():
    paths = app.openapi()["paths"]
    present = {
        (method.upper(), path)
        for path, item in paths.items()
        for method in item
        if method in {"get", "post", "put", "patch", "delete"}
    }
    assert EXPECTED_ROUTES <= present
    assert not [r for r in app.routes if isinstance(r, Mount)]


def test_ledger_core_error_bodies_unchanged(client):
    resp = client.post("/customers", json={})
    assert resp.status_code == 422
    body = resp.json()
    assert set(body) == {"error_code", "message"}
    assert body["error_code"] == "MISSING_REQUIRED_FIELD"
    assert "message_ur" not in body


def test_page_review_validation_error_adds_message_ur(client):
    resp = client.get("/customer-matches")
    assert resp.status_code == 422
    body = resp.json()
    assert body["error_code"] == "MISSING_REQUIRED_FIELD"
    assert body.get("message_ur")
