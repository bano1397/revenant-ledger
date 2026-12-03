"""Sanity tests for mcp_server (dedicated tests are 13.2, 13.3)."""

import asyncio
import base64
from io import BytesIO

import pytest
from PIL import Image

from ghost_reader.errors import ConfigError
from ghost_reader.mcp_server import (
    ReadPageInput,
    ValidateSchemaInput,
    build_server,
    list_schemas_tool,
    read_page_tool,
    validate_schema_tool,
)
from ghost_reader.readers.base import RawCell, RawPage, RawRow
from ghost_reader.readers.fake import FakeReader


def _b64() -> str:
    out = BytesIO()
    Image.new("RGB", (4, 4)).save(out, format="PNG")
    return base64.b64encode(out.getvalue()).decode()


class _Boom:
    calls = 0

    def __call__(self):
        _Boom.calls += 1
        raise AssertionError("factory must not be called")


def test_exactly_three_tools() -> None:
    tools = asyncio.run(build_server().list_tools())
    assert sorted(t.name for t in tools) == ["list_schemas", "read_page", "validate_schema"]


def test_invalid_inputs_never_build_reader() -> None:
    boom = _Boom()
    cases = [
        ReadPageInput(schema_name="khata"),
        ReadPageInput(image_base64=_b64(), image_path="x", schema_name="khata"),
        ReadPageInput(image_base64=_b64()),
        ReadPageInput(image_base64=_b64(), schema_name="nope"),
        ReadPageInput(image_base64=_b64(), schema_yaml="::: bad"),
        ReadPageInput(image_path="/no/such/file.png", schema_name="khata"),
        ReadPageInput(image_base64="!!notbase64", schema_name="khata"),
    ]
    for inp in cases:
        out = read_page_tool(inp, boom)
        assert out.error is not None and out.result is None
    assert _Boom.calls == 0
    assert "milk_register" in read_page_tool(cases[3], boom).error.message
    assert "/no/such/file.png" in read_page_tool(cases[5], boom).error.message


def test_missing_key_is_config_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    out = read_page_tool(ReadPageInput(image_base64=_b64(), schema_name="khata"))
    assert out.error is not None and out.error.type == "config_error"
    assert "GEMINI_API_KEY" in out.error.message


def test_success_and_redaction(monkeypatch: pytest.MonkeyPatch) -> None:
    page = RawPage(rows=[RawRow(cells={"customer": RawCell(text="Ali", confidence="high")})])
    out = read_page_tool(ReadPageInput(image_base64=_b64(), schema_name="khata"), lambda: FakeReader(page))
    assert out.error is None and out.result is not None
    assert all(r.status == "proposed" for r in out.result.rows)

    monkeypatch.setenv("GEMINI_API_KEY", "sekret-value-123")

    def bad():
        raise RuntimeError("failed with sekret-value-123")

    out = read_page_tool(ReadPageInput(image_base64=_b64(), schema_name="khata"), bad)
    assert out.error is not None and out.error.type == "internal_error"
    assert "sekret-value-123" not in out.error.message


def test_list_and_validate() -> None:
    names = [s.name for s in list_schemas_tool().schemas]
    assert "khata" in names and "milk_register" in names
    assert validate_schema_tool(ValidateSchemaInput(schema_yaml="")).valid is False


def test_config_error_from_factory() -> None:
    def f():
        raise ConfigError("x")

    out = read_page_tool(ReadPageInput(image_base64=_b64(), schema_name="khata"), f)
    assert out.error is not None and out.error.type == "config_error"
