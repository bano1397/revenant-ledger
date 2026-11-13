"""Fixture_Recorder live-read timeout (Requirements 20.15, 20.16). No Gemini call."""
from __future__ import annotations

import argparse
import importlib.util
import os
import sys
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "frontend" / "scripts" / "record-demo-fixture.py"
ENV = "READER_TIMEOUT_SECONDS"


def _load_recorder() -> ModuleType:
    spec = importlib.util.spec_from_file_location("record_demo_fixture", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # the dataclass decorator looks the module up
    spec.loader.exec_module(module)
    return module


recorder = _load_recorder()


@pytest.mark.parametrize("raw", [None, "", "   "])
def test_unset_or_blank_gives_90_seconds(monkeypatch: pytest.MonkeyPatch, raw: str | None) -> None:
    if raw is None:
        monkeypatch.delenv(ENV, raising=False)
    else:
        monkeypatch.setenv(ENV, raw)
    assert recorder.recorder_timeout_seconds() == 90.0


@pytest.mark.parametrize(("raw", "expected"), [("120", 120.0), (" 7.5 ", 7.5), ("0.5", 0.5)])
def test_valid_value_is_used(monkeypatch: pytest.MonkeyPatch, raw: str, expected: float) -> None:
    monkeypatch.setenv(ENV, raw)
    assert recorder.recorder_timeout_seconds() == expected


@pytest.mark.parametrize("raw", ["0", "-5", "abc", "nan", "inf", "-inf", "1e999"])
def test_invalid_value_stops_naming_the_variable(
    monkeypatch: pytest.MonkeyPatch, raw: str
) -> None:
    monkeypatch.setenv(ENV, raw)
    with pytest.raises(recorder.RecorderError, match=ENV):
        recorder.recorder_timeout_seconds()


@pytest.mark.parametrize(("value", "text"), [(90.0, "90"), (120.0, "120"), (7.5, "7.5")])
def test_format_seconds(value: float, text: str) -> None:
    assert recorder.format_seconds(value) == text


def _live_args(photo: Path) -> argparse.Namespace:
    return argparse.Namespace(
        yes_fictional=True,
        photo=[str(photo)],
        sample_only=False,
        out="unused.json",
        assets_dir="unused",
    )


def test_invalid_value_fails_before_any_read(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    photo = tmp_path / "page.png"
    photo.write_bytes(b"not read")
    monkeypatch.setenv(ENV, "soon")

    def no_read(*_: object) -> None:
        raise AssertionError("a read was attempted")

    monkeypatch.setattr(recorder, "run_live", no_read)
    monkeypatch.setattr(recorder, "load_sample_states", no_read)
    with pytest.raises(recorder.RecorderError, match=ENV):
        recorder.record_fixture(_live_args(photo))


def test_run_live_sets_timeout_before_the_backend_starts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "placeholder-not-a-key")
    monkeypatch.setenv(ENV, "")
    monkeypatch.setenv(recorder.READER_MODEL_ENV_VAR, "")
    seen: dict[str, str | None] = {}

    class StopBeforeBackend(Exception):
        pass

    def sandbox_probe(_directory: Path) -> None:
        seen["timeout"] = os.environ.get(ENV)
        raise StopBeforeBackend

    monkeypatch.setattr(recorder, "Sandbox", sandbox_probe)
    with pytest.raises(StopBeforeBackend):
        recorder.run_live(Path("unused.png"), recorder.dt.date(2026, 1, 1))
    assert seen["timeout"] == "90"


def test_help_mentions_the_variable_and_default() -> None:
    text = " ".join(recorder.build_parser().format_help().split())  # ignore line wrapping
    assert ENV in text
    assert "90 seconds" in text


# --------------------------------------------------------------------------
# Task 15.8: the earlier-history page with a live-shaped read (Requirements
# 20.15, 20.17, 20.18). The real Backend runs in-process with FakeReaderFactory.
# --------------------------------------------------------------------------
from ghost_reader.readers.base import RawCell, RawPage, RawRow  # noqa: E402

from app import database, dependencies  # noqa: E402
from tests.helpers import (  # noqa: E402
    PRIMARY_TEST_MODEL,
    FakeReaderFactory,
    RecordingSleeper,
    raw_page,
    raw_row,
)

TODAY = recorder.dt.date(2026, 10, 1)


def _row(cells: dict[str, RawCell] | None = None, **values: str | None) -> RawRow:
    """A raw_row read with `medium` confidence, as a live read often reports."""
    row = raw_row(confidence="medium", **values)
    return row.model_copy(update={"cells": {**row.cells, **(cells or {})}})


def _live_shaped_page(*, all_incomplete: bool = False) -> RawPage:
    """Same fictional page as page3_english: medium confidence, a low and an unclear field."""
    unreadable = {"amount": RawCell(text="1?0", confidence="low")}  # parses to unclear
    lines = [
        _row(date="01/09", customer="Hamza", item="Rice", amount_text="1450", type="udhaar"),
        _row(
            {"customer": RawCell(text="Ayesha", confidence="low")},
            date="03/09", customer="Ayesha", item="Milk", amount_text="1890", type="udhaar",
        ),
        _row(
            {"item": RawCell(text=None, confidence="low")},  # the overwritten "eggs 2" line
            date="06/09", customer="Hamza", item=None, amount_text="1000", type="jama",
        ),
        _row(unreadable, date="09/09", customer="Imran", item="Oil", amount_text=None,
             type="udhaar"),
    ]
    if all_incomplete:
        lines = [_row(unreadable, date=r.cells["date"].text, customer=r.cells["customer"].text,
                      item="Tea", amount_text=None, type="udhaar") for r in lines]
    return raw_page(lines)


@pytest.fixture
def sandbox(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    # Sandbox writes these to os.environ; setenv first so monkeypatch restores them.
    for name in ("DATABASE_URL", "PAGE_IMAGE_DIR", "CORRECTIONS_DIR"):
        monkeypatch.setenv(name, "")
    monkeypatch.setattr(dependencies, "_runner", None)  # no runner from an earlier test
    original_bind = database.SessionLocal.kw.get("bind")
    box = recorder.Sandbox(tmp_path)
    try:
        yield box
    finally:
        box.close()
        database.SessionLocal.configure(bind=original_bind)
        monkeypatch.setattr(dependencies, "_runner", None)


def _use_pages(box, demo: RawPage, history: RawPage) -> None:
    factory = FakeReaderFactory({PRIMARY_TEST_MODEL: [demo, history]})
    box.use_fake_reader(factory, RecordingSleeper())


def test_live_shaped_history_page_gives_confirmed_entries(sandbox) -> None:
    page = _live_shaped_page()
    _use_pages(sandbox, page, page)

    parts, _assets = recorder.record(sandbox, recorder.DEFAULT_PHOTO, TODAY)

    history_pages = [
        page
        for page in sandbox.client.get("/pages").json()["items"]
        if page["page_id"] != parts["page"]["page_id"]
    ]
    assert len(history_pages) == 1
    rows = sandbox.client.get(f"/pages/{history_pages[0]['page_id']}/rows").json()["items"]
    status = {row["line_number"]: row["status"] for row in rows}
    # Every complete row is confirmed although none was eligible for confirm-all;
    # the line with the unreadable amount stays unconfirmed.
    assert not any(row["eligible_for_confirm_all"] for row in rows if row["status"] == "proposed")
    assert [status[n] for n in (1, 2, 3, 4)] == ["confirmed"] * 3 + ["proposed"]
    amounts = sorted(entry["amount_paisa"] for entry in parts["entries"])
    assert amounts == [100_000, 145_000, 189_000]  # Backend values, nothing invented
    assert parts["errors"]  # later steps ran on the confirmed history rows


def test_history_page_without_confirmable_row_names_step_and_reasons(sandbox) -> None:
    _use_pages(sandbox, _live_shaped_page(), _live_shaped_page(all_incomplete=True))

    with pytest.raises(recorder.RecorderError) as caught:
        recorder.record(sandbox, recorder.DEFAULT_PHOTO, TODAY)

    message = str(caught.value)
    assert message.startswith("step 2 (earlier-history page): no row could be confirmed")
    for line in (1, 2, 3, 4):
        assert f"line {line}: status=proposed, missing_fields=['amount_paisa']" in message
    assert "unclear=['amount_paisa']" in message
    assert "amount_paisa=low" in message and "date=medium" in message
    assert "link_status=shopkeeper" in message
    assert "confirm: not attempted (incomplete)" in message
    assert "AIza" not in message
