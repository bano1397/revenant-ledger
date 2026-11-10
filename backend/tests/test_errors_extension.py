"""Tests for the backward-compatible error extension (page-review task 3.5)."""

import sys
import types
from dataclasses import dataclass

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.errors import app_error
from app.main import app


class _Item(BaseModel):
    amount_paisa: int


@app.post("/pages/_t35/item")
def _pages_item(item: _Item) -> dict:
    return {"ok": True}


@app.post("/entries/_t35/item")
def _entries_item(item: _Item) -> dict:
    return {"ok": True}


@app.get("/_t35/busy")
def _busy() -> None:
    raise app_error(
        503,
        "READER_BUSY",
        "Reader is busy",
        extra={
            "message_ur": "مصروف",
            "page_id": "p1",
            "retry_after_seconds": 60,
            "missing_fields": ["amount"],
            "secret": "must-not-leak",
        },
        headers={"Retry-After": "60"},
    )


@app.get("/_t35/plain")
def _plain() -> None:
    raise app_error(404, "CUSTOMER_NOT_FOUND", "Customer not found")


@pytest.fixture()
def client() -> TestClient:
    return TestClient(app, raise_server_exceptions=False)


def test_app_error_default_detail_unchanged():
    exc = app_error(409, "X", "m")
    assert exc.detail == {"error_code": "X", "message": "m"}
    assert not exc.headers


def test_app_error_extra_and_headers():
    exc = app_error(503, "X", "m", extra={"page_id": "p"}, headers={"Retry-After": "5"})
    assert exc.detail == {"error_code": "X", "message": "m", "page_id": "p"}
    assert exc.headers == {"Retry-After": "5"}


def test_extra_cannot_override_code_or_message():
    exc = app_error(400, "X", "m", extra={"error_code": "Y", "message": "z"})
    assert exc.detail == {"error_code": "X", "message": "m"}


def test_body_passes_only_allowed_keys_and_forwards_headers(client):
    r = client.get("/_t35/busy")
    assert r.status_code == 503
    assert r.headers["retry-after"] == "60"
    assert r.json() == {
        "error_code": "READER_BUSY",
        "message": "Reader is busy",
        "message_ur": "مصروف",
        "page_id": "p1",
        "retry_after_seconds": 60,
        "missing_fields": ["amount"],
    }


def test_plain_app_error_body_is_byte_identical(client):
    r = client.get("/_t35/plain")
    assert r.content == b'{"error_code":"CUSTOMER_NOT_FOUND","message":"Customer not found"}'


@pytest.fixture()
def fake_catalog(monkeypatch):
    @dataclass(frozen=True)
    class Message:
        en: str
        ur: str

    module = types.ModuleType("app.services.messages")
    module.CATALOG = {"MISSING_REQUIRED_FIELD": Message("en", "اردو")}
    monkeypatch.setitem(sys.modules, "app.services.messages", module)
    import app.services as services_pkg

    monkeypatch.setattr(services_pkg, "messages", module, raising=False)


def test_validation_adds_message_ur_on_page_paths(client, fake_catalog):
    r = client.post("/pages/_t35/item", json={})
    assert r.status_code == 422
    assert r.json()["error_code"] == "MISSING_REQUIRED_FIELD"
    assert r.json()["message_ur"] == "اردو"


def test_validation_has_no_message_ur_on_ledger_paths(client, fake_catalog):
    r = client.post("/entries/_t35/item", json={})
    assert r.status_code == 422
    assert set(r.json()) == {"error_code", "message"}


def test_validation_without_catalog_entry_has_no_message_ur(client, fake_catalog):
    r = client.post("/pages/_t35/item", json={"amount_paisa": 1.5})
    assert r.status_code == 422
    assert "message_ur" not in r.json()
