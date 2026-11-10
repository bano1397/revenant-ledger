"""Property 25 (PBT-PR-11): balances equal confirmed entries and nothing else.

For any sequence of uploads, reads, edits, links, customer creations, confirms,
rejects, restores and confirm-alls every Customer's Balance equals confirmed
``udhaar`` minus confirmed ``jama``. The ledger-core service
``compute_balance_and_overdue`` is the oracle, cross-checked against an
independent sum over confirmed Entries. Only a successful confirm (or confirm-all)
moves a Balance, and it moves it by exactly +/- ``amount_paisa`` of each newly
created Entry.

Task 16.13 adds old-register ``import`` and ``resume`` operations (run by an
inline runner, some pages failing to read). Reading an import changes no Balance,
creates no Entry and confirms no Page_Row.

**Validates: Requirements 1.21, 3.33, 5.19, 9.3**
"""
from __future__ import annotations

import shutil
import uuid
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings, strategies as st
from sqlalchemy import select

from app import dependencies as deps
from app.main import app
from app.models.customer import Customer
from app.models.entry import Entry
from app.models.page import Page
from app.models.page_row import PageRow
from app.services.balance import compute_balance_and_overdue
from app.services.corrections_logger import CorrectionsLogger
from app.services.image_store import LocalImageStore
from app.services.import_service import InlineImportRunner
from app.services.reader_gateway import ReaderGateway
from ghost_reader import ReadError
from ghost_reader.readers.base import RawPage
from ghost_reader.readers.fake import FakeReader
from tests.helpers import (
    PRIMARY_TEST_MODEL,
    RecordingSleeper,
    make_env,
    make_settings,
    png_bytes,
    raw_page,
    raw_row,
)

TODAY = date(2025, 1, 1)
NAMES = ["Ali", "Sara", "Zubair", "Bilal"]
DATES = ["2024-10-01", "2024-11-05", "2024-12-31"]


# --- harness (reusable) -----------------------------------------------------------------


class BalanceHarness:
    """Drives the page-review API against an in-memory env and checks balances."""

    def __init__(self, env, base: Path) -> None:
        self.env = env
        self.base = base
        self.cfg = make_settings(base, fallback_model=None)
        self.next_page: RawPage = raw_page([])
        self.page_ids: list[str] = []
        self.row_ids: list[str] = []
        self.import_ids: list[str] = []
        self.import_script: list[RawPage | Exception] = []
        self.upload_seed = 0
        self.confirm_successes = 0

    # --- oracles ---
    def customer_ids(self) -> list[str]:
        self.env.session.expire_all()
        rows = self.env.session.execute(select(Customer.id, Customer.name)).all()
        return [r.id for r in sorted(rows, key=lambda r: (r.name, r.id))]

    def oracle_balances(self) -> dict[str, int]:
        self.env.session.expire_all()
        return {
            cid: compute_balance_and_overdue(cid, self.env.session, TODAY).balance_paisa
            for cid in self.customer_ids()
        }

    def independent_balances(self) -> dict[str, int]:
        self.env.session.expire_all()
        totals = {cid: 0 for cid in self.customer_ids()}
        for e in self.env.session.scalars(select(Entry)).all():
            if e.status == "confirmed" and not e.deleted:
                sign = 1 if e.entry_type == "udhaar" else -1
                totals[e.customer_id] += sign * int(e.amount_paisa)
        return totals

    def confirmed_entries(self) -> dict[str, Entry]:
        self.env.session.expire_all()
        return {
            e.id: e
            for e in self.env.session.scalars(select(Entry)).all()
            if e.status == "confirmed" and not e.deleted
        }

    # --- setup ---
    def seed_entries(self, specs: list[tuple[int, int, str]]) -> None:
        """Insert customers Ali and Sara plus confirmed manual entries."""
        session = self.env.session
        customers = [Customer(name="Ali"), Customer(name="Sara")]
        session.add_all(customers)
        session.flush()
        for i, (who, amount, kind) in enumerate(specs):
            session.add(
                Entry(
                    customer_id=customers[who % 2].id,
                    amount_paisa=amount,
                    entry_type=kind,
                    entry_date=DATES[i % len(DATES)],
                    source="manual",
                    status="confirmed",
                )
            )
        session.commit()

    # --- HTTP ---
    def _call(self, method: str, path: str, **kwargs):
        store = LocalImageStore(self.cfg.page_image_dir)
        logger = CorrectionsLogger(self.cfg.corrections_dir)
        harness = self

        def factory(model):
            outcome = harness.import_script.pop(0) if harness.import_script else harness.next_page
            if isinstance(outcome, Exception):
                return FakeReader(error=outcome, model=model or PRIMARY_TEST_MODEL)
            return FakeReader(page=outcome, model=model or PRIMARY_TEST_MODEL)

        gateway = ReaderGateway(factory, RecordingSleeper(), self.cfg)
        runner = InlineImportRunner(self.env.session_factory, store, gateway)
        overrides = {
            deps.get_import_runner: lambda: runner,
            deps.get_image_store: lambda: store,
            deps.get_corrections_logger: lambda: logger,
            deps.get_gateway: lambda: gateway,
        }
        app.dependency_overrides.update(overrides)
        try:
            client = TestClient(app, raise_server_exceptions=False)
            return client.request(method, path, **kwargs)
        finally:
            for dependency in overrides:
                app.dependency_overrides.pop(dependency, None)

    def _pick(self, ids: list[str], index: int) -> str | None:
        return ids[index % len(ids)] if ids else None

    def _refresh_ids(self) -> None:
        """Pick up Pages and Page_Rows created by imports."""
        self.env.session.expire_all()
        for page in self.env.session.scalars(select(Page).order_by(Page.created_at, Page.page_number)):
            if page.id not in self.page_ids:
                self.page_ids.append(page.id)
        for row in self.env.session.scalars(select(PageRow).order_by(PageRow.page_id, PageRow.line_number)):
            if row.id not in self.row_ids:
                self.row_ids.append(row.id)

    def confirmed_row_ids(self) -> set[str]:
        self.env.session.expire_all()
        return set(self.env.session.scalars(select(PageRow.id).where(PageRow.status == "confirmed")))

    def apply(self, op: tuple) -> tuple[str, Any]:
        """Run one operation; returns ``(kind, response or None)``."""
        kind = op[0]
        if kind == "upload":
            self.next_page = raw_page([raw_row(**spec) for spec in op[1]])
            self.upload_seed += 1
            response = self._call(
                "POST",
                "/pages",
                files={"file": ("p.png", png_bytes(64, 64, seed=self.upload_seed), "image/png")},
                data={"year": "2024"},
            )
            if response.status_code == 201:
                body = response.json()
                self.page_ids.append(body["page_id"])
                self.env.session.expire_all()
                rows = self.env.session.scalars(
                    select(PageRow).where(PageRow.page_id == body["page_id"]).order_by(PageRow.line_number)
                ).all()
                self.row_ids.extend(r.id for r in rows)
            return kind, response

        if kind == "import":
            # op[1]: one outcome per file: ("rows", specs) | ("empty", None) | ("fail", None)
            self.import_script = [
                raw_page([raw_row(**s) for s in specs])
                if how == "rows"
                else raw_page([])
                if how == "empty"
                else ReadError(kind="timeout")
                for how, specs in op[1]
            ]
            files = []
            for _ in op[1]:
                self.upload_seed += 1
                files.append(("files", ("p.png", png_bytes(64, 64, seed=1000 + self.upload_seed), "image/png")))
            response = self._call("POST", "/imports", files=files, data={"year": "2024"})
            if response.status_code == 202:
                self.import_ids.append(response.json()["import_id"])
            self.import_script = []
            self._refresh_ids()
            return kind, response
        if kind == "resume":
            import_id = self._pick(self.import_ids, op[1])
            if import_id is None:
                return kind, None
            self.next_page = raw_page([raw_row(**spec) for spec in op[2]])
            response = self._call("POST", f"/imports/{import_id}/resume")
            self._refresh_ids()
            return kind, response

        if kind == "confirm_all":
            page_id = self._pick(self.page_ids, op[1])
            if page_id is None:
                return kind, None
            return kind, self._call(
                "POST", f"/pages/{page_id}/confirm-all", json={"acknowledge_total_mismatch": op[2]}
            )
        if kind == "read":
            page_id = self._pick(self.page_ids, op[1])
            if page_id is None:
                return kind, None
            return kind, self._call("POST", f"/pages/{page_id}/read")

        row_id = self._pick(self.row_ids, op[1])
        if row_id is None:
            return kind, None
        self.env.session.expire_all()
        row = self.env.session.get(PageRow, row_id)
        base = f"/pages/{row.page_id}/rows/{row_id}"
        if kind == "edit":
            return kind, self._call("PATCH", base, json=op[2])
        if kind == "link":
            customers = self.customer_ids()
            target = self._pick(customers, op[2])
            if target is None:
                return kind, None
            return kind, self._call(
                "POST", f"{base}/customer", json={"action": "link", "customer_id": target, "save_alias": op[3]}
            )
        if kind == "create":
            return kind, self._call(
                "POST", f"{base}/customer", json={"action": "create_new", "name": op[2], "save_alias": False}
            )
        if kind in ("confirm", "reject", "restore"):
            return kind, self._call("POST", f"{base}/{kind}")
        if kind == "get":
            return kind, self._call("GET", base)
        raise AssertionError(f"unknown operation {kind!r}")

    def step(self, op: tuple) -> None:
        """Apply ``op`` and assert every balance invariant."""
        before = self.oracle_balances()
        rows_before = self.confirmed_row_ids()
        entries_before = self.confirmed_entries()
        kind, response = self.apply(op)
        entries_after = self.confirmed_entries()
        after = self.oracle_balances()

        created = [e for eid, e in entries_after.items() if eid not in entries_before]
        assert set(entries_before) <= set(entries_after), "a confirmed entry disappeared"

        expected = {cid: before.get(cid, 0) for cid in after}
        for e in created:
            expected[e.customer_id] += (1 if e.entry_type == "udhaar" else -1) * int(e.amount_paisa)

        if kind == "confirm":
            ok = response is not None and response.status_code == 200
            assert len(created) == (1 if ok else 0)
            self.confirm_successes += len(created)
        elif kind == "confirm_all":
            confirmed = response.json()["confirmed"] if response is not None and response.status_code == 200 else []
            assert len(created) == len(confirmed)
            self.confirm_successes += len(created)
        else:
            assert created == [], f"{kind} created an entry"
            if kind in ("import", "resume"):
                assert self.confirmed_row_ids() == rows_before, f"{kind} confirmed a row"

        assert after == expected, f"{kind}: balances moved by more than the created entries"
        assert after == self.independent_balances()
        # proposed/rejected rows never produce non-confirmed entries counting anywhere
        self.env.session.expire_all()
        for e in self.env.session.scalars(select(Entry)).all():
            if e.status != "confirmed":
                assert e.id not in entries_after


# --- strategies -------------------------------------------------------------------------


@st.composite
def row_specs(draw) -> dict[str, Any]:
    return {
        "date": draw(st.sampled_from(DATES)),
        "customer": draw(st.sampled_from(NAMES)),
        "item": draw(st.sampled_from(["Sugar", "Rice", "Tea"])),
        "amount_text": draw(st.one_of(st.none(), st.sampled_from(["50", "100", "1,250", "75"]))),
        "type": draw(st.one_of(st.none(), st.sampled_from(["udhaar", "jama"]))),
    }


edit_bodies = st.one_of(
    st.fixed_dictionaries({"amount_paisa": st.integers(1, 500_000)}),
    st.fixed_dictionaries({"type": st.sampled_from(["udhaar", "jama"])}),
    st.fixed_dictionaries({"customer": st.sampled_from(NAMES)}),
    st.fixed_dictionaries(
        {"amount_paisa": st.integers(1, 500_000), "type": st.sampled_from(["udhaar", "jama"])}
    ),
    st.fixed_dictionaries({"item": st.sampled_from(["Soap", "Oil"])}),
)

index = st.integers(0, 50)
import_files = st.one_of(
    st.tuples(st.just("rows"), st.lists(row_specs(), min_size=1, max_size=3)),
    st.tuples(st.just("empty"), st.none()),
    st.tuples(st.just("fail"), st.none()),
)
operations = st.one_of(
    st.tuples(st.just("upload"), st.lists(row_specs(), min_size=1, max_size=4)),
    st.tuples(st.just("import"), st.lists(import_files, min_size=1, max_size=3)),
    st.tuples(st.just("resume"), index, st.lists(row_specs(), min_size=1, max_size=3)),
    st.tuples(st.just("read"), index),
    st.tuples(st.just("get"), index),
    st.tuples(st.just("edit"), index, edit_bodies),
    st.tuples(st.just("link"), index, index, st.booleans()),
    st.tuples(st.just("create"), index, st.sampled_from(NAMES)),
    st.tuples(st.just("confirm"), index),
    st.tuples(st.just("confirm"), index),
    st.tuples(st.just("reject"), index),
    st.tuples(st.just("restore"), index),
    st.tuples(st.just("confirm_all"), index, st.booleans()),
)
seed_specs = st.lists(
    st.tuples(st.integers(0, 1), st.integers(1, 500_000), st.sampled_from(["udhaar", "jama"])),
    max_size=5,
)

_SETTINGS = settings(
    max_examples=40,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large],
)


@pytest.fixture(scope="module")
def work_dir(tmp_path_factory) -> Path:
    return tmp_path_factory.mktemp("balances_pbt")


# --- properties -------------------------------------------------------------------------


@_SETTINGS
@given(seed=seed_specs, ops=st.lists(operations, min_size=1, max_size=14))
def test_balances_equal_confirmed_entries_only(work_dir, seed, ops):
    base = work_dir / uuid.uuid4().hex
    try:
        with make_env() as env:
            harness = BalanceHarness(env, base)
            harness.seed_entries(seed)
            assert harness.oracle_balances() == harness.independent_balances()
            for op in ops:
                harness.step(op)
    finally:
        shutil.rmtree(base, ignore_errors=True)


@_SETTINGS
@given(seed=seed_specs, specs=st.lists(row_specs(), min_size=1, max_size=4), data=st.data())
def test_confirm_moves_balance_by_exactly_the_entry_amount(work_dir, seed, specs, data):
    """Upload, link every row to an existing customer, then confirm each one."""
    base = work_dir / uuid.uuid4().hex
    try:
        with make_env() as env:
            harness = BalanceHarness(env, base)
            harness.seed_entries(seed)
            # complete rows so they are confirmable
            full = [
                {**s, "amount_text": s["amount_text"] or "75", "type": s["type"] or "jama"} for s in specs
            ]
            harness.step(("upload", full))
            for i in range(len(harness.row_ids)):
                harness.step(("link", i, data.draw(index), False))
            for i in range(len(harness.row_ids)):
                harness.step(("confirm", i))
            assert harness.confirm_successes == len(harness.row_ids)
    finally:
        shutil.rmtree(base, ignore_errors=True)
