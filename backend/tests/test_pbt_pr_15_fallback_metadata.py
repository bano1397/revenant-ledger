"""PBT-PR-15 / Property 13: fallback metadata is identical on every page surface.

``model_used``, ``fallback_used`` and ``models_tried`` must agree in the
``POST /pages`` response, ``GET /pages/{id}`` and the ``page.create``
``snapshot_after``. ``model_used`` also matches in the Audit_Report of an
imported Page and in every Correction_Record JSON written for it. No API key
may appear in any of those values.

**Validates: Requirements 1.27, 8.24, 8.25, 8.26**
"""
from __future__ import annotations

import json
import os
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings, strategies as st
from sqlalchemy import select

from app import dependencies as deps
from app.main import app
from app.models.audit import AuditRecord
from app.services.corrections_logger import CorrectionsLogger
from app.services.image_store import LocalImageStore
from app.services.import_service import InlineImportRunner
from app.services.reader_gateway import ReaderGateway
from ghost_reader import ReadError
from tests.helpers import (
    PRIMARY_TEST_MODEL,
    FakeReaderFactory,
    RecordingSleeper,
    make_env,
    make_settings,
    png_bytes,
    raw_page,
    raw_row,
)

IMAGE = png_bytes(32, 32, seed=11)
YEAR = 2024

fallback_names = st.text(
    alphabet="abcdefghijklmnopqrstuvwxyz-0123456789", min_size=1, max_size=12
).filter(lambda n: n != PRIMARY_TEST_MODEL)
api_keys = st.text(alphabet="ABCDEFGHJKLMNPQRSTUVWXYZ0123456789", min_size=24, max_size=40).map(
    lambda s: "AIza" + s
)
# How the primary stops: busy three times, or model_unavailable after k-1 busy replies.
primary_stops = st.one_of(
    st.just(["busy", "busy", "busy"]),
    st.integers(min_value=1, max_value=3).map(
        lambda k: ["busy"] * (k - 1) + ["model_unavailable"]
    ),
)
customers = st.sampled_from(["Ali", "علی", "Sara Bibi", "Chaudhry Store"])
amounts = st.integers(min_value=1, max_value=99999).map(str)


@st.composite
def pages(draw):
    rows = draw(
        st.lists(
            st.builds(
                lambda customer, amount: raw_row(customer=customer, amount_text=amount),
                customers,
                amounts,
            ),
            min_size=0,
            max_size=4,
        )
    )
    return raw_page(rows)


@pytest.fixture(scope="module")
def work_dir(tmp_path_factory) -> Path:
    return tmp_path_factory.mktemp("fallback_metadata")


def _upload(base: Path, env, scripts: dict, fallback_name: str):
    cfg = make_settings(base, fallback_model=fallback_name)
    store = LocalImageStore(cfg.page_image_dir)
    logger = CorrectionsLogger(cfg.corrections_dir)
    factory = FakeReaderFactory(scripts)
    overrides = {
        deps.get_settings: lambda: cfg,
        deps.get_image_store: lambda: store,
        deps.get_reader_factory: lambda: factory,
        deps.get_sleeper: lambda: RecordingSleeper(),
        deps.get_corrections_logger: lambda: logger,
        deps.get_session_factory: lambda: env.session_factory,
    }
    app.dependency_overrides.update(overrides)
    try:
        client = TestClient(app)
        files = {"file": ("page.png", IMAGE, "image/png")}
        response = client.post("/pages", files=files, data={"year": str(YEAR)})
        assert response.status_code == 201, response.text
        fetched = client.get(f"/pages/{response.json()['page_id']}")
        assert fetched.status_code == 200, fetched.text
        return response, fetched
    finally:
        for dependency in overrides:
            app.dependency_overrides.pop(dependency, None)


def _surfaces(env, post, get) -> list[dict]:
    created = [
        r for r in env.session.scalars(select(AuditRecord)) if r.action_type == "page.create"
    ]
    assert len(created) == 1
    snapshot = json.loads(created[0].snapshot_after)
    return [
        {k: body[k] for k in ("model_used", "fallback_used", "models_tried")}
        for body in (post.json(), get.json(), snapshot)
    ]


def _assert_no_key(texts: list[str], key: str) -> None:
    for text in texts:
        assert key not in text


@settings(
    max_examples=25,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large],
)
@given(stop=primary_stops, fallback_name=fallback_names, page=pages(), key=api_keys)
def test_fallback_metadata_identical_on_every_page_surface(work_dir, stop, fallback_name, page, key):
    scripts = {
        PRIMARY_TEST_MODEL: [ReadError(kind=kind) for kind in stop],
        fallback_name: [page],
    }
    base = work_dir / uuid.uuid4().hex
    previous = os.environ.get("GEMINI_API_KEY")
    os.environ["GEMINI_API_KEY"] = key
    try:
        with make_env() as env:
            post, get = _upload(base, env, scripts, fallback_name)
            surfaces = _surfaces(env, post, get)
            expected = {
                "model_used": fallback_name,
                "fallback_used": True,
                "models_tried": [PRIMARY_TEST_MODEL, fallback_name],
            }
            assert surfaces == [expected] * 3
            _assert_no_key([post.text, get.text] + [
                r.snapshot_after or "" for r in env.session.scalars(select(AuditRecord))
            ], key)
    finally:
        if previous is None:
            os.environ.pop("GEMINI_API_KEY", None)
        else:
            os.environ["GEMINI_API_KEY"] = previous
        shutil.rmtree(base, ignore_errors=True)


@st.composite
def non_empty_pages(draw):
    rows = draw(
        st.lists(
            st.builds(
                lambda customer, amount: raw_row(customer=customer, amount_text=amount),
                customers,
                amounts,
            ),
            min_size=1,
            max_size=3,
        )
    )
    return raw_page(rows)


def _import_and_edit(base: Path, env, scripts: dict, fallback_name: str) -> dict:
    """Import one Page via the fallback model, edit every row, return all surfaces."""
    cfg = make_settings(base, fallback_model=fallback_name)
    store = LocalImageStore(cfg.page_image_dir)
    logger = CorrectionsLogger(cfg.corrections_dir)
    factory = FakeReaderFactory(scripts)
    sleeper = RecordingSleeper()
    gateway = ReaderGateway(factory, sleeper, cfg)
    clock = lambda: datetime(2025, 1, 1, 12, 0, 0, tzinfo=timezone.utc)  # noqa: E731
    runner = InlineImportRunner(env.session_factory, store, gateway, clock)
    overrides = {
        deps.get_settings: lambda: cfg,
        deps.get_image_store: lambda: store,
        deps.get_reader_factory: lambda: factory,
        deps.get_sleeper: lambda: sleeper,
        deps.get_corrections_logger: lambda: logger,
        deps.get_session_factory: lambda: env.session_factory,
        deps.get_clock: lambda: clock,
        deps.get_import_runner: lambda: runner,
    }
    app.dependency_overrides.update(overrides)
    try:
        client = TestClient(app)
        files = [("files", ("p.png", IMAGE, "image/png"))]
        resp = client.post("/imports", files=files, data={"year": str(YEAR)})
        assert resp.status_code == 202, resp.text
        batch = client.get(f"/imports/{resp.json()['import_id']}")
        assert batch.status_code == 200, batch.text
        page_id = batch.json()["pages"][0]["page_id"]
        page = client.get(f"/pages/{page_id}")
        assert page.status_code == 200, page.text
        rows = client.get(f"/pages/{page_id}/rows").json()["items"]
        assert rows
        for row in rows:
            edit = client.patch(
                f"/pages/{page_id}/rows/{row['row_id']}",
                json={"item": "Edited item", "amount_paisa": 123456789},
            )
            assert edit.status_code == 200, edit.text
            assert edit.json()["notices"] == []
        report = client.get(f"/pages/{page_id}/audit-report")
        assert report.status_code == 200, report.text
        records = [
            json.loads(p.read_text(encoding="utf-8"))
            for p in sorted(cfg.corrections_dir.glob("*.json"))
        ]
        raw_texts = [p.read_text(encoding="utf-8") for p in cfg.corrections_dir.glob("*.json")]
        return {
            "page": page.json(),
            "report": report.json(),
            "report_text": report.text,
            "records": records,
            "record_texts": raw_texts,
            "row_count": len(rows),
        }
    finally:
        for dependency in overrides:
            app.dependency_overrides.pop(dependency, None)


@settings(
    max_examples=15,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large],
)
@given(stop=primary_stops, fallback_name=fallback_names, page=non_empty_pages(), key=api_keys)
def test_fallback_model_used_in_audit_report_and_correction_records(
    work_dir, stop, fallback_name, page, key
):
    scripts = {
        PRIMARY_TEST_MODEL: [ReadError(kind=kind) for kind in stop],
        fallback_name: [page],
    }
    base = work_dir / uuid.uuid4().hex
    previous = os.environ.get("GEMINI_API_KEY")
    os.environ["GEMINI_API_KEY"] = key
    try:
        with make_env() as env:
            out = _import_and_edit(base, env, scripts, fallback_name)
            assert out["page"]["model_used"] == fallback_name
            assert out["page"]["fallback_used"] is True
            assert out["page"]["models_tried"] == [PRIMARY_TEST_MODEL, fallback_name]
            assert out["report"]["model_used"] == fallback_name
            # Two edited AI values (item, amount) per row -> one record each.
            assert len(out["records"]) == 2 * out["row_count"]
            assert {r["model_used"] for r in out["records"]} == {fallback_name}
            assert {r["page"]["page_id"] for r in out["records"]} == {out["page"]["page_id"]}
            _assert_no_key(
                [out["report_text"], json.dumps(out["page"])]
                + out["record_texts"]
                + [r.snapshot_after or "" for r in env.session.scalars(select(AuditRecord))],
                key,
            )
    finally:
        if previous is None:
            os.environ.pop("GEMINI_API_KEY", None)
        else:
            os.environ["GEMINI_API_KEY"] = previous
        shutil.rmtree(base, ignore_errors=True)


@settings(
    max_examples=15,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large],
)
@given(page=pages(), fallback_name=fallback_names, key=api_keys)
def test_primary_success_reports_primary_only(work_dir, page, fallback_name, key):
    base = work_dir / uuid.uuid4().hex
    previous = os.environ.get("GEMINI_API_KEY")
    os.environ["GEMINI_API_KEY"] = key
    try:
        with make_env() as env:
            post, get = _upload(base, env, {PRIMARY_TEST_MODEL: [page]}, fallback_name)
            expected = {
                "model_used": PRIMARY_TEST_MODEL,
                "fallback_used": False,
                "models_tried": [PRIMARY_TEST_MODEL],
            }
            assert _surfaces(env, post, get) == [expected] * 3
            _assert_no_key([post.text, get.text], key)
    finally:
        if previous is None:
            os.environ.pop("GEMINI_API_KEY", None)
        else:
            os.environ["GEMINI_API_KEY"] = previous
        shutil.rmtree(base, ignore_errors=True)
