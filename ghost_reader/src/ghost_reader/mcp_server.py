"""The ``ghost-reader-mcp`` MCP server: read_page, list_schemas, validate_schema.

stdout is the protocol channel, so nothing here prints to it. Every failure of
``read_page`` is returned as a ``ToolError`` before any reader is created, so
the Gemini API is never called on bad input.
"""

from __future__ import annotations

import base64
import binascii
import os
import sys
from collections.abc import Callable
from typing import Annotated

from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, Field

from ghost_reader.bundled import EXPECTED_NAMES, list_bundled_schemas, load_bundled_schema
from ghost_reader.errors import ConfigError, ImageError, ReadError, SchemaValidationError
from ghost_reader.models import ReadResult
from ghost_reader.pipeline import read_page as run_pipeline
from ghost_reader.readers.base import PageReader
from ghost_reader.readers.gemini import redact
from ghost_reader.schema import (
    MAX_SCHEMA_BYTES,
    RegisterSchema,
    SchemaError,
    validate_schema_yaml,
)

SERVER_NAME = "ghost-reader-mcp"
KEY_ENV_VAR = "GEMINI_API_KEY"
MAX_IMAGE_BYTES = 10 * 1024 * 1024
INVALID_IMAGE = "invalid_image"
INTERNAL_ERROR = "internal_error"

ReaderFactory = Callable[[], PageReader]


class ToolError(BaseModel):
    type: str
    message: str


class ReadPageInput(BaseModel):
    image_path: str | None = None
    image_base64: str | None = None
    schema_name: str | None = None
    schema_yaml: str | None = None
    year: int | None = None


class ReadPageOutput(BaseModel):
    result: ReadResult | None = None
    error: ToolError | None = None


class SchemaInfo(BaseModel):
    name: str
    description: str


class ListSchemasOutput(BaseModel):
    schemas: list[SchemaInfo] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


class ValidateSchemaInput(BaseModel):
    schema_yaml: str


class ValidateSchemaOutput(BaseModel):
    valid: bool
    errors: list[SchemaError] = Field(default_factory=list)


class _Fail(Exception):
    """Internal: carries a ToolError out of a resolve step."""

    def __init__(self, type_: str, message: str) -> None:
        super().__init__(message)
        self.error = ToolError(type=type_, message=message)


def _fail_output(type_: str, message: str) -> ReadPageOutput:
    return ReadPageOutput(error=ToolError(type=type_, message=message))


def _safe(text: str) -> str:
    return redact(text, os.environ.get(KEY_ENV_VAR))


def _check_sources(inp: ReadPageInput) -> None:
    has_path, has_b64 = inp.image_path is not None, inp.image_base64 is not None
    if has_path == has_b64:
        problem = "both were given" if has_path else "neither was given"
        raise _Fail("invalid_input", f"provide exactly one of image_path or image_base64; {problem}")
    has_name, has_yaml = inp.schema_name is not None, inp.schema_yaml is not None
    if has_name == has_yaml:
        problem = "both were given" if has_name else "neither was given"
        raise _Fail("invalid_input", f"provide exactly one of schema_name or schema_yaml; {problem}")


def _resolve_schema(inp: ReadPageInput) -> RegisterSchema:
    if inp.schema_name is not None:
        try:
            return load_bundled_schema(inp.schema_name)
        except SchemaValidationError as exc:
            names = [i.name for i in list_bundled_schemas().items] or list(EXPECTED_NAMES)
            msg = str(exc)
            if "unknown bundled schema" in msg:
                msg = f"unknown schema '{inp.schema_name}'. Available schemas: {', '.join(names)}"
            raise _Fail("invalid_input", msg) from exc
    assert inp.schema_yaml is not None
    if len(inp.schema_yaml.encode("utf-8", errors="surrogatepass")) > MAX_SCHEMA_BYTES:
        raise _Fail("invalid_input", "schema_yaml is larger than the 100 KB limit")
    validation = validate_schema_yaml(inp.schema_yaml)
    if validation.schema_ is None:
        detail = "; ".join(f"{e.path or '(document)'}: {e.message}" for e in validation.errors)
        raise _Fail("invalid_input", f"schema_yaml is invalid: {detail}")
    return validation.schema_


def _resolve_image(inp: ReadPageInput) -> bytes:
    if inp.image_path is not None:
        try:
            with open(inp.image_path, "rb") as fh:
                return fh.read()
        except (OSError, ValueError) as exc:  # ValueError: NUL byte / unencodable path
            raise _Fail(
                "invalid_input",
                f"image_path '{inp.image_path}' does not exist or cannot be read ({type(exc).__name__})",
            ) from exc
    assert inp.image_base64 is not None
    try:
        data = base64.b64decode(inp.image_base64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise _Fail("invalid_input", "image_base64 is not valid base64") from exc
    if len(data) > MAX_IMAGE_BYTES:
        raise _Fail("invalid_input", "image is larger than the 10 MB limit")
    return data


def _default_factory() -> PageReader:
    from ghost_reader.readers.gemini import GeminiReader  # lazy

    return GeminiReader()


def read_page_tool(inp: ReadPageInput, reader_factory: ReaderFactory | None = None) -> ReadPageOutput:
    """Read one page. Never raises: every failure becomes a ToolError."""
    try:
        _check_sources(inp)
        schema = _resolve_schema(inp)
        image = _resolve_image(inp)
        try:
            reader = (reader_factory or _default_factory)()
            check = getattr(reader, "check_config", None)
            if callable(check):
                check()
        except ConfigError:
            return _fail_output("config_error", f"{KEY_ENV_VAR} is missing; set it in the environment")
        result = run_pipeline(image, schema, reader, inp.year)
        return ReadPageOutput(result=result)
    except _Fail as exc:
        return ReadPageOutput(error=ToolError(type=exc.error.type, message=_safe(exc.error.message)))
    except ConfigError:
        return _fail_output("config_error", f"{KEY_ENV_VAR} is missing; set it in the environment")
    except ImageError as exc:
        return _fail_output(INVALID_IMAGE, _safe(f"{exc.code}: {exc.message}"))
    except ReadError as exc:
        return _fail_output(exc.kind, _safe(exc.message))
    except Exception as exc:  # noqa: BLE001 - a tool must never raise
        return _fail_output(INTERNAL_ERROR, _safe(f"{type(exc).__name__}: {exc}"))


def list_schemas_tool() -> ListSchemasOutput:
    try:
        listed = list_bundled_schemas()
        return ListSchemasOutput(
            schemas=[SchemaInfo(name=i.name, description=i.description) for i in listed.items],
            errors=[_safe(e) for e in listed.errors],
        )
    except Exception as exc:  # noqa: BLE001
        return ListSchemasOutput(schemas=[], errors=[_safe(f"{type(exc).__name__}: {exc}")])


def validate_schema_tool(inp: ValidateSchemaInput) -> ValidateSchemaOutput:
    try:
        result = validate_schema_yaml(inp.schema_yaml)
        return ValidateSchemaOutput(valid=not result.errors and result.schema_ is not None, errors=result.errors)
    except Exception as exc:  # noqa: BLE001
        return ValidateSchemaOutput(
            valid=False, errors=[SchemaError(path="", message=_safe(f"{type(exc).__name__}: {exc}"))]
        )


def build_server(reader_factory: ReaderFactory | None = None) -> FastMCP:
    """Build the server. Touches neither the API key nor the network."""
    mcp = FastMCP(SERVER_NAME)

    @mcp.tool(name="read_page", description=(
        "Read a photo of a handwritten register page into proposed rows. Give exactly one of "
        "image_path or image_base64 (max 10 MB) and exactly one of schema_name or schema_yaml "
        "(max 100 KB). Every row is 'proposed' and needs human confirmation."
    ))
    def read_page(
        image_path: Annotated[
            str | None, Field(description="Path to the page photo on disk. Give this or image_base64, not both.")
        ] = None,
        image_base64: Annotated[
            str | None, Field(description="Base64-encoded page photo (max 10 MB). Give this or image_path, not both.")
        ] = None,
        schema_name: Annotated[
            str | None, Field(description="Name of a bundled schema (see list_schemas). Give this or schema_yaml.")
        ] = None,
        schema_yaml: Annotated[
            str | None, Field(description="Inline register schema YAML (max 100 KB). Give this or schema_name.")
        ] = None,
        year: Annotated[
            int | None, Field(description="Year used to complete dates written without a year.")
        ] = None,
    ) -> ReadPageOutput:
        inp = ReadPageInput(
            image_path=image_path,
            image_base64=image_base64,
            schema_name=schema_name,
            schema_yaml=schema_yaml,
            year=year,
        )
        return read_page_tool(inp, reader_factory)

    @mcp.tool(name="list_schemas", description="List the bundled register schemas (name and description).")
    def list_schemas() -> ListSchemasOutput:
        return list_schemas_tool()

    @mcp.tool(name="validate_schema", description="Validate register schema YAML and list any errors.")
    def validate_schema(
        schema_yaml: Annotated[str, Field(description="Register schema YAML text to validate.")],
    ) -> ValidateSchemaOutput:
        return validate_schema_tool(ValidateSchemaInput(schema_yaml=schema_yaml))

    return mcp


def main() -> None:
    key = os.environ.get(KEY_ENV_VAR)
    if key is None or not key.strip():
        print(f"warning: {KEY_ENV_VAR} is not set; read_page will fail", file=sys.stderr)
    build_server().run(transport="stdio")


if __name__ == "__main__":
    main()
