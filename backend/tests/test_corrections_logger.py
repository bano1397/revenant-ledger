"""Unit tests for Corrections_Logger (failure injection, collisions, safety)."""
import json
import re
import uuid
from datetime import datetime, timezone

import pytest

from app.services.corrections_logger import (
    CorrectionInput,
    CorrectionLogError,
    CorrectionsLogger,
)
from tests.helpers.builders import png_bytes

FIXED_NOW = datetime(2025, 11, 3, 9, 5, 7, tzinfo=timezone.utc)


def make_input(ai_value="500") -> CorrectionInput:
    return CorrectionInput(
        page_id="p1",
        page_number=1,
        row_id="r1",
        line_number=2,
        field="amount_paisa",
        ai_value=ai_value,
        corrected_value=60000,
        previous_value=None,
        bbox={"x_min": 0.1, "y_min": 0.1, "x_max": 0.6, "y_max": 0.4},
        crop_url="/pages/p1/rows/r1/crop",
        model_used="gemini-test",
    )


def make_logger(directory, **kw) -> CorrectionsLogger:
    return CorrectionsLogger(directory, clock=lambda: FIXED_NOW, **kw)


def visible(directory):
    return sorted(p.name for p in directory.iterdir())


def assert_failed_notice(outcome):
    assert outcome.correction_id is None
    n = outcome.notice
    assert n["code"] == "CORRECTION_LOG_FAILED"
    assert n["message"].strip()
    assert re.search(r"[\u0600-\u06FF]", n["message_ur"])


def test_success_writes_png_and_json_and_creates_directory(tmp_path):
    target = tmp_path / "a" / "b" / "corrections"
    outcome = make_logger(target).log_correction(make_input(), png_bytes())
    assert outcome.notice is None
    cid = outcome.correction_id
    assert visible(target) == [f"{cid}.json", f"{cid}.png"]
    record = json.loads((target / f"{cid}.json").read_text(encoding="utf-8"))
    assert record["correction_id"] == cid
    assert record["crop_file"] == f"{cid}.png"
    assert (target / f"{cid}.png").read_bytes().startswith(b"\x89PNG")


def test_timestamp_format(tmp_path):
    outcome = make_logger(tmp_path).log_correction(make_input(), png_bytes())
    record = json.loads((tmp_path / f"{outcome.correction_id}.json").read_text("utf-8"))
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", record["corrected_at"])
    assert record["corrected_at"] == "2025-11-03T09:05:07Z"


def test_ai_value_null_is_kept(tmp_path):
    outcome = make_logger(tmp_path).log_correction(make_input(ai_value=None), png_bytes())
    record = json.loads((tmp_path / f"{outcome.correction_id}.json").read_text("utf-8"))
    assert "ai_value" in record and record["ai_value"] is None


def test_record_has_no_secrets_or_image_bytes(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "SECRET-KEY-VALUE-123")
    image = png_bytes()
    outcome = make_logger(tmp_path).log_correction(make_input(), image)
    text = (tmp_path / f"{outcome.correction_id}.json").read_text("utf-8")
    assert "SECRET-KEY-VALUE-123" not in text
    assert "GEMINI_API_KEY" not in text
    assert "PNG" not in text and "base64" not in text.lower()


def test_unwritable_directory_gives_notice(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    outcome = make_logger(blocker / "corrections").log_correction(make_input(), png_bytes())
    assert_failed_notice(outcome)


def test_png_failure_writes_no_json_and_gives_notice(tmp_path, monkeypatch):
    def boom(root, final, content):
        raise OSError("disk full")

    monkeypatch.setattr(CorrectionsLogger, "_publish", staticmethod(boom))
    outcome = make_logger(tmp_path).log_correction(make_input(), png_bytes())
    assert_failed_notice(outcome)
    assert visible(tmp_path) == []


def test_json_failure_removes_png_and_gives_notice(tmp_path, monkeypatch):
    real = CorrectionsLogger._publish

    def flaky(root, final, content):
        if final.suffix == ".json":
            raise OSError("disk full")
        real(root, final, content)

    monkeypatch.setattr(CorrectionsLogger, "_publish", staticmethod(flaky))
    outcome = make_logger(tmp_path).log_correction(make_input(), png_bytes())
    assert_failed_notice(outcome)
    assert visible(tmp_path) == []


def test_missing_image_gives_notice_and_writes_nothing(tmp_path):
    outcome = make_logger(tmp_path).log_correction(make_input(), None)
    assert_failed_notice(outcome)
    assert visible(tmp_path) == []


def test_undecodable_image_gives_notice(tmp_path):
    outcome = make_logger(tmp_path).log_correction(make_input(), b"not an image")
    assert_failed_notice(outcome)
    assert visible(tmp_path) == []


def test_collision_leaves_existing_files_untouched(tmp_path):
    taken = uuid.UUID(int=1)
    fresh = uuid.UUID(int=2)
    (tmp_path / f"{taken}.png").write_bytes(b"old-png")
    (tmp_path / f"{taken}.json").write_bytes(b"old-json")
    ids = iter([taken, fresh])
    logger_ = make_logger(tmp_path, uuid_factory=lambda: next(ids))
    outcome = logger_.log_correction(make_input(), png_bytes())
    assert outcome.correction_id == str(fresh)
    assert (tmp_path / f"{taken}.png").read_bytes() == b"old-png"
    assert (tmp_path / f"{taken}.json").read_bytes() == b"old-json"
    assert (tmp_path / f"{fresh}.json").exists()


def test_partial_collision_on_png_only_is_skipped(tmp_path):
    taken = uuid.UUID(int=1)
    fresh = uuid.UUID(int=2)
    (tmp_path / f"{taken}.png").write_bytes(b"old-png")
    ids = iter([taken, fresh])
    outcome = make_logger(tmp_path, uuid_factory=lambda: next(ids)).log_correction(
        make_input(), png_bytes()
    )
    assert outcome.correction_id == str(fresh)
    assert (tmp_path / f"{taken}.png").read_bytes() == b"old-png"
    assert not (tmp_path / f"{taken}.json").exists()


def test_all_ids_colliding_gives_notice_and_keeps_files(tmp_path):
    taken = uuid.UUID(int=1)
    (tmp_path / f"{taken}.png").write_bytes(b"old-png")
    (tmp_path / f"{taken}.json").write_bytes(b"old-json")
    outcome = make_logger(tmp_path, uuid_factory=lambda: taken).log_correction(
        make_input(), png_bytes()
    )
    assert_failed_notice(outcome)
    assert (tmp_path / f"{taken}.png").read_bytes() == b"old-png"
    assert (tmp_path / f"{taken}.json").read_bytes() == b"old-json"


@pytest.mark.parametrize("bad_id", ["../escape", "sub/../../escape", "/abs/escape"])
def test_crafted_id_cannot_escape_directory(tmp_path, bad_id):
    base = tmp_path / "corrections"
    logger_ = make_logger(base, uuid_factory=lambda: bad_id)
    with pytest.raises(CorrectionLogError):
        logger_.write(make_input(), png_bytes())
    outcome = logger_.log_correction(make_input(), png_bytes())
    assert_failed_notice(outcome)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["corrections"]
    assert list(base.iterdir()) == []


def test_failure_notice_and_logs_do_not_leak_values(tmp_path, caplog):
    secret = "VERY-PRIVATE-NAME"
    with caplog.at_level("DEBUG"):
        outcome = make_logger(tmp_path).log_correction(make_input(ai_value=secret), None)
    assert secret not in json.dumps(outcome.notice, ensure_ascii=False)
    assert secret not in caplog.text
