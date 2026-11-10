"""Unit tests for the bundled schemas (Req 11.1 to 11.9)."""

from importlib import resources
from io import BytesIO

import pytest
from PIL import Image

from ghost_reader import FakeReader, list_bundled_schemas, load_bundled_schema, read_page
from ghost_reader.errors import SchemaValidationError
from ghost_reader.readers.base import RawCell, RawPage, RawRow
from ghost_reader.schema import ColumnType, dump_schema_yaml, validate_schema_yaml

PACKAGE = "ghost_reader.schemas"
NAMES = ("khata", "milk_register")
HINTS = ["urdu", "roman_urdu", "english"]


class _Dir:
    """In-memory Traversable-like directory (no temp files)."""

    def __init__(self, files: dict[str, str]):
        self.files = files

    def iterdir(self):
        return [_File(n, t) for n, t in self.files.items()]

    def __truediv__(self, name):
        return _File(name, self.files.get(name))


class _File:
    def __init__(self, name, text):
        self.name, self.text = name, text

    def read_text(self, encoding="utf-8"):
        if self.text is None:
            raise FileNotFoundError(self.name)
        return self.text


def _raw_text(name: str) -> str:
    return (resources.files(PACKAGE) / f"{name}.yaml").read_text(encoding="utf-8")


def _shape(name: str):
    schema = load_bundled_schema(name)
    return [(c.name, c.type) for c in schema.columns]


# ---- shape -------------------------------------------------------------


def test_khata_shape_exact():
    assert _shape("khata") == [
        ("date", ColumnType.DATE),
        ("customer", ColumnType.TEXT),
        ("item", ColumnType.TEXT),
        ("amount", ColumnType.INTEGER_MONEY),
        ("type", ColumnType.ENUM),
    ]
    assert load_bundled_schema("khata").columns[4].values == ["udhaar", "jama"]


def test_milk_register_shape_exact():
    assert _shape("milk_register") == [
        ("date", ColumnType.DATE),
        ("customer", ColumnType.TEXT),
        ("litres", ColumnType.TEXT),
        ("amount", ColumnType.INTEGER_MONEY),
    ]


@pytest.mark.parametrize("name", NAMES)
def test_language_hints_exact(name):
    assert [h.value for h in load_bundled_schema(name).language_hints] == HINTS


# ---- validation of the raw file text --------------------------------------


@pytest.mark.parametrize("name", NAMES)
def test_raw_file_validates_with_zero_errors(name):
    result = validate_schema_yaml(_raw_text(name))
    assert result.errors == []
    assert result.schema_ is not None
    assert result.schema_.name == name


# ---- listing -----------------------------------------------------------


def test_list_returns_exactly_two_valid_items():
    out = list_bundled_schemas()
    assert out.errors == []
    assert [i.name for i in out.items] == list(NAMES)
    for item in out.items:
        assert 0 < len(item.description) <= 200


def test_corrupted_copy_omitted_and_named_other_kept():
    root = _Dir({"khata.yaml": _raw_text("khata"), "milk_register.yaml": "name: [oops"})
    out = list_bundled_schemas(package=root)
    assert [i.name for i in out.items] == ["khata"]
    assert len(out.errors) == 1 and "milk_register" in out.errors[0]


def test_invalid_but_parseable_copy_omitted_and_named():
    root = _Dir({"khata.yaml": "name: khata\ncolumns: []\n", "milk_register.yaml": _raw_text("milk_register")})
    out = list_bundled_schemas(package=root)
    assert [i.name for i in out.items] == ["milk_register"]
    assert len(out.errors) == 1 and "khata" in out.errors[0]


def test_missing_file_reported_by_name():
    root = _Dir({"khata.yaml": _raw_text("khata")})
    out = list_bundled_schemas(package=root)
    assert [i.name for i in out.items] == ["khata"]
    assert len(out.errors) == 1 and "milk_register" in out.errors[0]


# ---- loading -----------------------------------------------------------


@pytest.mark.parametrize("name", ["khata", "khata.yaml"])
def test_load_accepts_name_with_or_without_suffix(name):
    assert load_bundled_schema(name).name == "khata"


@pytest.mark.parametrize("bad", ["nope", "../x", "../khata", "a/khata", "..\\khata", ""])
def test_load_rejects_unknown_and_traversal(bad):
    with pytest.raises(SchemaValidationError) as exc:
        load_bundled_schema(bad)
    assert "khata" in str(exc.value) and "milk_register" in str(exc.value)


@pytest.mark.parametrize("name", NAMES)
def test_dump_then_validate_round_trips(name):
    schema = load_bundled_schema(name)
    again = validate_schema_yaml(dump_schema_yaml(schema))
    assert again.errors == []
    assert again.schema_ == schema


# ---- end to end --------------------------------------------------------


def _jpeg() -> bytes:
    out = BytesIO()
    Image.new("RGB", (16, 16), (255, 255, 255)).save(out, format="JPEG")
    return out.getvalue()


def _cell(text):
    return RawCell(text=text, confidence="high")


def test_khata_end_to_end_with_urdu_cells():
    page = RawPage(
        rows=[
            RawRow(
                cells={
                    "date": _cell("۱۲ نومبر"),
                    "customer": _cell("علی"),
                    "item": _cell("چینی"),
                    "amount": _cell("۱۲۵۰ روپے"),
                    "type": _cell("udhaar"),
                }
            )
        ]
    )
    result = read_page(_jpeg(), load_bundled_schema("khata"), FakeReader(page), year=2024)
    assert len(result.rows) == 1
    row = result.rows[0]
    assert row.status == "proposed"
    assert row.cells["amount"].value == 125000
    assert row.cells["date"].value == "2024-11-12"
    assert row.cells["type"].value == "udhaar"
    assert row.cells["customer"].value == "علی"


def test_milk_register_end_to_end():
    page = RawPage(
        rows=[
            RawRow(
                cells={
                    "date": _cell("2024-11-03"),
                    "customer": _cell("Bashir"),
                    "litres": _cell("2.5 litres"),
                    "amount": _cell("Rs 375"),
                }
            )
        ]
    )
    result = read_page(_jpeg(), load_bundled_schema("milk_register"), FakeReader(page))
    assert len(result.rows) == 1
    row = result.rows[0]
    assert row.status == "proposed"
    assert row.cells["amount"].value == 37500
    assert row.cells["date"].value == "2024-11-03"
    assert row.cells["litres"].value == "2.5 litres"


# ---- installed package data ---------------------------------------------


def test_package_data_found_via_importlib_resources():
    root = resources.files(PACKAGE)
    for name in NAMES:
        assert (root / f"{name}.yaml").is_file()
