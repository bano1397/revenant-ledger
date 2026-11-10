"""Integration tests for reader errors, busy retry and fallback through the API.

Covers Requirements 1.12, 1.23, 1.27 and 8.11 to 8.17, 8.22, 8.24, 8.27, 8.28, 8.31.
"""
import json

import pytest
from ghost_reader import ConfigError, ReadError
from sqlalchemy import select

from app.models.audit import AuditRecord
from app.models.page import Page
from tests.helpers import PRIMARY_TEST_MODEL, png_bytes, raw_page, raw_row

FALLBACK = "fallback-test-model"
BUSY_EN = "Reader is busy, try again in a minute"
BUSY_UR = "ریڈر مصروف ہے، ایک منٹ بعد دوبارہ کوشش کریں"


def _script(app_client, *outcomes, model=PRIMARY_TEST_MODEL):
    app_client.factory._remaining.setdefault(model, []).extend(outcomes)


def _upload(app_client, seed=1):
    files = {"file": ("page.png", png_bytes(seed=seed), "image/png")}
    return app_client.post("/pages", files=files)


def _busy(n):
    return [ReadError(kind="busy") for _ in range(n)]


def _audits(app_client, action, page_id):
    app_client.db.expire_all()
    rows = app_client.db.scalars(
        select(AuditRecord).where(
            AuditRecord.action_type == action, AuditRecord.record_id == page_id
        )
    ).all()
    return [json.loads(r.snapshot_after) for r in rows]


def _page(app_client, page_id):
    return app_client.get(f"/pages/{page_id}").json()


# --- READER_BUSY ---------------------------------------------------------------------


def test_busy_three_times_without_fallback_data_is_503_and_keeps_photo(app_client):
    _script(app_client, *_busy(3))
    _script(app_client, ReadError(kind="busy"), model=FALLBACK)
    resp = _upload(app_client)
    assert resp.status_code == 503
    body = resp.json()
    assert body["error_code"] == "READER_BUSY"
    assert body["message"] == BUSY_EN
    assert body["message_ur"] == BUSY_UR
    assert body["retry_after_seconds"] == 60
    assert resp.headers["Retry-After"] == "60"
    pid = body["page_id"]
    assert app_client.sleeper.waits == [2, 6]
    assert len(list(app_client.store._root.iterdir())) == 1
    assert app_client.get(f"/pages/{pid}/image").status_code == 200
    page = _page(app_client, pid)
    assert page["status"] == "pending_read"
    assert page["last_error_code"] == "READER_BUSY"
    assert page["read_attempts"] == 4
    assert page["models_tried"] == [PRIMARY_TEST_MODEL, FALLBACK]
    assert page["fallback_used"] is False and page["model_used"] is None

    # Later read starts on the primary model without a new upload.
    _script(app_client, raw_page([raw_row()]))
    again = app_client.post(f"/pages/{pid}/read")
    assert again.status_code == 200, again.text
    assert again.json()["status"] == "ready_for_review"
    assert app_client.factory.calls[-1] == PRIMARY_TEST_MODEL
    assert len(list(app_client.store._root.iterdir())) == 1


def test_busy_without_fallback_configured_makes_exactly_three_attempts(app_client, monkeypatch):
    object.__setattr__(app_client.settings, "fallback_model", None)
    _script(app_client, *_busy(3))
    resp = _upload(app_client, seed=2)
    assert resp.status_code == 503
    pid = resp.json()["page_id"]
    assert app_client.factory.calls == [PRIMARY_TEST_MODEL] * 3
    assert app_client.sleeper.waits == [2, 6]
    page = _page(app_client, pid)
    assert page["read_attempts"] == 3
    assert page["models_tried"] == [PRIMARY_TEST_MODEL]
    assert page["status"] == "pending_read"


@pytest.mark.parametrize("busy_count", [1, 2])
def test_busy_then_success_records_attempts(app_client, busy_count):
    _script(app_client, *_busy(busy_count), raw_page([raw_row()]))
    resp = _upload(app_client, seed=3)
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["read_attempts"] == busy_count + 1
    assert body["model_used"] == PRIMARY_TEST_MODEL
    assert body["fallback_used"] is False
    assert body["models_tried"] == [PRIMARY_TEST_MODEL]
    assert app_client.sleeper.waits == [2, 6][:busy_count]
    assert app_client.factory.calls == [PRIMARY_TEST_MODEL] * (busy_count + 1)


# --- fallback ------------------------------------------------------------------------


def test_fallback_succeeds_after_three_busy(app_client):
    _script(app_client, *_busy(3))
    _script(app_client, raw_page([raw_row()]), model=FALLBACK)
    resp = _upload(app_client, seed=4)
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert app_client.factory.calls == [PRIMARY_TEST_MODEL] * 3 + [FALLBACK]
    assert app_client.sleeper.waits == [2, 6]
    assert body["model_used"] == FALLBACK
    assert body["fallback_used"] is True
    assert body["models_tried"] == [PRIMARY_TEST_MODEL, FALLBACK]
    assert body["read_attempts"] == 4
    pid = body["page_id"]
    got = _page(app_client, pid)
    assert got["model_used"] == FALLBACK and got["fallback_used"] is True
    assert got["models_tried"] == [PRIMARY_TEST_MODEL, FALLBACK]
    (data,) = _audits(app_client, "page.create", pid)
    assert data["model_used"] == FALLBACK
    assert data["fallback_used"] is True
    assert data["models_tried"] == [PRIMARY_TEST_MODEL, FALLBACK]


def test_fallback_succeeds_after_model_unavailable(app_client):
    _script(app_client, ReadError(kind="model_unavailable"))
    _script(app_client, raw_page([raw_row()]), model=FALLBACK)
    resp = _upload(app_client, seed=5)
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert app_client.factory.calls == [PRIMARY_TEST_MODEL, FALLBACK]
    assert app_client.sleeper.waits == []
    assert body["model_used"] == FALLBACK and body["fallback_used"] is True
    assert body["models_tried"] == [PRIMARY_TEST_MODEL, FALLBACK]
    assert body["read_attempts"] == 2


def test_fallback_after_busy_then_model_unavailable_waits_only_for_busy(app_client):
    _script(app_client, ReadError(kind="busy"), ReadError(kind="model_unavailable"))
    _script(app_client, raw_page([raw_row()]), model=FALLBACK)
    resp = _upload(app_client, seed=6)
    assert resp.status_code == 201, resp.text
    assert app_client.factory.calls == [PRIMARY_TEST_MODEL, PRIMARY_TEST_MODEL, FALLBACK]
    assert app_client.sleeper.waits == [2]


def test_primary_success_audit_data(app_client):
    _script(app_client, raw_page([raw_row()]))
    body = _upload(app_client, seed=7).json()
    pid = body["page_id"]
    (data,) = _audits(app_client, "page.create", pid)
    assert data["model_used"] == PRIMARY_TEST_MODEL
    assert data["fallback_used"] is False
    assert data["models_tried"] == [PRIMARY_TEST_MODEL]
    assert len(_audits(app_client, "page.upload", pid)) == 1


def test_fallback_failing_too_returns_primary_error_busy(app_client):
    _script(app_client, *_busy(3))
    _script(app_client, ReadError(kind="rate_limit"), model=FALLBACK)
    resp = _upload(app_client, seed=8)
    assert resp.status_code == 503
    body = resp.json()
    assert body["error_code"] == "READER_BUSY"
    assert body["message"] == BUSY_EN and body["message_ur"] == BUSY_UR
    page = _page(app_client, body["page_id"])
    assert page["models_tried"] == [PRIMARY_TEST_MODEL, FALLBACK]
    assert page["fallback_used"] is False and page["model_used"] is None
    assert page["last_error_code"] == "READER_BUSY"
    assert page["status"] == "pending_read"


def test_fallback_failing_too_returns_primary_error_model_unavailable(app_client):
    _script(app_client, ReadError(kind="model_unavailable"))
    _script(app_client, ReadError(kind="busy"), model=FALLBACK)
    resp = _upload(app_client, seed=9)
    assert resp.status_code == 503
    body = resp.json()
    assert body["error_code"] == "READER_MODEL_UNAVAILABLE"
    assert "Retry-After" not in resp.headers
    page = _page(app_client, body["page_id"])
    assert page["models_tried"] == [PRIMARY_TEST_MODEL, FALLBACK]
    assert page["model_used"] is None and page["fallback_used"] is False


@pytest.mark.parametrize(
    "kind", ["timeout", "rate_limit", "authentication", "network", "invalid_response", "too_many_rows"]
)
def test_other_kinds_never_use_fallback(app_client, kind):
    _script(app_client, ReadError(kind=kind))
    resp = _upload(app_client, seed=10)
    assert not resp.is_success
    assert app_client.factory.calls == [PRIMARY_TEST_MODEL]
    assert _page(app_client, resp.json()["page_id"])["models_tried"] == [PRIMARY_TEST_MODEL]


# --- kind -> error mapping table -----------------------------------------------------

MAPPING = [
    ("busy", 503, "READER_BUSY", "60"),
    ("rate_limit", 429, "READER_RATE_LIMITED", "60"),
    ("timeout", 504, "READER_TIMEOUT", "60"),
    ("model_unavailable", 503, "READER_MODEL_UNAVAILABLE", None),
    ("network", 502, "READER_UNREACHABLE", "60"),
    ("invalid_response", 502, "READER_INVALID_RESPONSE", None),
    ("too_many_rows", 422, "READER_TOO_MANY_ROWS", None),
    ("authentication", 503, "READER_NOT_CONFIGURED", None),
    ("config", 503, "READER_NOT_CONFIGURED", None),
]


@pytest.mark.parametrize("kind,status,code,retry_after", MAPPING)
def test_error_mapping_table_through_api(app_client, kind, status, code, retry_after):
    err = ConfigError("no key") if kind == "config" else ReadError(kind=kind)
    if kind == "busy":
        _script(app_client, *_busy(3))
        _script(app_client, ReadError(kind="busy"), model=FALLBACK)
    elif kind == "model_unavailable":
        _script(app_client, err)
        _script(app_client, ReadError(kind="model_unavailable"), model=FALLBACK)
    else:
        _script(app_client, err)
    resp = _upload(app_client, seed=20)
    assert resp.status_code == status, resp.text
    body = resp.json()
    assert body["error_code"] == code
    assert body["message"] and body["message_ur"]
    assert body.get("page_id")
    assert resp.headers.get("Retry-After") == retry_after
    if retry_after:
        assert body["retry_after_seconds"] == int(retry_after)
    page = _page(app_client, body["page_id"])
    assert page["status"] == "pending_read"
    assert page["last_error_code"] == code
    assert app_client.get(f"/pages/{body['page_id']}/image").status_code == 200
    assert "key" not in (body["message"] + body["message_ur"]).lower()


def test_read_failed_audit_record(app_client):
    _script(app_client, ReadError(kind="timeout"))
    body = _upload(app_client, seed=21).json()
    pid = body["page_id"]
    assert len(_audits(app_client, "page.upload", pid)) == 1
    (failed,) = _audits(app_client, "page.read_failed", pid)
    assert failed["status"] == "pending_read"
    assert failed["error_code"] == "READER_TIMEOUT"
    assert failed["kind"] == "timeout"
    assert failed["models_tried"] == [PRIMARY_TEST_MODEL]
    assert _audits(app_client, "page.create", pid) == []


# --- /read state rules ---------------------------------------------------------------


def test_read_on_already_read_page_is_409_and_changes_nothing(app_client):
    _script(app_client, raw_page([raw_row()]))
    created = _upload(app_client, seed=30).json()
    pid = created["page_id"]
    before = _page(app_client, pid)
    resp = app_client.post(f"/pages/{pid}/read")
    assert resp.status_code == 409
    assert resp.json()["error_code"] == "PAGE_ALREADY_READ"
    assert _page(app_client, pid) == before


def test_read_on_page_being_read_is_409_in_progress(app_client):
    _script(app_client, ReadError(kind="timeout"))
    pid = _upload(app_client, seed=31).json()["page_id"]
    app_client.db.expire_all()
    page = app_client.db.get(Page, pid)
    page.status = "reading"
    app_client.db.commit()
    resp = app_client.post(f"/pages/{pid}/read")
    assert resp.status_code == 409
    assert resp.json()["error_code"] == "PAGE_READ_IN_PROGRESS"


def test_retry_starts_again_with_primary_after_fallback_failure(app_client):
    _script(app_client, ReadError(kind="model_unavailable"))
    _script(app_client, ReadError(kind="model_unavailable"), model=FALLBACK)
    pid = _upload(app_client, seed=32).json()["page_id"]
    _script(app_client, raw_page([raw_row()]))
    resp = app_client.post(f"/pages/{pid}/read")
    assert resp.status_code == 200, resp.text
    assert app_client.factory.calls[2:] == [PRIMARY_TEST_MODEL]
    body = resp.json()
    assert body["model_used"] == PRIMARY_TEST_MODEL
    assert body["fallback_used"] is False
    assert body["read_attempts"] == 3
