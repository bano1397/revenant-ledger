"""CORS configuration (reminders-and-voice task 5.4)."""
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import BODY_SLACK_BYTES, MAX_IMAGE_BYTES
from app.main import add_cors, parse_cors_origins

ALLOWED = "http://localhost:3000"


def test_allowed_origin_gets_allow_and_expose_headers(client):
    r = client.get("/customers", headers={"Origin": ALLOWED})
    assert r.headers["access-control-allow-origin"] == ALLOWED
    exposed = r.headers["access-control-expose-headers"]
    assert "Content-Disposition" in exposed
    assert "Content-Type" in exposed


def test_preflight_succeeds(client):
    r = client.options(
        "/reminders/drafts",
        headers={
            "Origin": ALLOWED,
            "Access-Control-Request-Method": "PATCH",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == ALLOWED
    assert "PATCH" in r.headers["access-control-allow-methods"]


def test_disallowed_origin_gets_no_allow_header(client):
    r = client.get("/customers", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in r.headers


def test_empty_setting_allows_nothing():
    assert parse_cors_origins("") == []
    app = FastAPI()

    @app.get("/x")
    def x() -> dict:
        return {}

    add_cors(app, "")
    r = TestClient(app).get("/x", headers={"Origin": ALLOWED})
    assert "access-control-allow-origin" not in r.headers


def test_parse_origins_defaults_and_trims():
    assert parse_cors_origins(None) == ["http://localhost:3000"]
    assert parse_cors_origins(" https://a.app , ,https://b.app ") == [
        "https://a.app",
        "https://b.app",
    ]


def test_body_size_413_carries_cors_header(client):
    too_big = MAX_IMAGE_BYTES + BODY_SLACK_BYTES + 1
    r = client.post(
        "/pages",
        content=b"x",
        headers={"Origin": ALLOWED, "Content-Length": str(too_big)},
    )
    assert r.status_code == 413
    assert r.headers["access-control-allow-origin"] == ALLOWED
