"""Property 16: a failed read always leaves a recoverable Page and a mapped error.

For every reader failure (each Read_Error_Kind, an unknown kind, ``ConfigError``,
``ImageError`` and an unexpected exception) the response follows the mapping
table, the Page is ``pending_read`` with the failure facts, the photo is
untouched, no rows exist, and a later ``POST /pages/{id}/read`` with a working
reader reads the same Page without a new upload.

**Validates: Requirements 1.12, 8.12, 8.13, 8.14, 8.15, 8.17**
"""
from __future__ import annotations

import shutil
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings, strategies as st
from sqlalchemy import func, select

from app import dependencies as deps
from app.main import app
from app.models.page import Page
from app.models.page_row import PageRow
from app.services.corrections_logger import CorrectionsLogger
from app.services.image_store import LocalImageStore
from app.services.reader_gateway import ERROR_TABLE, IMAGE_ERROR_TABLE, KIND_CONFIG, UNKNOWN_KIND_ROW
from ghost_reader import ConfigError, ImageError, ReadError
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

FALLBACK = "fallback-test-model"
RETRY_AFTER_KINDS = {"busy", "rate_limit", "timeout", "network"}
READ_KINDS = [k for k in ERROR_TABLE if k != KIND_CONFIG]

# (case label) -> exception factory
CASES = (
    [("kind", k) for k in READ_KINDS]
    + [("unknown_kind", "weird_kind"), ("unknown_kind", "")]
    + [("config", "config")]
    + [("image", code) for code in sorted(IMAGE_ERROR_TABLE)]
    + [("image", "no_such_code")]
    + [("unexpected", "boom")]
)


def _expected(case: str, detail: str):
    """(status, code, retry_after_or_None, models_tried) for a case."""
    if case == "kind":
        row = ERROR_TABLE[detail]
    elif case == "unknown_kind":
        row = UNKNOWN_KIND_ROW
    elif case == "config":
        row = ERROR_TABLE[KIND_CONFIG]
    elif case == "image":
        from app.services.reader_gateway import UNKNOWN_IMAGE_ROW

        row = IMAGE_ERROR_TABLE.get(detail, UNKNOWN_IMAGE_ROW)
    else:
        return 500, "INTERNAL_ERROR", None, None
    tried = [PRIMARY_TEST_MODEL]
    if case == "kind" and detail in ("busy", "model_unavailable"):
        tried.append(FALLBACK)
    return row.http_status, str(row.error_code), row.retry_after_seconds, tried


def _script(case: str, detail: str) -> dict:
    if case == "kind":
        if detail == "busy":
            return {
                PRIMARY_TEST_MODEL: [ReadError(kind="busy")] * 3,
                FALLBACK: [ReadError(kind="busy")],
            }
        if detail == "model_unavailable":
            return {
                PRIMARY_TEST_MODEL: [ReadError(kind=detail)],
                FALLBACK: [ReadError(kind=detail)],
            }
        return {PRIMARY_TEST_MODEL: [ReadError(kind=detail)]}
    if case == "unknown_kind":
        return {PRIMARY_TEST_MODEL: [ReadError(kind=detail)]}
    if case == "config":
        return {PRIMARY_TEST_MODEL: [ConfigError("no key")]}
    if case == "image":
        return {PRIMARY_TEST_MODEL: [ImageError(detail)]}
    return {PRIMARY_TEST_MODEL: [RuntimeError("boom")]}


@pytest.fixture(scope="module")
def work_dir(tmp_path_factory) -> Path:
    return tmp_path_factory.mktemp("failed_read")


@settings(
    max_examples=4,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large],
)
@given(seed=st.integers(min_value=0, max_value=3))
@pytest.mark.parametrize("case", CASES, ids=[f"{k}-{d or 'empty'}" for k, d in CASES])
def test_failed_read_leaves_recoverable_page_and_mapped_error(work_dir, case, seed):
    kind, detail = case
    status, code, retry_after, tried = _expected(kind, detail)
    base = work_dir / uuid.uuid4().hex
    try:
        with make_env() as env:
            cfg = make_settings(base)
            store = LocalImageStore(cfg.page_image_dir)
            factory = FakeReaderFactory(_script(kind, detail))
            overrides = {
                deps.get_settings: lambda: cfg,
                deps.get_image_store: lambda: store,
                deps.get_reader_factory: lambda: factory,
                deps.get_sleeper: lambda: RecordingSleeper(),
                deps.get_corrections_logger: lambda: CorrectionsLogger(cfg.corrections_dir),
                deps.get_session_factory: lambda: env.session_factory,
            }
            app.dependency_overrides.update(overrides)
            try:
                client = TestClient(app, raise_server_exceptions=False)
                image = png_bytes(32, 32, seed=seed + 20)
                resp = client.post("/pages", files={"file": ("p.png", image, "image/png")})
                db = env.session
                db.expire_all()
                page = db.scalars(select(Page)).one()
                page_id = page.id

                # Mapped status and code
                assert resp.status_code == status, resp.text
                body = resp.json()
                assert body["error_code"] == code
                assert body["message"]
                assert resp.headers.get("Retry-After") == (
                    str(retry_after) if retry_after is not None else None
                )
                if kind != "unexpected":
                    assert body["page_id"] == page_id
                    assert body["message_ur"]
                    if retry_after is not None:
                        assert body["retry_after_seconds"] == retry_after
                if kind == "kind":
                    assert (resp.headers.get("Retry-After") == "60") == (
                        detail in RETRY_AFTER_KINDS
                    )

                # Page is recoverable
                assert page.status == "pending_read"
                assert page.last_error_code == code
                if tried is not None:
                    assert list(page.models_tried) == tried
                assert page.model_used is None and page.fallback_used is False

                # Photo untouched, no rows
                assert store.load(page.image_key) == image
                assert db.scalar(select(func.count()).select_from(PageRow)) == 0

                # Recovery: a succeeding reader reads the same Page, no new upload
                factory._remaining[PRIMARY_TEST_MODEL] = [raw_page([raw_row()])]
                retry = client.post(f"/pages/{page_id}/read")
                assert retry.status_code == 200, retry.text
                done = retry.json()
                assert done["page_id"] == page_id
                assert done["status"] == "ready_for_review"
                assert len(done["rows"]) == 1
                db.expire_all()
                assert db.scalar(select(func.count()).select_from(Page)) == 1
                assert store.load(page.image_key) == image
            finally:
                for dependency in overrides:
                    app.dependency_overrides.pop(dependency, None)
    finally:
        shutil.rmtree(base, ignore_errors=True)
