"""MCP unit and smoke tests (task 13.3). No network, no real API key.

Validates: Requirements 12.1, 12.2, 12.3, 12.11, 12.12, 13.8
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import shutil
import sys
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from ghost_reader.errors import ImageError, ReadError
from ghost_reader.mcp_server import (
    MAX_IMAGE_BYTES,
    ListSchemasOutput,
    ReadPageInput,
    ReadPageOutput,
    ValidateSchemaInput,
    ValidateSchemaOutput,
    build_server,
    list_schemas_tool,
    read_page_tool,
    validate_schema_tool,
)
from ghost_reader.readers.base import RawCell, RawPage, RawRow
from ghost_reader.readers.fake import FakeReader

FAKE_KEY = "AIzaFAKE-key-for-tests-0123456789"


def _png_bytes() -> bytes:
    out = BytesIO()
    Image.new("RGB", (4, 4), "white").save(out, format="PNG")
    return out.getvalue()


PNG = _png_bytes()
PNG_B64 = base64.b64encode(PNG).decode()


def _cell(text: str | None, conf: str = "high") -> RawCell:
    return RawCell(text=text, confidence=conf)


def _page(date_text: str = "2024-11-15", total: str | None = "1,500") -> RawPage:
    def row(customer: str, amount: str, y: int) -> RawRow:
        return RawRow(
            cells={
                "date": _cell(date_text, "medium"),
                "customer": _cell(customer),
                "item": _cell("doodh", "low"),
                "amount": _cell(amount),
                "type": _cell("udhaar"),
            },
            box_2d=[y, 0, y + 50, 1000],
        )

    return RawPage(
        rows=[row("Ali", "500", 100), row("Bilal", "1000", 200)],
        written_total=_cell(total) if total is not None else None,
    )


def _run(inp: ReadPageInput, reader: FakeReader) -> ReadPageOutput:
    return read_page_tool(inp, lambda: reader)


# --- read_page_tool with FakeReader ---------------------------------------


def test_read_page_confidence_rows_and_arithmetic() -> None:
    out = _run(ReadPageInput(image_base64=PNG_B64, schema_name="khata"), FakeReader(_page()))
    assert out.error is None and out.result is not None
    assert len(out.result.rows) == 2
    for row in out.result.rows:
        assert row.status == "proposed"
        assert set(row.cells) == {"date", "customer", "item", "amount", "type"}
        for cell in row.cells.values():
            assert cell.confidence in {"high", "medium", "low"}
    assert out.result.rows[0].cells["amount"].value == 50000
    assert out.result.arithmetic is not None
    assert out.result.arithmetic.mismatch is False
    assert out.result.arithmetic.computed_total_paisa == 150000


def test_read_page_arithmetic_mismatch_is_flagged() -> None:
    out = _run(ReadPageInput(image_base64=PNG_B64, schema_name="khata"), FakeReader(_page(total="1,600")))
    assert out.result is not None and out.result.arithmetic is not None
    assert out.result.arithmetic.mismatch is True
    assert out.result.arithmetic.difference_paisa == 10000


def test_read_page_without_written_total_has_no_arithmetic() -> None:
    out = _run(ReadPageInput(image_base64=PNG_B64, schema_name="khata"), FakeReader(_page(total=None)))
    assert out.result is not None and out.result.arithmetic is None


def test_read_page_output_json_round_trip() -> None:
    out = _run(ReadPageInput(image_base64=PNG_B64, schema_name="khata"), FakeReader(_page()))
    text = out.model_dump_json()
    assert json.loads(text)["result"]["rows"][0]["status"] == "proposed"
    assert ReadPageOutput.model_validate_json(text) == out


def test_image_path_in_tmp_path(tmp_path: Path) -> None:
    img = tmp_path / "page.png"
    img.write_bytes(PNG)
    reader = FakeReader(_page())
    out = _run(ReadPageInput(image_path=str(img), schema_name="khata"), reader)
    assert out.error is None and out.result is not None
    assert reader.last_image == PNG


def test_image_base64_reaches_reader() -> None:
    reader = FakeReader(_page())
    out = _run(ReadPageInput(image_base64=PNG_B64, schema_name="khata"), reader)
    assert out.error is None
    assert reader.calls == 1 and reader.last_image == PNG


def test_schema_by_bundled_name() -> None:
    reader = FakeReader(RawPage(rows=[]))
    out = _run(ReadPageInput(image_base64=PNG_B64, schema_name="milk_register"), reader)
    assert out.result is not None and out.result.schema_name == "milk_register"
    assert reader.last_schema is not None
    assert [c.name for c in reader.last_schema.columns] == ["date", "customer", "litres", "amount"]


def test_schema_by_inline_yaml() -> None:
    yaml_text = "name: tiny\ncolumns:\n  - name: who\n    type: text\n"
    reader = FakeReader(RawPage(rows=[RawRow(cells={"who": _cell("Ali")})]))
    out = _run(ReadPageInput(image_base64=PNG_B64, schema_yaml=yaml_text), reader)
    assert out.error is None and out.result is not None
    assert out.result.schema_name == "tiny"
    assert out.result.rows[0].cells["who"].value == "Ali"


def _urdu_date_page() -> RawPage:
    return RawPage(rows=[RawRow(cells={"date": _cell("۱۵ نومبر")})])


def test_year_param_passes_through() -> None:
    inp = {"image_base64": PNG_B64, "schema_name": "khata"}
    without = _run(ReadPageInput(**inp), FakeReader(_urdu_date_page()))
    assert without.result is not None
    cell = without.result.rows[0].cells["date"]
    assert cell.unclear is True and cell.value is None

    with_year = _run(ReadPageInput(**inp, year=2024), FakeReader(_urdu_date_page()))
    assert with_year.result is not None
    cell = with_year.result.rows[0].cells["date"]
    assert cell.unclear is False and cell.value == "2024-11-15"


# --- config errors ---------------------------------------------------------


@pytest.mark.parametrize("blank", [None, "", "   "])
def test_missing_or_blank_key_is_config_error(monkeypatch: pytest.MonkeyPatch, blank: str | None) -> None:
    if blank is None:
        monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    else:
        monkeypatch.setenv("GEMINI_API_KEY", blank)
    out = read_page_tool(ReadPageInput(image_base64=PNG_B64, schema_name="khata"))
    assert out.result is None and out.error is not None
    assert out.error.type == "config_error"
    assert "GEMINI_API_KEY" in out.error.message


def test_config_error_never_contains_a_key_value(monkeypatch: pytest.MonkeyPatch) -> None:
    # A key is set but the reader fails: the key must not be echoed anywhere.
    monkeypatch.setenv("GEMINI_API_KEY", FAKE_KEY)

    def failing_client(_key: str) -> Any:
        raise RuntimeError(f"cannot build client with {FAKE_KEY}")

    from ghost_reader.readers.gemini import GeminiReader

    out = read_page_tool(
        ReadPageInput(image_base64=PNG_B64, schema_name="khata"),
        lambda: GeminiReader(client_factory=failing_client),
    )
    assert out.error is not None
    assert FAKE_KEY not in out.model_dump_json()

    monkeypatch.delenv("GEMINI_API_KEY")
    out = read_page_tool(ReadPageInput(image_base64=PNG_B64, schema_name="khata"))
    assert out.error is not None and out.error.type == "config_error"
    assert FAKE_KEY not in out.model_dump_json()


# --- reader and image errors ----------------------------------------------


@pytest.mark.parametrize("kind", ["timeout", "rate_limit", "authentication", "network", "invalid_response", "busy", "model_unavailable"])
def test_read_errors_become_tool_errors(kind: str) -> None:
    out = _run(
        ReadPageInput(image_base64=PNG_B64, schema_name="khata"),
        FakeReader(error=ReadError(f"boom {kind}", kind=kind)),
    )
    assert out.result is None and out.error is not None
    assert out.error.type == kind and kind in out.error.message
    assert FAKE_KEY not in out.model_dump_json()


@pytest.mark.parametrize("kind", ["busy", "model_unavailable"])
def test_new_kinds_leak_no_key_from_environment(kind: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", FAKE_KEY)
    out = _run(
        ReadPageInput(image_base64=PNG_B64, schema_name="khata"),
        FakeReader(error=ReadError(f"Gemini request failed: {kind}", kind=kind)),
    )
    assert out.result is None and out.error is not None
    assert out.error.type == kind
    assert FAKE_KEY not in out.model_dump_json()


def test_empty_image_is_tool_error() -> None:
    reader = FakeReader(_page())
    out = _run(ReadPageInput(image_base64="", schema_name="khata"), reader)
    assert out.result is None and out.error is not None
    assert out.error.type == "invalid_image" and "empty" in out.error.message
    assert reader.calls == 0


def test_unsupported_image_is_tool_error() -> None:
    reader = FakeReader(_page())
    b64 = base64.b64encode(b"GIF89a not really an image").decode()
    out = _run(ReadPageInput(image_base64=b64, schema_name="khata"), reader)
    assert out.result is None and out.error is not None
    assert out.error.type == "invalid_image"
    assert reader.calls == 0


def test_oversize_image_is_tool_error() -> None:
    reader = FakeReader(_page())
    b64 = base64.b64encode(b"\0" * (MAX_IMAGE_BYTES + 1)).decode()
    out = _run(ReadPageInput(image_base64=b64, schema_name="khata"), reader)
    assert out.result is None and out.error is not None
    assert "10 MB" in out.error.message
    assert reader.calls == 0


def test_image_error_from_reader_is_tool_error() -> None:
    out = _run(
        ReadPageInput(image_base64=PNG_B64, schema_name="khata"),
        FakeReader(error=ImageError("unsupported_format", "retake the photo")),
    )
    assert out.result is None and out.error is not None
    assert out.error.type == "invalid_image" and "unsupported_format" in out.error.message


def test_unexpected_exception_in_reader_is_redacted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", FAKE_KEY)
    out = _run(
        ReadPageInput(image_base64=PNG_B64, schema_name="khata"),
        FakeReader(error=KeyError(f"lookup failed for {FAKE_KEY}")),
    )
    assert out.result is None and out.error is not None
    assert out.error.type == "internal_error" and out.error.message.startswith("KeyError: ")
    assert FAKE_KEY not in out.model_dump_json()


def test_unexpected_exception_in_factory_is_redacted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", FAKE_KEY)

    def factory() -> FakeReader:
        raise ValueError(f"bad setup {FAKE_KEY}")

    out = read_page_tool(ReadPageInput(image_base64=PNG_B64, schema_name="khata"), factory)
    assert out.result is None and out.error is not None
    assert out.error.type == "internal_error" and out.error.message.startswith("ValueError: ")
    assert FAKE_KEY not in out.model_dump_json()


# --- list_schemas / validate_schema ---------------------------------------


def test_list_schemas_tool() -> None:
    out = list_schemas_tool()
    assert out.errors == []
    assert {s.name for s in out.schemas} == {"khata", "milk_register"}
    assert all(s.description.strip() for s in out.schemas)
    assert ListSchemasOutput.model_validate_json(out.model_dump_json()) == out


def test_validate_schema_valid() -> None:
    out = validate_schema_tool(ValidateSchemaInput(schema_yaml="name: t\ncolumns:\n  - name: a\n    type: text\n"))
    assert out.valid is True and out.errors == []


def test_validate_schema_invalid_has_field_paths() -> None:
    bad = "name: t\ncolumns:\n  - name: a\n    type: banana\n"
    out = validate_schema_tool(ValidateSchemaInput(schema_yaml=bad))
    assert out.valid is False and out.errors
    assert any("columns" in e.path for e in out.errors)
    assert all(e.message.strip() for e in out.errors)


def test_validate_schema_malformed_yaml_reports_line() -> None:
    bad = "name: t\ncolumns:\n  - name: [unclosed\n    type: text\n"
    out = validate_schema_tool(ValidateSchemaInput(schema_yaml=bad))
    assert out.valid is False and out.errors
    err = out.errors[0]
    assert err.line is not None and err.line >= 1 or "line" in err.message.lower()


# --- tool registration and calls through the FastMCP server ---------------


def _structured(result: Any) -> dict[str, Any]:
    """Parse a FastMCP call_tool result (content list or (content, structured) tuple)."""
    if isinstance(result, tuple):
        structured = result[1]
        if isinstance(structured, dict):
            return structured
        result = result[0]
    return json.loads(result[0].text)


def _call(server: Any, name: str, args: dict[str, Any]) -> dict[str, Any]:
    return _structured(asyncio.run(server.call_tool(name, args)))


def test_exactly_three_tools_with_input_schemas() -> None:
    tools = asyncio.run(build_server().list_tools())
    assert sorted(t.name for t in tools) == ["list_schemas", "read_page", "validate_schema"]
    by_name = {t.name: t for t in tools}
    for tool in tools:
        assert isinstance(tool.inputSchema, dict) and tool.inputSchema
    text = json.dumps(by_name["read_page"].inputSchema)
    for prop in ("image_path", "image_base64", "schema_name", "schema_yaml", "year"):
        assert prop in text
    assert "schema_yaml" in json.dumps(by_name["validate_schema"].inputSchema)


def test_input_schemas_are_flat_with_no_inp() -> None:
    tools = {t.name: t for t in asyncio.run(build_server().list_tools())}
    props = tools["read_page"].inputSchema["properties"]
    assert {"image_path", "image_base64", "schema_name", "schema_yaml", "year"} <= set(props)
    assert "schema_yaml" in tools["validate_schema"].inputSchema["properties"]
    for tool in tools.values():
        assert "inp" not in tool.inputSchema.get("properties", {})
        assert "inp" not in tool.inputSchema.get("required", [])


def test_call_list_schemas_through_server() -> None:
    data = _call(build_server(), "list_schemas", {})
    out = ListSchemasOutput.model_validate(data)
    assert out.errors == [] and {s.name for s in out.schemas} == {"khata", "milk_register"}


def test_call_validate_schema_through_server() -> None:
    server = build_server()
    good = ValidateSchemaOutput.model_validate(
        _call(server, "validate_schema", {"schema_yaml": "name: t\ncolumns:\n  - name: a\n    type: text\n"})
    )
    assert good.valid is True
    bad = ValidateSchemaOutput.model_validate(_call(server, "validate_schema", {"schema_yaml": ""}))
    assert bad.valid is False and bad.errors


def test_call_read_page_through_server_with_fake_reader() -> None:
    server = build_server(reader_factory=lambda: FakeReader(_page()))
    data = _call(server, "read_page", {"image_base64": PNG_B64, "schema_name": "khata"})
    out = ReadPageOutput.model_validate(data)
    assert out.error is None and out.result is not None
    assert len(out.result.rows) == 2
    assert all(r.status == "proposed" for r in out.result.rows)
    assert out.result.arithmetic is not None and out.result.arithmetic.mismatch is False


# --- subprocess smoke test over stdio -------------------------------------


def _server_command() -> tuple[str, list[str]]:
    candidate = Path(sys.executable).parent / "ghost-reader-mcp"
    if candidate.exists():
        return str(candidate), []
    found = shutil.which("ghost-reader-mcp")
    if found:
        return found, []
    return sys.executable, ["-m", "ghost_reader.mcp_server"]


async def _smoke(errlog_path: Path) -> dict[str, Any]:
    import time

    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    command, args = _server_command()
    env = {k: v for k, v in os.environ.items() if k not in {"GEMINI_API_KEY", "GHOST_READER_MODEL"}}
    params = StdioServerParameters(command=command, args=args, env=env)
    seen: dict[str, Any] = {}
    with errlog_path.open("w") as errlog:
        started = time.monotonic()
        async with stdio_client(params, errlog=errlog) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = await session.list_tools()
                seen["tools_after_s"] = time.monotonic() - started
                seen["tool_names"] = sorted(t.name for t in tools.tools)

                listed = await session.call_tool("list_schemas", {})
                seen["list"] = json.loads(listed.content[0].text)

                valid = await session.call_tool(
                    "validate_schema", {"schema_yaml": "name: t\ncolumns:\n  - name: a\n    type: text\n"}
                )
                seen["validate"] = json.loads(valid.content[0].text)

                read = await session.call_tool(
                    "read_page", {"image_base64": PNG_B64, "schema_name": "khata"}
                )
                seen["read"] = json.loads(read.content[0].text)
    return seen


def test_stdio_subprocess_smoke(tmp_path: Path) -> None:
    errlog_path = tmp_path / "server_stderr.txt"
    seen = asyncio.run(asyncio.wait_for(_smoke(errlog_path), timeout=60))

    assert seen["tool_names"] == ["list_schemas", "read_page", "validate_schema"]
    assert seen["tools_after_s"] < 5

    assert {s["name"] for s in seen["list"]["schemas"]} == {"khata", "milk_register"}
    assert seen["list"]["errors"] == []
    assert seen["validate"]["valid"] is True

    assert seen["read"]["result"] is None
    assert seen["read"]["error"]["type"] == "config_error"
    assert "GEMINI_API_KEY" in seen["read"]["error"]["message"]

    stderr = errlog_path.read_text()
    assert "GEMINI_API_KEY" in stderr and "warning" in stderr.lower()
    assert FAKE_KEY not in stderr
