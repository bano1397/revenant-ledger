"""PBT-PR-4 / Property 5: Correction_Record JSON round trip.

**Validates: Requirements 7.3, 7.4, 7.5, 7.9**
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from app.services.corrections_logger import CorrectionInput, CorrectionsLogger

REQUIRED_KEYS = {
    "correction_id",
    "page",
    "row",
    "field",
    "ai_value",
    "corrected_value",
    "previous_value",
    "bbox",
    "crop_file",
    "crop_url",
    "model_used",
    "corrected_at",
}

URDU = "علی کا حساب ۱۲۳۴ نومبر"
_text = st.one_of(
    st.text(max_size=30),
    st.sampled_from(
        [URDU, "Ali ka udhaar", 'say "hi"', "it's", "line1\nline2", "tab\there", "ڈیری دودھ"]
    ),
    st.text(alphabet="ابتثجچحخدذرزسشصضطظعغفقکگلمنوہیے۰۱۲۳۴۵۶۷۸۹ \"'\n", max_size=20),
)
_value = st.one_of(st.none(), _text, st.integers(min_value=0, max_value=10**12))
_coord = st.floats(min_value=0, max_value=1, allow_nan=False, allow_infinity=False)
_bbox = st.fixed_dictionaries(
    {"x_min": _coord, "y_min": _coord, "x_max": _coord, "y_max": _coord}
)
_inputs = st.builds(
    CorrectionInput,
    page_id=st.uuids().map(str),
    page_number=st.one_of(st.none(), st.integers(min_value=1, max_value=1000)),
    row_id=st.uuids().map(str),
    line_number=st.integers(min_value=1, max_value=500),
    field=st.sampled_from(["customer", "item", "amount", "date", "type"]),
    ai_value=_value,
    corrected_value=st.one_of(_text, st.integers(min_value=0, max_value=10**12)),
    previous_value=_value,
    bbox=_bbox,
    crop_url=_text,
    model_used=st.one_of(st.none(), _text),
)


@settings(
    max_examples=60,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
@given(data=_inputs)
def test_record_json_round_trip(tmp_path, data: CorrectionInput) -> None:
    directory = tmp_path / uuid.uuid4().hex
    moment = datetime(2025, 11, 3, 4, 5, 6, tzinfo=timezone.utc)
    log = CorrectionsLogger(directory, clock=lambda: moment)

    correction_id = log.write(data, b"\x89PNG-fake")

    raw = (directory / f"{correction_id}.json").read_bytes()
    text = raw.decode("utf-8")
    parsed = json.loads(text)

    assert set(parsed) == REQUIRED_KEYS
    assert parsed == log._record(data, correction_id)
    assert parsed["correction_id"] == correction_id
    assert parsed["crop_file"] == f"{correction_id}.png"
    assert parsed["corrected_at"] == "2025-11-03T04:05:06Z"
    assert set(parsed["page"]) == {"page_id", "page_number"}
    assert set(parsed["row"]) == {"row_id", "line_number"}
    assert parsed["bbox"] == data.bbox
    assert isinstance(parsed["corrected_value"], type(data.corrected_value))
    # Re-serialising and parsing again is stable.
    assert json.loads(json.dumps(parsed, ensure_ascii=False)) == parsed
    # Non-ASCII text is written as UTF-8, never as \uXXXX escapes.
    for value in (data.crop_url, data.corrected_value, data.ai_value):
        if isinstance(value, str):
            for ch in value:
                if ord(ch) > 127:
                    assert ch in text


def test_urdu_is_unescaped_and_no_secrets(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "secret-key-123")
    data = CorrectionInput(
        page_id="p1",
        page_number=2,
        row_id="r1",
        line_number=3,
        field="customer",
        ai_value=None,
        corrected_value=URDU,
        previous_value=None,
        bbox={"x_min": 0.1, "y_min": 0.2, "x_max": 0.3, "y_max": 0.4},
        crop_url="/pages/p1/rows/r1/crop",
        model_used=None,
    )
    png = b"\x89PNG\r\nIMAGEBYTES-UNIQUE"
    log = CorrectionsLogger(tmp_path / "c")
    cid = log.write(data, png)
    text = (tmp_path / "c" / f"{cid}.json").read_text(encoding="utf-8")
    assert URDU in text
    assert "\\u" not in text
    assert "secret-key-123" not in text
    assert "IMAGEBYTES-UNIQUE" not in text
    assert json.loads(text)["ai_value"] is None
