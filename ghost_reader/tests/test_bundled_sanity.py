"""Sanity checks for bundled schemas (dedicated tests live in 11.2)."""
import pytest

from ghost_reader import list_bundled_schemas, load_bundled_schema
from ghost_reader.errors import SchemaValidationError


class _Dir:
    """Minimal in-memory Traversable-like directory."""

    def __init__(self, files: dict[str, str]):
        self.files = files

    def iterdir(self):
        return [_File(n, t) for n, t in self.files.items()]

    def __truediv__(self, name):
        if name not in self.files:
            return _File(name, None)
        return _File(name, self.files[name])


class _File:
    def __init__(self, name, text):
        self.name, self.text = name, text

    def read_text(self, encoding="utf-8"):
        if self.text is None:
            raise FileNotFoundError(self.name)
        return self.text


def test_real_bundled_schemas_listed():
    result = list_bundled_schemas()
    assert result.errors == []
    assert {i.name for i in result.items} == {"khata", "milk_register"}
    assert all(0 < len(i.description) <= 200 for i in result.items)


def test_khata_and_milk_columns():
    k = load_bundled_schema("khata.yaml")
    assert [c.name for c in k.columns] == ["date", "customer", "item", "amount", "type"]
    assert k.columns[4].values == ["udhaar", "jama"]
    m = load_bundled_schema("milk_register")
    assert [c.name for c in m.columns] == ["date", "customer", "litres", "amount"]


def test_unknown_name_lists_available():
    with pytest.raises(SchemaValidationError, match="khata"):
        load_bundled_schema("nope")


def test_missing_and_invalid_reported_others_kept():
    good = load_bundled_schema("khata")
    from ghost_reader.schema import dump_schema_yaml

    root = _Dir({"khata.yaml": dump_schema_yaml(good), "milk_register.yaml": "name: [oops"})
    out = list_bundled_schemas(package=root)
    assert [i.name for i in out.items] == ["khata"]
    assert any("milk_register" in e for e in out.errors)
    out2 = list_bundled_schemas(package=_Dir({}), expected=("khata",))
    assert out2.items == [] and "khata" in out2.errors[0]
