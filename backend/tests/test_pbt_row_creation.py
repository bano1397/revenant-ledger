"""Property 10: a ReadResult becomes rows without inventing anything.

Uploads a page through ``POST /pages`` with a scripted ``FakeReader`` and checks
that the stored rows, page fields, audit records and JSON money values follow
the ReadResult exactly.

**Validates: Requirements 1.13, 1.14, 1.15, 1.16, 1.17, 1.18, 1.20, 1.21, 1.23, 4.13, 5.11, 9.1, 9.15**
"""
from __future__ import annotations

import json
import shutil
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings, strategies as st
from sqlalchemy import func, select

from app import dependencies as deps
from app.database import get_db
from app.main import app
from app.models.audit import AuditRecord
from app.models.customer import Customer
from app.models.entry import Entry
from app.services.corrections_logger import CorrectionsLogger
from app.services.image_store import LocalImageStore
from ghost_reader import load_bundled_schema, read_page
from ghost_reader.readers.base import RawCell, RawPage, RawRow
from ghost_reader.readers.fake import FakeReader
from tests.helpers import (
    PRIMARY_TEST_MODEL,
    FakeReaderFactory,
    RecordingSleeper,
    make_env,
    make_settings,
    png_bytes,
)

SCHEMA = load_bundled_schema("khata")
IMAGE = png_bytes(32, 32, seed=7)
YEAR = 2024

# --- generators -------------------------------------------------------------------------

confidences = st.sampled_from(["high", "medium", "low", None, "bogus"])
date_texts = st.one_of(
    st.none(),
    st.sampled_from(
        ["2024-11-05", "2024-01-31", "5 نومبر", "۰۵/۱۱/۲۰۲۴", "31/12/2023", "", "garbage", "??"]
    ),
)
customer_texts = st.one_of(
    st.none(), st.sampled_from(["Ali", "علی", "Sara Bibi", "  ", "", "Chaudhry Store"])
)
item_texts = st.one_of(st.none(), st.sampled_from(["Sugar", "چینی", "Ghee 1kg", "", "   "]))
amount_texts = st.one_of(
    st.none(),
    st.sampled_from(["0", "100", "1,250", "99.50", "۱۲۰۰", "abc", "", "5000000"]),
    st.integers(min_value=1, max_value=99999).map(str),
)
type_texts = st.one_of(st.none(), st.sampled_from(["udhaar", "jama", "maybe", "", "credit", " Paid ", "ادھار", "diya"])
)
boxes = st.one_of(
    st.none(),
    st.just("junk"),
    st.just([0, 0, 1000, 1000]),
    st.lists(st.integers(min_value=0, max_value=1000), min_size=4, max_size=4),
)


@st.composite
def raw_rows(draw) -> RawRow:
    texts = {
        "date": draw(date_texts),
        "customer": draw(customer_texts),
        "item": draw(item_texts),
        "amount": draw(amount_texts),
        "type": draw(type_texts),
    }
    cells = {
        name: RawCell(text=text, confidence=draw(confidences)) for name, text in texts.items()
    }
    return RawRow(cells=cells, box_2d=draw(boxes))


@st.composite
def raw_pages(draw) -> RawPage:
    size = draw(st.one_of(st.sampled_from([0, 1, 2, 200]), st.integers(min_value=0, max_value=8)))
    rows = draw(st.lists(raw_rows(), min_size=size, max_size=size))
    total = draw(st.one_of(st.none(), st.sampled_from(["0", "100", "1,250", "abc"])))
    written = RawCell(text=total, confidence="high") if total is not None else None
    return RawPage(rows=rows, written_total=written)


# --- harness ----------------------------------------------------------------------------


@pytest.fixture(scope="module")
def work_dir(tmp_path_factory) -> Path:
    return tmp_path_factory.mktemp("row_creation")


def _upload(base: Path, page: RawPage, env):
    cfg = make_settings(base)
    store = LocalImageStore(cfg.page_image_dir)
    logger = CorrectionsLogger(cfg.corrections_dir)
    factory = FakeReaderFactory({PRIMARY_TEST_MODEL: [page]})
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
        files = {"file": ("page.png", IMAGE, "image/png")}
        return TestClient(app).post("/pages", files=files, data={"year": str(YEAR)})
    finally:
        for dependency in overrides:
            app.dependency_overrides.pop(dependency, None)


def _expected_missing(cells) -> list[str]:
    missing = []
    if cells["date"].value is None:
        missing.append("date")
    missing.append("customer")  # no Customer exists, so the link is always unresolved
    amount = cells["amount"].value
    if amount is None or amount <= 0:
        missing.append("amount_paisa")
    if cells["type"].value is None:
        missing.append("type")
    return missing


def _assert_json_money(body: dict) -> None:
    def check(value) -> None:
        assert value is None or (type(value) is int), value

    arithmetic = body["arithmetic"]
    if arithmetic is not None:
        for key in (
            "written_total_paisa",
            "computed_total_paisa",
            "difference_paisa",
            "excluded_row_count",
        ):
            check(arithmetic[key])
    for row in body.get("rows", []):
        check(row["fields"]["amount_paisa"]["current"])
        check(row["fields"]["amount_paisa"]["ai"])


# --- the property -----------------------------------------------------------------------


@settings(
    max_examples=25,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large],
)
@given(page=raw_pages())
def test_read_result_becomes_rows_without_inventing_anything(work_dir, page):
    expected = read_page(IMAGE, SCHEMA, FakeReader(page=page, model=PRIMARY_TEST_MODEL), YEAR)
    base = work_dir / uuid.uuid4().hex
    try:
        with make_env() as env:
            response = _upload(base, page, env)
            assert response.status_code == 201, response.text
            body = response.json()
            page_id = body["page_id"]
            n = len(expected.rows)

            # Page fields
            assert body["status"] == ("ready_for_review" if n else "reviewed")
            assert body["schema_name"] == expected.schema_name
            assert body["model_used"] == PRIMARY_TEST_MODEL
            assert body["fallback_used"] is False
            assert body["models_tried"] == [PRIMARY_TEST_MODEL]
            assert body["warnings"] == expected.warnings
            flag = expected.arithmetic
            if flag is None or flag.written_total_paisa is None or flag.computed_total_paisa is None:
                assert body["arithmetic"] is None
            else:
                assert body["arithmetic"]["written_total_paisa"] == flag.written_total_paisa
                assert body["arithmetic"]["computed_total_paisa"] == flag.computed_total_paisa
                assert body["arithmetic"]["difference_paisa"] == flag.difference_paisa
                assert body["arithmetic"]["mismatch"] == flag.mismatch
                assert body["arithmetic"]["excluded_row_count"] == flag.excluded_row_count

            # Rows: one per ProposedRow, in order, nothing invented
            rows = body["rows"]
            assert [r["line_number"] for r in rows] == list(range(1, n + 1))
            for proposed, row in zip(expected.rows, rows):
                assert row["status"] == "proposed"
                for column, name in (
                    ("date", "date"),
                    ("customer", "customer"),
                    ("item", "item"),
                    ("amount", "amount_paisa"),
                    ("type", "type"),
                ):
                    cell = proposed.cells[column]
                    field = row["fields"][name]
                    assert field["ai"] == cell.value
                    assert field["current"] == cell.value
                    assert field["edited"] is False
                    assert field["raw_text"] == cell.raw_text
                    if cell.value is None:
                        assert field["unclear"] is True
                        assert field["confidence"] == "low"
                    else:
                        assert field["unclear"] is False
                        assert field["confidence"] == cell.confidence
                bbox = row["bbox"]
                assert bbox == {
                    "x_min": proposed.bbox.x_min,
                    "y_min": proposed.bbox.y_min,
                    "x_max": proposed.bbox.x_max,
                    "y_max": proposed.bbox.y_max,
                }
                assert row["warnings"] == proposed.warnings
                assert row["missing_fields"] == _expected_missing(proposed.cells)
                assert row["customer_link"]["customer_id"] is None
                assert row["customer_link"]["link_status"] == "unresolved"
                assert row["entry_id"] is None

            _assert_json_money(body)
            fetched = env_get(page_id)
            _assert_json_money(fetched)
            assert fetched["arithmetic"] == body["arithmetic"]
            assert fetched["row_counts"] == {"proposed": n, "confirmed": 0, "rejected": 0}

            # Audit records
            db = env.session
            records = db.scalars(select(AuditRecord)).all()
            by_action: dict[str, list[AuditRecord]] = {}
            for record in records:
                by_action.setdefault(record.action_type, []).append(record)
            assert sorted(by_action) == sorted(
                ["page.upload", "page.create"] + (["page_row.create"] if n else [])
            )
            (upload,) = by_action["page.upload"]
            (create,) = by_action["page.create"]
            assert (upload.record_id, upload.actor) == (page_id, "shopkeeper")
            assert (create.record_id, create.actor) == (page_id, "shopkeeper")
            created_rows = by_action.get("page_row.create", [])
            assert len(created_rows) == n
            assert {r.record_id for r in created_rows} == {r["row_id"] for r in rows}
            assert {r.actor for r in created_rows} <= {"system"}
            assert json.loads(create.snapshot_after)["row_count"] == n

            # No Entry, no Customer, therefore no Balance
            assert db.scalar(select(func.count()).select_from(Entry)) == 0
            assert db.scalar(select(func.count()).select_from(Customer)) == 0
    finally:
        shutil.rmtree(base, ignore_errors=True)


def env_get(page_id: str) -> dict:
    """GET the page through the still-active db override."""
    response = TestClient(app).get(f"/pages/{page_id}")
    assert response.status_code == 200, response.text
    return response.json()


def test_empty_read_marks_page_reviewed_with_no_rows(work_dir):
    base = work_dir / uuid.uuid4().hex
    try:
        with make_env() as env:
            response = _upload(base, RawPage(rows=[]), env)
            assert response.status_code == 201
            body = response.json()
            assert body["status"] == "reviewed" and body["rows"] == []
            actions = sorted(r.action_type for r in env.session.scalars(select(AuditRecord)))
            assert actions == ["page.create", "page.upload"]
    finally:
        shutil.rmtree(base, ignore_errors=True)
