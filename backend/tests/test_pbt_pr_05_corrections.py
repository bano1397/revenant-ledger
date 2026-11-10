"""PBT-PR-5 / Property 7: Corrections follow real changes only.

Uploads a one-row page with a scripted ``FakeReader`` (some cells unclear), then
runs a random sequence of ``PATCH /pages/{id}/rows/{row_id}`` requests (valid,
repeated, rejected, edits to unclear fields). After every request the number of
Correction_Records (JSON + PNG pairs) and ``page_row.update`` audits equals the
number of fields whose Current_Value really changed, and each record carries the
AI_Value (null when unclear), the previous value, the corrected value, the crop
file/URL and the model used.

**Validates: Requirements 3.13, 3.14, 7.1, 7.2, 7.15**
"""
from __future__ import annotations

import json
import shutil
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings, strategies as st
from sqlalchemy import select

from app import dependencies as deps
from app.main import app
from app.models.audit import AuditRecord
from app.services.corrections_logger import CorrectionInput, CorrectionsLogger
from app.services.image_store import LocalImageStore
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
FIELDS = ("date", "customer", "item", "amount_paisa", "type")
VALID = {
    "date": ["2024-11-05", "2024-12-01"],
    "customer": ["Ali", "Sara"],
    "item": ["Sugar", "Tea"],
    "amount_paisa": [10000, 5000, 250],
    "type": ["udhaar", "jama"],
}
INVALID = {
    "date": ["garbage", "2024-13-45"],
    "customer": ["", "   "],
    "item": [None],
    "amount_paisa": [0, -5, 1.5, "abc", None],
    "type": ["maybe", "", None],
}


@st.composite
def initial_rows(draw):
    """Each cell is readable or unclear (text None); readable values may match VALID."""
    return raw_row(
        date=draw(st.sampled_from([None, "2024-11-05"])),
        customer=draw(st.sampled_from([None, "Ali"])),
        item=draw(st.sampled_from([None, "Sugar"])),
        amount_text=draw(st.sampled_from([None, "100"])),
        type=draw(st.sampled_from([None, "udhaar"])),
    )


@st.composite
def patch_bodies(draw):
    names = draw(st.lists(st.sampled_from(FIELDS), unique=True, min_size=0, max_size=5))
    body: dict = {}
    ok = bool(names)
    for name in names:
        if draw(st.integers(0, 5)) == 0:
            body[name] = draw(st.sampled_from(INVALID[name]))
            ok = False
        else:
            body[name] = draw(st.sampled_from(VALID[name]))
    if draw(st.integers(0, 15)) == 0:
        body["bogus"] = 1
        ok = False
    return body, ok


@pytest.fixture(scope="module")
def work_dir(tmp_path_factory) -> Path:
    return tmp_path_factory.mktemp("pr05")


class Rig:
    def __init__(self, base: Path, env, row, logger_cls=CorrectionsLogger):
        self.cfg = make_settings(base)
        self.store = LocalImageStore(self.cfg.page_image_dir)
        self.logger = logger_cls(self.cfg.corrections_dir)
        self.env = env
        self.factory = FakeReaderFactory({PRIMARY_TEST_MODEL: [raw_page([row])]})
        self.overrides = {
            deps.get_settings: lambda: self.cfg,
            deps.get_image_store: lambda: self.store,
            deps.get_reader_factory: lambda: self.factory,
            deps.get_sleeper: lambda: RecordingSleeper(),
            deps.get_corrections_logger: lambda: self.logger,
            deps.get_session_factory: lambda: env.session_factory,
        }
        self.client = TestClient(app)

    def __enter__(self):
        app.dependency_overrides.update(self.overrides)
        return self

    def __exit__(self, *exc):
        for dependency in self.overrides:
            app.dependency_overrides.pop(dependency, None)

    def upload(self) -> dict:
        files = {"file": ("page.png", IMAGE, "image/png")}
        resp = self.client.post("/pages", files=files, data={"year": "2024"})
        assert resp.status_code == 201, resp.text
        return resp.json()

    def records(self) -> dict[str, dict]:
        directory = self.cfg.corrections_dir
        if not directory.exists():
            return {}
        return {p.stem: json.loads(p.read_text("utf-8")) for p in directory.glob("*.json")}

    def audits(self, row_id: str) -> int:
        self.env.session.expire_all()
        rows = self.env.session.scalars(
            select(AuditRecord).where(
                AuditRecord.action_type == "page_row.update", AuditRecord.record_id == row_id
            )
        ).all()
        return len(rows)


def _check_record(rig, rec, page, row_id, line, field, ai, previous, new):
    cid = rec["correction_id"]
    assert rec["page"]["page_id"] == page["page_id"]
    assert rec["row"] == {"row_id": row_id, "line_number": line}
    assert rec["field"] == field
    assert rec["ai_value"] == ai
    assert rec["previous_value"] == previous
    assert rec["corrected_value"] == new
    assert rec["crop_file"] == f"{cid}.png"
    assert (rig.cfg.corrections_dir / rec["crop_file"]).is_file()
    assert rec["crop_url"] == f"/pages/{page['page_id']}/rows/{row_id}/crop"
    assert rec["model_used"] == PRIMARY_TEST_MODEL


@settings(
    max_examples=12,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large],
)
@given(row=initial_rows(), bodies=st.lists(patch_bodies(), min_size=1, max_size=6))
def test_corrections_follow_real_changes_only(work_dir, row, bodies):
    base = work_dir / uuid.uuid4().hex
    try:
        with make_env() as env, Rig(base, env, row) as rig:
            page = rig.upload()
            row_read = page["rows"][0]
            row_id, line = row_read["row_id"], row_read["line_number"]
            url = f"/pages/{page['page_id']}/rows/{row_id}"
            current = {f: row_read["fields"][f]["current"] for f in FIELDS}
            ai = {f: row_read["fields"][f]["ai"] for f in FIELDS}
            for f in FIELDS:  # unclear fields have a null AI_Value
                assert (ai[f] is None) == row_read["fields"][f]["unclear"]
            seen: set[str] = set()
            total_audits = 0

            def step(body, ok):
                nonlocal total_audits
                resp = rig.client.patch(url, json=body)
                after = rig.records()
                new_ids = set(after) - seen
                assert set(after) >= seen  # nothing removed or rewritten
                if not ok:
                    assert resp.status_code in (409, 422), resp.text
                    assert not new_ids
                    assert rig.audits(row_id) == total_audits
                    return
                assert resp.status_code == 200, resp.text
                changed = [f for f in FIELDS if f in body and body[f] != current[f]]
                assert len(new_ids) == len(changed)
                assert rig.audits(row_id) == total_audits + len(changed)
                assert resp.json()["notices"] == []
                by_field = {after[i]["field"]: after[i] for i in new_ids}
                assert sorted(by_field) == sorted(changed)
                for f in changed:
                    _check_record(
                        rig, by_field[f], page, row_id, line, f, ai[f], current[f], body[f]
                    )
                    current[f] = body[f]
                total_audits += len(changed)
                seen.update(new_ids)
                for f in FIELDS:
                    assert resp.json()["fields"][f]["current"] == current[f]
                    assert resp.json()["fields"][f]["ai"] == ai[f]

            for body, ok in bodies:
                step(body, ok)
            # Repeating the last valid request is a pure no-op
            valid = [b for b, ok in bodies if ok]
            if valid:
                step(valid[-1], True)

            # A rejected row refuses edits: nothing is written
            assert rig.client.post(f"{url}/reject").status_code == 200
            rejected = rig.client.patch(url, json={"amount_paisa": 777})
            assert rejected.status_code == 409
            assert rig.records().keys() == seen
            assert rig.audits(row_id) == total_audits
    finally:
        shutil.rmtree(base, ignore_errors=True)


# --- unit tests -------------------------------------------------------------------------


def test_unclear_field_edit_writes_null_ai_value(work_dir):
    base = work_dir / uuid.uuid4().hex
    try:
        with make_env() as env, Rig(base, env, raw_row(amount_text=None)) as rig:
            page = rig.upload()
            r = page["rows"][0]
            assert r["fields"]["amount_paisa"]["unclear"] is True
            resp = rig.client.patch(
                f"/pages/{page['page_id']}/rows/{r['row_id']}", json={"amount_paisa": 4200}
            )
            assert resp.status_code == 200 and resp.json()["notices"] == []
            (rec,) = rig.records().values()
            assert rec["ai_value"] is None and rec["previous_value"] is None
            assert rec["corrected_value"] == 4200
    finally:
        shutil.rmtree(base, ignore_errors=True)


class _CommitCheckingLogger(CorrectionsLogger):
    """Records whether the edit transaction was already committed at write time."""

    in_transaction: list[bool] = []

    def write(self, data: CorrectionInput, crop_png: bytes) -> str:
        type(self).in_transaction.append(self._probe.in_transaction())
        return super().write(data, crop_png)


def test_corrections_are_written_after_the_edit_commits(work_dir):
    base = work_dir / uuid.uuid4().hex
    try:
        with make_env() as env:
            _CommitCheckingLogger.in_transaction = []
            with Rig(base, env, raw_row(), _CommitCheckingLogger) as rig:
                rig.logger._probe = env.session
                page = rig.upload()
                r = page["rows"][0]
                resp = rig.client.patch(
                    f"/pages/{page['page_id']}/rows/{r['row_id']}",
                    json={"amount_paisa": 4200, "type": "jama"},
                )
                assert resp.status_code == 200
                assert _CommitCheckingLogger.in_transaction == [False, False]
    finally:
        shutil.rmtree(base, ignore_errors=True)


def test_log_failure_returns_notice_and_keeps_the_edit(work_dir):
    base = work_dir / uuid.uuid4().hex
    try:
        with make_env() as env, Rig(base, env, raw_row()) as rig:
            page = rig.upload()
            r = page["rows"][0]
            rig.cfg.corrections_dir.parent.mkdir(parents=True, exist_ok=True)
            rig.cfg.corrections_dir.write_text("not a directory")  # logging must fail
            resp = rig.client.patch(
                f"/pages/{page['page_id']}/rows/{r['row_id']}", json={"amount_paisa": 4200}
            )
            assert resp.status_code == 200, resp.text
            body = resp.json()
            assert [n["code"] for n in body["notices"]] == ["CORRECTION_LOG_FAILED"]
            assert body["fields"]["amount_paisa"]["current"] == 4200
            assert rig.audits(r["row_id"]) == 1
            got = rig.client.get(f"/pages/{page['page_id']}/rows/{r['row_id']}").json()
            assert got["fields"]["amount_paisa"]["current"] == 4200
    finally:
        if base.exists():
            shutil.rmtree(base, ignore_errors=True)
