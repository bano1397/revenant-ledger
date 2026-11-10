"""Example-based unit tests for read_page (Req 7.6, 7.9, 9.6, 9.8, 10.2, 10.3)."""

from io import BytesIO

import pytest
from PIL import Image

from ghost_reader import FakeReader, RegisterSchema, read_page
from ghost_reader.errors import ImageError, ReadError
from ghost_reader.pipeline import _cap_warnings
from ghost_reader.readers.base import RawCell, RawPage, RawRow
from ghost_reader.schema import Column, ColumnType

KHATA = RegisterSchema(
    name="khata",
    columns=[
        Column(name="date", type=ColumnType.DATE),
        Column(name="customer", type=ColumnType.TEXT),
        Column(name="item", type=ColumnType.TEXT),
        Column(name="amount", type=ColumnType.INTEGER_MONEY),
        Column(name="type", type=ColumnType.ENUM, values=["udhaar", "jama"]),
    ],
)
NO_MONEY = RegisterSchema(name="names", columns=[Column(name="customer", type=ColumnType.TEXT)])
FULL_PAGE = {"x_min": 0.0, "y_min": 0.0, "x_max": 1.0, "y_max": 1.0}


def _jpeg() -> bytes:
    out = BytesIO()
    Image.new("RGB", (16, 16), (200, 200, 200)).save(out, format="JPEG")
    return out.getvalue()


IMAGE = _jpeg()


def _c(text: str | None, conf: object = "high") -> RawCell:
    return RawCell(text=text, confidence=conf)


def _row(amount: str | None = "100", **extra: object) -> RawRow:
    cells = {
        "date": _c("2024-11-12"),
        "customer": _c("Ali"),
        "item": _c("sugar"),
        "amount": _c(amount),
        "type": _c("udhaar"),
    }
    return RawRow(cells=cells, **extra)


def _read(rows: list[RawRow], total: str | None = None, schema=KHATA, year=None, reader=None):
    page = RawPage(rows=rows, written_total=_c(total) if total is not None else None)
    return read_page(IMAGE, schema, reader or FakeReader(page), year=year)


def test_zero_rows_warns() -> None:
    result = _read([])
    assert result.rows == []
    assert [w for w in result.warnings if "no rows" in w] == ["no rows were found"]


def test_missing_total_gives_one_warning() -> None:
    result = _read([_row()])
    assert result.arithmetic is None
    assert result.warnings == ["page total was not read"]


def test_unreadable_total_gives_one_warning() -> None:
    result = _read([_row()], total="???")
    assert result.arithmetic is None
    assert result.warnings == ["page total was not read"]


def test_no_money_column_no_total_warning() -> None:
    row = RawRow(cells={"customer": _c("Ali")})
    result = _read([row], schema=NO_MONEY)
    assert result.arithmetic is None
    assert not any("total" in w for w in result.warnings)


def test_matching_total() -> None:
    result = _read([_row("100"), _row("250")], total="350")
    assert result.arithmetic.mismatch is False
    assert result.arithmetic.difference_paisa == 0


def test_mismatching_total_difference() -> None:
    result = _read([_row("100"), _row("250")], total="400")
    a = result.arithmetic
    assert a.mismatch is True
    assert a.computed_total_paisa == 35000
    assert a.difference_paisa == 40000 - 35000


def test_unclear_amount_excluded_values_untouched() -> None:
    result = _read([_row("100"), _row("abc")], total="100")
    assert result.arithmetic.excluded_row_count == 1
    assert result.arithmetic.mismatch is False
    bad = result.rows[1].cells["amount"]
    assert bad.value is None and bad.unclear and bad.raw_text == "abc"
    assert result.rows[0].cells["amount"].value == 10000


def test_box_2d_converted() -> None:
    b = _read([_row(box_2d=[100, 200, 300, 400])]).rows[0].bbox
    assert (b.x_min, b.y_min, b.x_max, b.y_max) == (0.2, 0.1, 0.4, 0.3)


def test_bbox_only_row() -> None:
    raw = {"x_min": 0.1, "y_min": 0.2, "x_max": 0.3, "y_max": 0.4}
    row = _read([_row(bbox=raw)]).rows[0]
    assert row.bbox.model_dump() == raw
    assert row.warnings == []


def test_malformed_box_2d_full_page_even_with_bbox() -> None:
    good = {"x_min": 0.1, "y_min": 0.2, "x_max": 0.3, "y_max": 0.4}
    row = _read([_row(box_2d=[1, 2, 3], bbox=good)]).rows[0]
    assert row.bbox.model_dump() == FULL_PAGE
    assert row.warnings == ["line location unknown"]


def test_out_of_range_box_clamped() -> None:
    b = _read([_row(box_2d=[-50, 0, 1200, 1000])]).rows[0].bbox
    assert b.y_min == 0 and b.y_max == 1


@pytest.mark.parametrize("text", ["١٢٥٠", "۱۲۵۰", "Rs. 1,250/-", "1250"])
def test_money_variants(text: str) -> None:
    assert _read([_row(text)]).rows[0].cells["amount"].value == 125000


def test_urdu_date_with_year() -> None:
    row = _row()
    row.cells["date"] = _c("۱۲ نومبر")
    assert _read([row], year=2024).rows[0].cells["date"].value == "2024-11-12"


def test_urdu_date_without_year_unclear() -> None:
    row = _row()
    row.cells["date"] = _c("۱۲ نومبر")
    cell = _read([row]).rows[0].cells["date"]
    assert cell.value is None and cell.unclear and cell.confidence == "low"


def test_enum_outside_values_unclear() -> None:
    row = _row()
    row.cells["type"] = _c("gift")
    cell = _read([row]).rows[0].cells["type"]
    assert cell.value is None and cell.unclear and cell.raw_text == "gift"


def test_junk_confidence_becomes_low() -> None:
    row = _row()
    row.cells["item"] = _c("sugar", conf="certain")
    cell = _read([row]).rows[0].cells["item"]
    assert cell.confidence == "low" and cell.value == "sugar"


def test_sorted_by_y_min_stable_and_numbered() -> None:
    def r(name: str, y: int) -> RawRow:
        row = _row(box_2d=[y, 0, y + 10, 100])
        row.cells["customer"] = _c(name)
        return row

    result = _read([r("c", 500), r("a", 100), r("b", 100), r("d", 900)])
    assert [x.cells["customer"].value for x in result.rows] == ["a", "b", "c", "d"]
    assert [x.line_number for x in result.rows] == [1, 2, 3, 4]


def test_row_limit() -> None:
    assert len(_read([_row() for _ in range(200)]).rows) == 200
    with pytest.raises(ReadError) as exc:
        _read([_row() for _ in range(201)])
    assert exc.value.kind == "too_many_rows"


def test_warning_cap() -> None:
    capped = _cap_warnings([f"w{i}" + "x" * 400 for i in range(80)])
    assert len(capped) == 50
    assert all(len(w) <= 300 for w in capped)
    assert capped[-1] == "31 more warnings omitted"


def test_model_passthrough() -> None:
    reader = FakeReader(RawPage(rows=[]), model="x")
    assert _read([], reader=reader).model == reader.model == "x"


@pytest.mark.parametrize("model", [None, "", "   "])
def test_model_none_when_blank(model: str | None) -> None:
    assert _read([], reader=FakeReader(RawPage(rows=[]), model=model)).model is None


def test_empty_image_never_reaches_reader() -> None:
    reader = FakeReader(RawPage(rows=[]))
    with pytest.raises(ImageError):
        read_page(b"", KHATA, reader)
    assert reader.calls == 0
