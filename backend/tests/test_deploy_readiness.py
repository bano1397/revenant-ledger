"""Deploy readiness: /health, CORS rules, shop time zone, access token, reader rate limit."""
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import dependencies as deps
from app import rate_limit
from app.main import add_cors, app, parse_cors_origins
from app.models.customer import Customer
from app.models.entry import Entry
from app.rate_limit import SlidingWindowLimiter

TOKEN = "test-access-token-value"


def _add_udhaar(db, entry_date: str) -> str:
    customer = Customer(name="Ali")
    db.add(customer)
    db.commit()
    db.add(Entry(customer_id=customer.id, entry_type="udhaar", amount_paisa=50000,
                 entry_date=entry_date, status="confirmed", source="manual"))
    db.commit()
    return customer.id


# --------------------------------------------------------------- /health and CORS
def test_health_is_ok(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_cors_wildcard_is_refused():
    with pytest.raises(ValueError, match=r"'\*' is not allowed"):
        parse_cors_origins("https://a.vercel.app, *")


def test_cors_named_origins_are_kept():
    assert parse_cors_origins("http://localhost:3000, https://a.vercel.app") == [
        "http://localhost:3000",
        "https://a.vercel.app",
    ]


def test_cors_preflight_allows_access_token_header():
    target = FastAPI()
    add_cors(target, "https://a.vercel.app")
    response = TestClient(target).options(
        "/balances",
        headers={
            "Origin": "https://a.vercel.app",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "X-Access-Token",
        },
    )
    assert response.status_code == 200
    assert "x-access-token" in response.headers["access-control-allow-headers"].lower()


# --------------------------------------------------------------- shop time zone
def test_get_today_follows_shop_timezone(monkeypatch):
    # UTC+14 and UTC-12 are 26 hours apart, so their dates always differ.
    monkeypatch.setenv("SHOP_TIMEZONE", "Pacific/Kiritimati")
    east = deps.get_today()
    monkeypatch.setenv("SHOP_TIMEZONE", "Etc/GMT+12")
    west = deps.get_today()
    assert east > west


def test_get_today_defaults_to_karachi_and_ignores_unknown_names(monkeypatch):
    karachi = datetime.now(ZoneInfo("Asia/Karachi")).date()
    monkeypatch.delenv("SHOP_TIMEZONE", raising=False)
    assert deps.get_today() == karachi
    monkeypatch.setenv("SHOP_TIMEZONE", "Not/AZone")
    assert deps.get_today() == karachi


def test_balances_use_overridden_get_today(client, db):
    cid = _add_udhaar(db, "2026-09-01")
    app.dependency_overrides[deps.get_today] = lambda: date(2026, 11, 28)
    assert client.get(f"/balances/{cid}").json()["days_overdue"] == 88
    listed = client.get("/balances").json()
    assert [r["days_overdue"] for r in listed] == [88]
    app.dependency_overrides[deps.get_today] = lambda: date(2026, 9, 11)
    assert client.get(f"/balances/{cid}").json()["days_overdue"] == 10


def test_no_router_reads_the_server_clock():
    from pathlib import Path

    routers = Path(deps.__file__).parent / "routers"
    offenders = [p.name for p in routers.glob("*.py") if "date.today()" in p.read_text(encoding="utf-8")]
    assert offenders == []


# --------------------------------------------------------------- access token
def test_access_guard_off_when_token_unset(client):
    assert client.get("/balances").status_code == 200


def test_access_guard_requires_token(client, monkeypatch):
    monkeypatch.setenv("APP_ACCESS_TOKEN", TOKEN)
    for headers in ({}, {"X-Access-Token": "wrong"}, {"X-Access-Token": ""}):
        response = client.get("/balances", headers=headers)
        assert response.status_code == 401
        assert response.json()["error_code"] == "UNAUTHORIZED"
        assert TOKEN not in response.text
    assert client.post("/pages/missing/read").status_code == 401
    assert client.get("/balances", headers={"X-Access-Token": TOKEN}).status_code == 200


def test_health_needs_no_token(client, monkeypatch):
    monkeypatch.setenv("APP_ACCESS_TOKEN", TOKEN)
    assert client.get("/health").status_code == 200


def test_blank_token_leaves_guard_off(client, monkeypatch):
    monkeypatch.setenv("APP_ACCESS_TOKEN", "   ")
    assert client.get("/balances").status_code == 200


# --------------------------------------------------------------- reader rate limit
class _Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_limiter_allows_ten_per_minute_then_waits():
    clock = _Clock()
    limiter = SlidingWindowLimiter(10, 60.0, clock)
    assert all(limiter.hit("1.2.3.4") is None for _ in range(10))
    clock.now += 15
    assert limiter.hit("1.2.3.4") == 45
    assert limiter.hit("5.6.7.8") is None  # other clients are not affected
    clock.now += 45
    assert limiter.hit("1.2.3.4") is None


@pytest.mark.parametrize("path", ["/pages/missing/read", "/imports/missing/resume", "/pages", "/imports"])
def test_reader_routes_return_429_with_retry_after(client, monkeypatch, path):
    clock = _Clock()
    monkeypatch.setattr(rate_limit, "_reader_limiter", SlidingWindowLimiter(10, 60.0, clock))
    for _ in range(10):
        assert client.post(path).status_code != 429
    response = client.post(path)
    assert response.status_code == 429
    assert response.headers["Retry-After"] == "60"
    body = response.json()
    assert body["error_code"] == "READER_RATE_LIMITED"
    assert body["retry_after_seconds"] == 60


def test_read_routes_without_gemini_are_not_limited(client, monkeypatch):
    monkeypatch.setattr(rate_limit, "_reader_limiter", SlidingWindowLimiter(1, 60.0, _Clock()))
    for _ in range(5):
        assert client.get("/pages").status_code == 200
