"""Promote reviewer corrections into reader regression tests and steering rules.

Run from the repo root:

    backend/.venv/bin/python backend/scripts/promote_corrections.py

For every ``backend/corrections/<id>.json`` that has no regression yet it
  1. copies the crop PNG (``crop_file``) to ``backend/tests/reader_regressions/crops/``
  2. writes ``backend/tests/reader_regressions/test_reg_<id>.py`` (live test,
     skipped when GEMINI_API_KEY is unset).
Then it scans all corrections for repeated digit mix-ups (for example Urdu 7
read as 2). Once a mix-up has been corrected in ``--threshold`` (default 3)
or more distinct corrections, one rule is appended to
``.kiro/steering/urdu-and-numbers.md``. Every step is idempotent.

Standard library only. Record values (ai/corrected) are written as data, never
executed. No secrets or image bytes are logged.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from collections import defaultdict
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent
DEFAULT_CORRECTIONS = BACKEND / "corrections"
DEFAULT_TESTS = BACKEND / "tests" / "reader_regressions"
DEFAULT_STEERING = REPO / ".kiro" / "steering" / "urdu-and-numbers.md"

FIELDS = ("date", "customer", "item", "amount_paisa", "type")
ID_RE = re.compile(r"[0-9a-fA-F-]{8,64}")
THRESHOLD = 3
RULES_HEADING = "## Learned from corrections"
EASTERN = "۰۱۲۳۴۵۶۷۸۹"
ARABIC_INDIC = "٠١٢٣٤٥٦٧٨٩"

TEST_TEMPLATE = '''"""Reader regression generated from correction {cid}.

Feeds the saved crop to the reader and expects the reviewer's corrected value.
Live test: skipped when GEMINI_API_KEY is not set. Do not edit by hand.
"""

import os

import pytest

from tests.reader_regressions.runner import assert_reader_gets_corrected_value

CASE = {case}


@pytest.mark.live
@pytest.mark.skipif(
    not os.environ.get("GEMINI_API_KEY"), reason="GEMINI_API_KEY is not set"
)
def test_reader_regression_{ident}() -> None:
    assert_reader_gets_corrected_value(CASE)
'''


class CorrectionError(ValueError):
    """A correction record is unusable."""


# ----------------------------------------------------------------- loading


def load_record(path: Path) -> dict:
    record = json.loads(path.read_text(encoding="utf-8"))
    cid = record.get("correction_id")
    if not isinstance(cid, str) or not ID_RE.fullmatch(cid):
        raise CorrectionError(f"{path.name}: bad correction_id")
    if record.get("field") not in FIELDS:
        raise CorrectionError(f"{path.name}: unknown field")
    corrected = record.get("corrected_value")
    if isinstance(corrected, bool) or not isinstance(corrected, (str, int)):
        raise CorrectionError(f"{path.name}: corrected_value must be str or int")
    crop = record.get("crop_file")
    if crop != f"{cid}.png":
        raise CorrectionError(f"{path.name}: crop_file must be '<correction_id>.png'")
    return record


def case_from_record(record: dict) -> dict:
    cid = record["correction_id"]
    return {
        "correction_id": cid,
        "field": record["field"],
        "ai_value": record.get("ai_value"),
        "corrected_value": record["corrected_value"],
        "crop": f"crops/{cid}.png",
    }


# --------------------------------------------------------------- promoting


def promote(record_path: Path, corrections_dir: Path, tests_dir: Path) -> str | None:
    """Create the regression for one record. Returns the id, or None if it exists."""
    record = load_record(record_path)
    cid = record["correction_id"]
    ident = cid.replace("-", "_")
    test_path = tests_dir / f"test_reg_{ident}.py"
    if test_path.exists():
        return None
    source_png = corrections_dir / record["crop_file"]
    if not source_png.is_file():
        raise CorrectionError(f"{record_path.name}: crop PNG is missing")
    crops = tests_dir / "crops"
    crops.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source_png, crops / f"{cid}.png")
    case_text = json.dumps(case_from_record(record), ensure_ascii=False, indent=4)
    test_path.write_text(
        TEST_TEMPLATE.format(cid=cid, ident=ident, case=case_text), encoding="utf-8"
    )
    return cid


# ------------------------------------------------------------- mistake rules


def _digit(ch: str) -> tuple[str, str] | None:
    """Return (script, western digit) for a digit character, else None."""
    if ch in EASTERN:
        return "urdu", str(EASTERN.index(ch))
    if ch in ARABIC_INDIC:
        return "urdu", str(ARABIC_INDIC.index(ch))
    if ch in "0123456789":
        return "western", ch
    return None


def digit_mixups(record: dict) -> set[tuple[str, str, str]]:
    """Digit substitutions (script, read_as, should_be) in one correction."""
    ai, fixed = record.get("ai_value"), record.get("corrected_value")
    if ai is None:
        return set()
    ai_text, fixed_text = str(ai), str(fixed)
    if len(ai_text) != len(fixed_text):
        return set()
    found: set[tuple[str, str, str]] = set()
    for a, b in zip(ai_text, fixed_text):
        if a == b:
            continue
        da, db = _digit(a), _digit(b)
        if da and db:
            script = "urdu" if "urdu" in (da[0], db[0]) else "western"
            found.add((script, da[1], db[1]))
    return found


def count_mixups(records: list[dict]) -> dict[tuple[str, str, str], int]:
    counts: dict[tuple[str, str, str], int] = defaultdict(int)
    seen_ids: set[str] = set()
    for record in records:
        cid = record["correction_id"]
        if cid in seen_ids:
            continue
        seen_ids.add(cid)
        for key in digit_mixups(record):
            counts[key] += 1
    return dict(counts)


def _marker(key: tuple[str, str, str]) -> str:
    script, read_as, should_be = key
    return f"<!-- auto-rule:{script}:{read_as}->{should_be} -->"


def _rule_text(key: tuple[str, str, str], count: int) -> str:
    script, read_as, should_be = key
    glyph = (
        (EASTERN[int(read_as)], EASTERN[int(should_be)])
        if script == "urdu"
        else (read_as, should_be)
    )
    label = "Urdu digit" if script == "urdu" else "digit"
    return (
        f"- {_marker(key)} The reader read the {label} {glyph[1]} ({should_be}) as "
        f"{glyph[0]} ({read_as}) in {count} reviewer corrections. When a digit looks "
        f"like {glyph[0]} or {glyph[1]}, compare its shape carefully, never guess, "
        f"and mark the field \"unclear\" with confidence \"low\" if still ambiguous."
    )


def append_rules(
    records: list[dict], steering_file: Path, threshold: int = THRESHOLD
) -> list[str]:
    """Append a rule per mix-up seen >= threshold times. Returns appended markers."""
    text = steering_file.read_text(encoding="utf-8") if steering_file.exists() else ""
    appended: list[str] = []
    new_lines: list[str] = []
    for key, count in sorted(count_mixups(records).items()):
        if count < threshold or _marker(key) in text:
            continue
        new_lines.append(_rule_text(key, count))
        appended.append(_marker(key))
    if not new_lines:
        return []
    addition = ""
    if RULES_HEADING not in text:
        addition += f"\n{RULES_HEADING}\n"
    addition += "\n".join(new_lines) + "\n"
    if text and not text.endswith("\n"):
        addition = "\n" + addition
    steering_file.parent.mkdir(parents=True, exist_ok=True)
    steering_file.write_text(text + addition, encoding="utf-8")
    return appended


# --------------------------------------------------------------------- main


def run(
    corrections_dir: Path, tests_dir: Path, steering_file: Path, threshold: int
) -> tuple[list[str], list[str], list[str]]:
    created: list[str] = []
    problems: list[str] = []
    records: list[dict] = []
    for path in sorted(corrections_dir.glob("*.json")):
        try:
            records.append(load_record(path))
            cid = promote(path, corrections_dir, tests_dir)
        except (CorrectionError, OSError, json.JSONDecodeError) as exc:
            problems.append(f"{path.name}: {exc}")
            continue
        if cid:
            created.append(cid)
    rules = append_rules(records, steering_file, threshold)
    return created, rules, problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--corrections-dir", type=Path, default=DEFAULT_CORRECTIONS)
    parser.add_argument("--tests-dir", type=Path, default=DEFAULT_TESTS)
    parser.add_argument("--steering-file", type=Path, default=DEFAULT_STEERING)
    parser.add_argument("--threshold", type=int, default=THRESHOLD)
    args = parser.parse_args(argv)
    if not args.corrections_dir.is_dir():
        print("no corrections directory; nothing to do")
        return 0
    created, rules, problems = run(
        args.corrections_dir, args.tests_dir, args.steering_file, args.threshold
    )
    print(f"regressions created: {len(created)}; steering rules appended: {len(rules)}")
    for problem in problems:
        print(f"skipped {problem}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
