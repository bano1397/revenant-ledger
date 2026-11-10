"""PBT-PR-27 / Property 27: secrets and customer data never leak.

A secret-like string used as ``GEMINI_API_KEY`` or placed in a ``ReadError``
message or details appears in no response body or header, no Audit_Record
snapshot, no Correction_Record file and no captured log line. Customer names
and amounts used in a flow appear in no captured log line (DEBUG level).

**Validates: Requirements 7.10, 8.26, 9.4, 9.7**
"""
from __future__ import annotations

import logging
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

IMAGE = png_bytes(32, 32, seed=5)
YEAR = 2024
KINDS = [
    "timeout",
    "rate_limit",
    "authentication",
    "network",
    "busy",
    "model_unavailable",
    "invalid_response",
    "too_many_rows",
]

alnum = "abcdefghijklmnopqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ0123456789"
secrets = st.text(alphabet=alnum, min_size=24, max_size=40).map(lambda s: "sk-" + s)
names = st.text(alphabet="abcdefghijklmnopqrstuvwxyz", min_size=8, max_size=12).map(
    lambda s: "Qzx" + s
)
amount_texts = st.integers(min_value=1_000_000, max_value=9_999_999).map(str)


@pytest.fixture(scope="module")
def work_dir(tmp_path_factory) -> Path:
    return tmp_path_factory.mktemp("secrets")


def _flow(base: Path, env, kind: str, secret: str, customers: list[str], amounts: list[str]) -> dict:
    """Failed read, successful re-read, row edits, audit report; return all surfaces."""
    cfg = make_settings(base)
    store = LocalImageStore(cfg.page_image_dir)
    logger = CorrectionsLogger(cfg.corrections_dir)
    failures = 3 if kind == "busy" else 1
    page = raw_page(
        [raw_row(customer=c, amount_text=a) for c, a in zip(customers, amounts)]
    )
    factory = FakeReaderFactory(
        {
            PRIMARY_TEST_MODEL: [
                ReadError(message=secret, kind=kind, details=secret) for _ in range(failures)
            ]
            + [page],
            # busy / model_unavailable fall through to the fallback model once; it
            # fails with the same secret-bearing error so that path is covered too.
            cfg.fallback_model: [ReadError(message=secret, kind=kind, details=secret)],
        }
    )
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
    responses = []
    try:
        client = TestClient(app)
        files = {"file": ("page.png", IMAGE, "image/png")}
        failed = client.post("/pages", files=files, data={"year": str(YEAR)})
        responses.append(failed)
        assert failed.status_code >= 400, failed.text
        page_id = failed.json()["page_id"]
        responses.append(client.get(f"/pages/{page_id}"))
        read = client.post(f"/pages/{page_id}/read")
        responses.append(read)
        assert read.status_code == 200, read.text
        rows = client.get(f"/pages/{page_id}/rows")
        responses.append(rows)
        for row in rows.json()["items"]:
            edit = client.patch(
                f"/pages/{page_id}/rows/{row['row_id']}",
                json={"item": "Edited item", "amount_paisa": 123456789},
            )
            responses.append(edit)
            assert edit.status_code == 200, edit.text
        responses.append(client.get(f"/pages/{page_id}/audit-report"))
    finally:
        for dependency in overrides:
            app.dependency_overrides.pop(dependency, None)
    texts = [r.text for r in responses if r is not None]
    texts += [f"{k}: {v}" for r in responses if r is not None for k, v in r.headers.items()]
    texts += [
        (rec.snapshot_before or "") + (rec.snapshot_after or "")
        for rec in env.session.scalars(select(AuditRecord))
    ]
    texts += [p.read_text(encoding="utf-8") for p in cfg.corrections_dir.glob("*.json")]
    return {"texts": texts, "failed": failed}


@settings(
    max_examples=20,
    deadline=None,
    suppress_health_check=[
        HealthCheck.too_slow,
        HealthCheck.data_too_large,
        HealthCheck.function_scoped_fixture,
    ],
)
@given(
    kind=st.sampled_from(KINDS),
    secret=secrets,
    api_key=secrets,
    customers=st.lists(names, min_size=1, max_size=3, unique=True),
    amounts=st.lists(amount_texts, min_size=3, max_size=3, unique=True),
)
def test_secrets_and_customer_data_never_leak(
    work_dir, caplog, kind, secret, api_key, customers, amounts
):
    base = work_dir / uuid.uuid4().hex
    previous = os.environ.get("GEMINI_API_KEY")
    os.environ["GEMINI_API_KEY"] = api_key
    caplog.clear()
    try:
        with caplog.at_level(logging.DEBUG):
            with make_env() as env:
                out = _flow(base, env, kind, secret, customers, amounts[: len(customers)])
        for text in out["texts"]:
            assert secret not in text
            assert api_key not in text
        log_text = caplog.text + "\n".join(
            str(getattr(r, "exc_text", "") or "") + str(r.args) for r in caplog.records
        )
        assert secret not in log_text
        assert api_key not in log_text
        for name in customers:
            assert name not in log_text
        for amount in amounts[: len(customers)]:
            assert amount not in log_text
            assert str(int(amount) * 100) not in log_text
    finally:
        if previous is None:
            os.environ.pop("GEMINI_API_KEY", None)
        else:
            os.environ["GEMINI_API_KEY"] = previous
        shutil.rmtree(base, ignore_errors=True)
