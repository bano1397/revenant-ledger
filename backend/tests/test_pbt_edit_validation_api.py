"""Property 8 (API half): edit validation through ``PATCH /pages/{id}/rows/{id}``.

A valid body stores only the supplied fields, normalised, with confidence
``high``, the unclear flag cleared and ``edited`` true. Any invalid body returns
422 with the specific error code and leaves the row, the audit table and the
corrections directory exactly as they were.

**Validates: Requirements 3.6, 3.7, 3.8, 3.9, 3.10, 9.2**
"""
from __future__ import annotations

import shutil
import uuid
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings, strategies as st
from sqlalchemy import select

from app import dependencies as deps
from app.main import app
from app.models.audit import AuditRecord
from app.models.page import Page
from app.models.page_row import PageRow
from app.services.corrections_logger import CorrectionsLogger
from app.services.image_store import LocalImageStore, image_key
from tests.helpers import make_env, make_settings, png_bytes

MAX_AMOUNT = 999_999_999_999
IMAGE = png_bytes(64, 64, seed=3)
FIELDS = ("date", "customer", "item", "amount_paisa", "type")

# --- generators -------------------------------------------------------------------------

# (value sent, expected normalised value)
VALID_VALUES: dict[str, list[tuple[Any, Any]]] = {
    "date": [
        ("2024-11-05", "2024-11-05"),
        ("  2024-01-31  ", "2024-01-31"),
        ("2024-02-29", "2024-02-29"),
        ("2023-12-31", "2023-12-31"),
    ],
    "customer": [("Ali", "Ali"), ("  Sara Bibi ", "Sara Bibi"), ("علی", "علی"), ("x" * 200, "x" * 200)],
    "item": [("Sugar", "Sugar"), ("  چینی ", "چینی"), ("", ""), ("   ", ""), ("y" * 500, "y" * 500)],
    "amount_paisa": [(1, 1), (125000, 125000), (MAX_AMOUNT, MAX_AMOUNT)],
    "type": [("udhaar", "udhaar"), ("jama", "jama")],
}

# (field, value sent, expected error_code)
INVALID_ITEMS: list[tuple[str, Any, str]] = [
    ("amount_paisa", 1.5, "FLOAT_MONEY_VALUE"),
    ("amount_paisa", 100.0, "FLOAT_MONEY_VALUE"),
    ("amount_paisa", True, "INVALID_AMOUNT"),
    ("amount_paisa", False, "INVALID_AMOUNT"),
    ("amount_paisa", 0, "INVALID_AMOUNT"),
    ("amount_paisa", -5, "INVALID_AMOUNT"),
    ("amount_paisa", MAX_AMOUNT + 1, "INVALID_AMOUNT"),
    ("amount_paisa", "100", "INVALID_AMOUNT"),
    ("amount_paisa", [100], "INVALID_AMOUNT"),
    ("date", "garbage", "INVALID_DATE_FORMAT"),
    ("date", "2024-13-45", "INVALID_DATE_FORMAT"),
    ("date", "2023-02-29", "INVALID_DATE_FORMAT"),
    ("date", "", "INVALID_DATE_FORMAT"),
    ("date", 20241105, "INVALID_DATE_FORMAT"),
    ("date", True, "INVALID_DATE_FORMAT"),
    ("type", "credit", "INVALID_ENTRY_TYPE"),
    ("type", "UDHAAR", "INVALID_ENTRY_TYPE"),
    ("type", "", "INVALID_ENTRY_TYPE"),
    ("type", 1, "INVALID_ENTRY_TYPE"),
    ("type", ["jama"], "INVALID_ENTRY_TYPE"),
    ("customer", "", "VALIDATION_ERROR"),
    ("customer", "   ", "VALIDATION_ERROR"),
    ("customer", "c" * 201, "VALIDATION_ERROR"),
    ("customer", 42, "VALIDATION_ERROR"),
    ("item", "i" * 501, "VALIDATION_ERROR"),
    ("item", 42, "VALIDATION_ERROR"),
    ("date", None, "VALIDATION_ERROR"),
    ("customer", None, "VALIDATION_ERROR"),
    ("item", None, "VALIDATION_ERROR"),
    ("amount_paisa", None, "VALIDATION_ERROR"),
    ("type", None, "VALIDATION_ERROR"),
]
UNKNOWN_KEYS = ["status", "id", "amount", "customer_id", "date_current", "extra", "entry_id"]


@st.composite
def valid_bodies(draw) -> tuple[dict[str, Any], dict[str, Any]]:
    names = draw(st.lists(st.sampled_from(FIELDS), min_size=1, max_size=5, unique=True))
    sent: dict[str, Any] = {}
    expected: dict[str, Any] = {}
    for name in names:
        raw, normal = draw(st.sampled_from(VALID_VALUES[name]))
        sent[name] = raw
        expected[name] = normal
    return sent, expected


@st.composite
def invalid_bodies(draw) -> tuple[dict[str, Any], str]:
    kind = draw(st.sampled_from(["field", "field", "field", "unknown", "empty"]))
    if kind == "empty":
        return {}, "NO_FIELDS_TO_UPDATE"
    companions = draw(st.lists(st.sampled_from(FIELDS), max_size=4, unique=True))
    if kind == "unknown":
        body: dict[str, Any] = {}
        for name in companions:
            body[name] = draw(st.sampled_from(VALID_VALUES[name]))[0]
        key = draw(st.sampled_from(UNKNOWN_KEYS))
        body[key] = draw(st.one_of(st.none(), st.integers(), st.text(max_size=5)))
        return body, "VALIDATION_ERROR"
    name, bad, code = draw(st.sampled_from(INVALID_ITEMS))
    body = {}
    for other in companions:
        if other != name:
            body[other] = draw(st.sampled_from(VALID_VALUES[other]))[0]
    body[name] = bad
    return body, code


# --- harness ----------------------------------------------------------------------------


@pytest.fixture(scope="module")
def work_dir(tmp_path_factory) -> Path:
    return tmp_path_factory.mktemp("edit_validation_api")


def _seed(env, store: LocalImageStore) -> tuple[str, str]:
    """Insert one page and one proposed, fully unclear row directly."""
    page_id = str(uuid.uuid4())
    key = image_key(page_id, "png")
    page = Page(
        id=page_id,
        status="ready_for_review",
        page_number=1,
        year=2024,
        image_key=key,
        image_format="png",
        image_sha256="0" * 64,
        model_used="primary-test-model",
        models_tried=["primary-test-model"],
        warnings=[],
    )
    env.session.add(page)
    env.session.flush()
    row = PageRow(
        page_id=page.id,
        line_number=1,
        status="proposed",
        bbox_x_min=0.1,
        bbox_y_min=0.1,
        bbox_x_max=0.9,
        bbox_y_max=0.2,
        warnings=[],
        date_ai="2024-10-01",
        date_current="2024-10-01",
        date_confidence="low",
        date_unclear=True,
        customer_ai="Old",
        customer_current="Old",
        customer_confidence="low",
        customer_unclear=True,
        item_ai="Rice",
        item_current="Rice",
        item_confidence="medium",
        item_unclear=True,
        amount_paisa_ai=777,
        amount_paisa_current=777,
        amount_paisa_confidence="low",
        amount_paisa_unclear=True,
        type_ai="jama",
        type_current="jama",
        type_confidence="medium",
        type_unclear=True,
    )
    env.session.add(row)
    env.session.commit()
    store.save(key, IMAGE)
    return page.id, row.id


def _row_state(env, row_id: str) -> dict[str, Any]:
    env.session.expire_all()
    row = env.session.get(PageRow, row_id)
    return {c.name: getattr(row, c.name) for c in PageRow.__table__.columns}


def _audit_state(env) -> list[tuple]:
    env.session.expire_all()
    records = env.session.scalars(select(AuditRecord)).all()
    return sorted((r.id, r.action_type, r.record_id) for r in records)


def _files(directory: Path) -> list[str]:
    return sorted(p.name for p in directory.glob("*")) if directory.exists() else []


def _patch(base: Path, env, page_id: str, row_id: str, store, body: dict[str, Any]):
    cfg = make_settings(base)
    logger = CorrectionsLogger(cfg.corrections_dir)
    overrides = {
        deps.get_image_store: lambda: store,
        deps.get_corrections_logger: lambda: logger,
    }
    app.dependency_overrides.update(overrides)
    try:
        return TestClient(app).patch(f"/pages/{page_id}/rows/{row_id}", json=body)
    finally:
        for dependency in overrides:
            app.dependency_overrides.pop(dependency, None)


_SETTINGS = settings(
    max_examples=40,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large],
)

# --- properties -------------------------------------------------------------------------


@_SETTINGS
@given(case=invalid_bodies())
def test_invalid_patch_returns_422_and_changes_nothing(work_dir, case):
    body, code = case
    base = work_dir / uuid.uuid4().hex
    try:
        with make_env() as env:
            store = LocalImageStore(base / "page_images")
            page_id, row_id = _seed(env, store)
            row_before = _row_state(env, row_id)
            audit_before = _audit_state(env)
            files_before = _files(base / "corrections")

            response = _patch(base, env, page_id, row_id, store, body)

            assert response.status_code == 422, response.text
            assert response.json()["error_code"] == code
            assert _row_state(env, row_id) == row_before
            assert _audit_state(env) == audit_before
            assert _files(base / "corrections") == files_before
    finally:
        shutil.rmtree(base, ignore_errors=True)


@_SETTINGS
@given(case=valid_bodies())
def test_valid_patch_changes_only_supplied_fields_normalised(work_dir, case):
    sent, expected = case
    base = work_dir / uuid.uuid4().hex
    try:
        with make_env() as env:
            store = LocalImageStore(base / "page_images")
            page_id, row_id = _seed(env, store)
            row_before = _row_state(env, row_id)
            audit_before = _audit_state(env)

            response = _patch(base, env, page_id, row_id, store, sent)

            assert response.status_code == 200, response.text
            fields = response.json()["fields"]
            after = _row_state(env, row_id)
            changed = {n for n in sent if expected[n] != row_before[f"{n}_current"]}

            for name in FIELDS:
                if name in changed:
                    assert after[f"{name}_current"] == expected[name]
                    assert type(after[f"{name}_current"]) is type(expected[name])
                    assert after[f"{name}_confidence"] == "high"
                    assert after[f"{name}_unclear"] is False
                    assert after[f"{name}_edited"] is True
                    assert fields[name]["current"] == expected[name]
                    assert fields[name]["confidence"] == "high"
                    assert fields[name]["unclear"] is False
                    assert fields[name]["edited"] is True
                else:
                    for suffix in ("current", "confidence", "unclear", "edited"):
                        assert after[f"{name}_{suffix}"] == row_before[f"{name}_{suffix}"]
                # the AI value and raw text are never touched
                assert after[f"{name}_ai"] == row_before[f"{name}_ai"]
                assert after[f"{name}_raw"] == row_before[f"{name}_raw"]

            assert after["status"] == "proposed"
            assert after["entry_id"] is None
            added = [a for a in _audit_state(env) if a not in audit_before]
            assert len(added) == len(changed)
            assert {a[1] for a in added} <= {"page_row.update"}
    finally:
        shutil.rmtree(base, ignore_errors=True)
