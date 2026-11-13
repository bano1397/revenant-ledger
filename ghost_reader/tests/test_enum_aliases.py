"""Enum aliases: schema rules, cell mapping, prompt and khata.yaml (task 16.1)."""
import pytest
from hypothesis import given
from hypothesis import strategies as st

from ghost_reader.bundled import load_bundled_schema
from ghost_reader.cells import normalise_cell
from ghost_reader.readers.gemini import build_prompt
from ghost_reader.schema import dump_schema_yaml, validate_schema_yaml
from tests.strategies import FakeRawCell

KHATA = load_bundled_schema("khata")
TYPE = next(c for c in KHATA.columns if c.name == "type")

UDHAAR = ["udhaar", "udhar", "baqi", "baaki", "qarz", "credit", "due", "ادھار"]
JAMA = ["jama", "wusool", "wasool", "mila", "ada", "paid", "payment", "received", "cash", "جمع"]


def _schema_yaml(column_block: str) -> str:
    return "name: t\ncolumns:\n" + column_block


def _errors(text: str) -> list[tuple[str, str]]:
    result = validate_schema_yaml(text)
    assert result.schema_ is None
    return [(e.path, e.message) for e in result.errors]


# --- khata.yaml ---------------------------------------------------------------


def test_khata_declares_exact_aliases():
    assert TYPE.values == ["udhaar", "jama"]
    assert TYPE.aliases == {"udhaar": UDHAAR, "jama": JAMA}
    assert "diya" not in UDHAAR + JAMA


def test_khata_yaml_round_trip_keeps_aliases():
    again = validate_schema_yaml(dump_schema_yaml(KHATA)).schema_
    assert again == KHATA
    assert again is not None and "ادھار" in dump_schema_yaml(again)


# --- cell mapping -------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "value"),
    [("credit", "udhaar"), (" Credit ", "udhaar"), ("PAID", "jama"), ("wusool", "jama"), ("ادھار", "udhaar")],
)
def test_written_words_map_to_value(text, value):
    cell = normalise_cell(FakeRawCell(text, "medium"), TYPE)
    assert (cell.value, cell.unclear, cell.confidence, cell.raw_text) == (value, False, "medium", text)


@pytest.mark.parametrize("text", ["diya", " DIYA ", "gift", "", "   "])
def test_other_words_stay_unclear(text):
    cell = normalise_cell(FakeRawCell(text, "high"), TYPE)
    assert (cell.value, cell.unclear, cell.confidence, cell.raw_text) == (None, True, "low", text)


def test_bad_confidence_on_mapped_cell_becomes_low():
    cell = normalise_cell(FakeRawCell("paid", "HIGH"), TYPE)
    assert (cell.value, cell.unclear, cell.confidence) == ("jama", False, "low")


# Feature: ghost-reader, Property: enum alias matching ignores case and surrounding whitespace
# **Validates: Requirements 5.9, 11.10**
@given(
    pair=st.sampled_from([(a, "udhaar") for a in UDHAAR] + [(a, "jama") for a in JAMA]),
    flips=st.lists(st.booleans(), min_size=8, max_size=8),
    left=st.text(alphabet=" \t\n", max_size=3),
    right=st.text(alphabet=" \t\n", max_size=3),
    conf=st.sampled_from(["high", "medium", "low"]),
)
def test_any_alias_in_any_case_maps_to_its_value(pair, flips, left, right, conf):
    alias, value = pair
    cased = "".join(ch.upper() if flips[i % 8] else ch.lower() for i, ch in enumerate(alias))
    text = left + cased + right
    cell = normalise_cell(FakeRawCell(text, conf), TYPE)
    assert (cell.value, cell.unclear, cell.confidence, cell.raw_text) == (value, False, conf, text)


# --- schema validation --------------------------------------------------------


def test_duplicate_alias_across_values_is_rejected():
    errs = _errors(_schema_yaml(
        "  - name: kind\n    type: enum\n    values: [a, b]\n"
        "    aliases:\n      a: [x]\n      b: [' X ']\n"
    ))
    assert any(p == "columns.0.aliases.b" and "kind" in m and "repeated" in m for p, m in errs)


def test_alias_key_not_a_value_is_rejected():
    errs = _errors(_schema_yaml("  - name: kind\n    type: enum\n    values: [a]\n    aliases:\n      z: [x]\n"))
    assert any(p == "columns.0.aliases.z" and "kind" in m and "'z'" in m for p, m in errs)


def test_alias_equal_to_other_value_is_rejected():
    errs = _errors(_schema_yaml("  - name: kind\n    type: enum\n    values: [a, b]\n    aliases:\n      a: [B]\n"))
    assert any(p == "columns.0.aliases.a" and "'b'" in m for p, m in errs)


def test_alias_too_long_or_empty_is_rejected():
    long = "x" * 65
    errs = _errors(_schema_yaml(
        f"  - name: kind\n    type: enum\n    values: [a]\n    aliases:\n      a: ['', {long}]\n"
    ))
    assert len([p for p, _ in errs if p == "columns.0.aliases.a"]) == 2


def test_aliases_on_text_column_is_rejected():
    errs = _errors(_schema_yaml("  - name: note\n    type: text\n    aliases:\n      a: [x]\n"))
    assert any(p == "columns.0.aliases" and "note" in m for p, m in errs)


def test_alias_equal_to_own_value_is_allowed():
    ok = validate_schema_yaml(_schema_yaml("  - name: kind\n    type: enum\n    values: [a]\n    aliases:\n      a: [A, x]\n"))
    assert ok.errors == [] and ok.schema_ is not None


# --- prompt -------------------------------------------------------------------


def test_prompt_has_description_and_alias_words():
    p = build_prompt(KHATA)
    assert KHATA.description is not None and KHATA.description in p
    for word in UDHAAR + JAMA:
        assert word in p
    assert "udhaar: written as: " + ", ".join(UDHAAR) in p
    assert "jama: written as: " + ", ".join(JAMA) in p
    assert "exactly as written" in p and "Do not translate" in p
