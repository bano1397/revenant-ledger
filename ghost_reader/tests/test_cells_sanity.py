from types import SimpleNamespace as Raw

from ghost_reader.cells import normalise_cell
from ghost_reader.schema import Column, ColumnType

MONEY = Column(name="amount", type=ColumnType.INTEGER_MONEY, default=500)
DATE = Column(name="date", type=ColumnType.DATE)
TEXT = Column(name="item", type=ColumnType.TEXT)
ENUM = Column(name="type", type=ColumnType.ENUM, values=["udhaar", "jama"])


def test_no_reading_is_unclear_and_ignores_default():
    cell = normalise_cell(None, MONEY)
    assert (cell.value, cell.unclear, cell.confidence, cell.raw_text) == (None, True, "low", None)


def test_money_clear_and_bad_confidence():
    cell = normalise_cell(Raw(text="1,250", confidence="HIGH"), MONEY)
    assert (cell.value, cell.unclear, cell.confidence) == (125000, False, "low")


def test_failed_parse_keeps_raw_text():
    cell = normalise_cell(Raw(text="abc", confidence="high"), MONEY)
    assert cell.unclear and cell.confidence == "low" and cell.raw_text == "abc"


def test_date_enum_text():
    assert normalise_cell(Raw(text="2024-11-05", confidence="medium"), DATE).value == "2024-11-05"
    assert normalise_cell(Raw(text="jama", confidence="high"), ENUM).value == "jama"
    assert normalise_cell(Raw(text="Jama", confidence="high"), ENUM).value == "jama"
    assert normalise_cell(Raw(text="jamaa", confidence="high"), ENUM).unclear
    blank = normalise_cell(Raw(text="  ", confidence="high"), TEXT)
    assert blank.unclear and blank.raw_text == "  "
    assert normalise_cell(Raw(text=" doodh ", confidence="high"), TEXT).value == " doodh "


def test_junk_never_raises():
    assert normalise_cell(Raw(text=123, confidence=object()), MONEY).unclear
