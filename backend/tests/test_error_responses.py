"""Tests for the global error handlers (Requirement 10)."""

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.errors import app_error
from app.main import app


class _Item(BaseModel):
    name: str
    amount_paisa: int


@app.post("/_test/item")
def _create_item(item: _Item) -> dict:
    return {"ok": True}


@app.get("/_test/app-error")
def _raise_app_error() -> None:
    raise app_error(404, "CUSTOMER_NOT_FOUND", "Customer not found")


@app.get("/_test/plain-http")
def _raise_plain_http() -> None:
    raise HTTPException(status_code=403, detail="nope")


@app.get("/_test/boom")
def _boom() -> None:
    raise RuntimeError("sqlite3.OperationalError: secret table details")


@pytest.fixture()
def client() -> TestClient:
    return TestClient(app, raise_server_exceptions=False)


def test_app_error_shape():
    exc = app_error(409, "DUPLICATE_ENTRY", "dup")
    assert exc.status_code == 409
    assert exc.detail == {"error_code": "DUPLICATE_ENTRY", "message": "dup"}


def test_app_error_rendered_as_json(client):
    r = client.get("/_test/app-error")
    assert r.status_code == 404
    assert r.json() == {"error_code": "CUSTOMER_NOT_FOUND", "message": "Customer not found"}


def test_plain_http_exception_gets_generic_code(client):
    r = client.get("/_test/plain-http")
    assert r.status_code == 403
    assert r.json() == {"error_code": "FORBIDDEN", "message": "nope"}


def test_unknown_route_uses_error_shape(client):
    r = client.get("/_test/does-not-exist")
    assert r.status_code == 404
    assert set(r.json()) == {"error_code", "message"}


def test_missing_field(client):
    r = client.post("/_test/item", json={"amount_paisa": 100})
    assert r.status_code == 422
    assert r.json()["error_code"] == "MISSING_REQUIRED_FIELD"


def test_float_money(client):
    r = client.post("/_test/item", json={"name": "Ali", "amount_paisa": 10.5})
    assert r.status_code == 422
    assert r.json()["error_code"] == "FLOAT_MONEY_VALUE"


def test_invalid_amount(client):
    r = client.post("/_test/item", json={"name": "Ali", "amount_paisa": "abc"})
    assert r.status_code == 422
    body = r.json()
    assert body["error_code"] == "INVALID_AMOUNT"
    assert "abc" not in body["message"]


def test_unhandled_exception_hides_internals(client):
    r = client.get("/_test/boom")
    assert r.status_code == 500
    assert r.json() == {"error_code": "INTERNAL_ERROR", "message": "Internal server error"}
    assert "sqlite3" not in r.text and "Traceback" not in r.text
