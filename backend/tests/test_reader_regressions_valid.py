"""Non-live checks for the correction -> regression pipeline (no network, no key)."""

from __future__ import annotations

import importlib
import json
import shutil
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND / "scripts"))
import promote_corrections as pc  # noqa: E402

REG_DIR = BACKEND / "tests" / "reader_regressions"
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
GENERATED = sorted(REG_DIR.glob("test_reg_*.py"))


def _write_correction(directory: Path, cid: str, ai, fixed, field="item") -> None:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f"{cid}.png").write_bytes(PNG_MAGIC + b"fake")
    record = {
        "correction_id": cid,
        "field": field,
        "ai_value": ai,
        "corrected_value": fixed,
        "crop_file": f"{cid}.png",
    }
    (directory / f"{cid}.json").write_text(json.dumps(record, ensure_ascii=False))


def test_at_least_one_generated_regression_exists() -> None:
    assert GENERATED, "expected the sample regression to be generated"


@pytest.mark.parametrize("path", GENERATED, ids=lambda p: p.stem)
def test_generated_regression_is_valid(path: Path) -> None:
    module = importlib.import_module(f"tests.reader_regressions.{path.stem}")
    case = module.CASE
    assert set(case) == {"correction_id", "field", "ai_value", "corrected_value", "crop"}
    assert case["field"] in pc.FIELDS
    expected_type = int if case["field"] == "amount_paisa" else str
    assert type(case["corrected_value"]) is expected_type
    assert case["ai_value"] is None or type(case["ai_value"]) is expected_type
    assert case["correction_id"].replace("-", "_") in path.stem
    crop = REG_DIR / case["crop"]
    assert crop.is_file() and crop.read_bytes().startswith(PNG_MAGIC)
    test_fn = next(n for n in dir(module) if n.startswith("test_reader_regression_"))
    marks = {m.name: m for m in getattr(getattr(module, test_fn), "pytestmark", [])}
    assert "live" in marks and "skipif" in marks
    assert "GEMINI_API_KEY" in marks["skipif"].kwargs["reason"]


def test_promote_is_idempotent_and_generates_valid_file(tmp_path: Path) -> None:
    src, tests = tmp_path / "corrections", tmp_path / "reg"
    cid = "11111111-2222-3333-4444-555555555555"
    _write_correction(src, cid, "دودھ ۲ دن", "دودھ ۷ دن")
    steering = tmp_path / "steering.md"
    created, rules, problems = pc.run(src, tests, steering, 3)
    assert (created, rules, problems) == ([cid], [], [])
    generated = tests / f"test_reg_{cid.replace('-', '_')}.py"
    compile(generated.read_text(encoding="utf-8"), str(generated), "exec")
    assert (tests / "crops" / f"{cid}.png").read_bytes().startswith(PNG_MAGIC)
    assert pc.run(src, tests, steering, 3)[0] == []


def test_bad_record_is_reported_not_raised(tmp_path: Path) -> None:
    src = tmp_path / "corrections"
    _write_correction(src, "aaaaaaaa-0000-0000-0000-000000000001", "1", "2", field="bogus")
    created, _, problems = pc.run(src, tmp_path / "reg", tmp_path / "s.md", 3)
    assert created == [] and len(problems) == 1


def test_repeated_mixup_appends_rule_once(tmp_path: Path) -> None:
    src, steering = tmp_path / "corrections", tmp_path / "steering.md"
    shutil.copyfile(
        BACKEND.parent / ".kiro" / "steering" / "urdu-and-numbers.md", steering
    )
    before = steering.read_text(encoding="utf-8")
    for i, (ai, fixed) in enumerate([("۲ کلو", "۷ کلو"), ("۱۲۰", "۱۷۰"), ("2", "7")], 1):
        _write_correction(src, f"bbbbbbbb-0000-0000-0000-00000000000{i}", ai, fixed)
    # Two Urdu 7->2 fixes are below the threshold.
    assert pc.append_rules(
        [pc.load_record(p) for p in sorted(src.glob("*.json"))[:2]], steering
    ) == []
    assert steering.read_text(encoding="utf-8") == before
    # A third Urdu fix crosses it.
    _write_correction(src, "bbbbbbbb-0000-0000-0000-000000000009", "۲", "۷")
    records = [pc.load_record(p) for p in sorted(src.glob("*.json"))]
    assert pc.append_rules(records, steering) == ["<!-- auto-rule:urdu:2->7 -->"]
    text = steering.read_text(encoding="utf-8")
    assert text.startswith(before) and pc.RULES_HEADING in text and "۷" in text
    # The Western-digit 2->7 fix (count 1) produced no rule, and re-running adds nothing.
    assert "auto-rule:western" not in text
    assert pc.append_rules(records, steering) == []
    assert text.count("auto-rule:urdu:2->7") == 1
