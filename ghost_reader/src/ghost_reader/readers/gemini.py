"""Gemini vision reader.

The reader only asks the model for raw text, confidence and a row box. All
parsing happens later in deterministic code.

Key handling: the key is held privately, never logged, never put in repr or
error text. ``redact`` is applied to every message. A missing key raises
``ConfigError`` before any client is built, on the first ``read()`` (or earlier
if the caller invokes ``check_config()``). Construction never raises for a
missing key, so the MCP server can build the reader lazily.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping
from typing import Any

from pydantic import ValidationError

from ghost_reader.config import resolve_model
from ghost_reader.errors import ConfigError, ReadError
from ghost_reader.readers.base import RawPage
from ghost_reader.schema import Column, ColumnType, RegisterSchema

KEY_ENV_VAR = "GEMINI_API_KEY"
_CONFIDENCES = ["high", "medium", "low"]


def redact(text: str, key: str | None) -> str:
    """Replace the key (and its stripped form) with ``***``."""
    if not key:
        return text
    for secret in sorted({key, key.strip()}, key=len, reverse=True):
        if secret:
            text = text.replace(secret, "***")
    return text


def detect_mime(data: bytes) -> str:
    """Detect image/jpeg, image/png or image/webp from magic bytes."""
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return "image/jpeg"


def _column_lines(col: Column) -> list[str]:
    desc = f"- {col.name} (type: {col.type.value})"
    if col.type is not ColumnType.ENUM or not col.values:
        return [desc]
    out = [desc + " allowed values: " + ", ".join(col.values)]
    for value in col.values:
        words = (col.aliases or {}).get(value)
        if words:
            out.append(f"  - {value}: written as: " + ", ".join(words))
    return out


def build_prompt(schema: RegisterSchema) -> str:
    """Build the instruction text for one schema."""
    lines = [
        f"You are reading a photo of a handwritten register page: {schema.name}.",
        "Return one row per written line, top to bottom, as JSON.",
    ]
    if schema.description:
        lines.append(f"About this register: {schema.description}")
    lines.append("Columns:")
    for col in schema.columns:
        lines.extend(_column_lines(col))
    if schema.language_hints:
        langs = ", ".join(h.value for h in schema.language_hints)
        lines.append(f"The page may be written in: {langs}.")
    lines += [
        "For enum columns too, return the word exactly as written on the page. Do not translate it "
        "into an allowed value; the mapping is done after reading.",
        "For every cell return `text` exactly as written and `confidence` of high, medium or low.",
        "If anything is unreadable or missing, return null for it. NEVER guess or invent a value.",
        "Money amounts: return the text as written, in rupees. Do not convert or add units.",
        "Leave Urdu digits as written. Do not convert them.",
        "For each row return `box_2d` as [y_min, x_min, y_max, x_max], integers on a 0-1000 scale "
        "(y relative to page height, x relative to page width).",
        "If the page shows a written total, return it as `written_total` with `text` and "
        "`confidence`; otherwise return null.",
    ]
    return "\n".join(lines)


def _cell_schema() -> dict[str, Any]:
    return {
        "type": "OBJECT",
        "properties": {
            "text": {"type": "STRING", "nullable": True},
            "confidence": {"type": "STRING", "enum": _CONFIDENCES},
        },
        "required": ["text", "confidence"],
    }


def build_response_schema(schema: RegisterSchema) -> dict[str, Any]:
    """Gemini response schema: rows with ``box_2d`` (4 integers) and cells per column."""
    names = [c.name for c in schema.columns]
    row = {
        "type": "OBJECT",
        "properties": {
            "cells": {
                "type": "OBJECT",
                "properties": {n: _cell_schema() for n in names},
                "required": names,
            },
            "box_2d": {
                "type": "ARRAY",
                "items": {"type": "INTEGER"},
                "min_items": 4,
                "max_items": 4,
            },
        },
        "required": ["cells", "box_2d"],
    }
    total = _cell_schema()
    total["nullable"] = True
    return {
        "type": "OBJECT",
        "properties": {
            "rows": {"type": "ARRAY", "items": row},
            "written_total": total,
        },
        "required": ["rows"],
    }


def _status_of(exc: BaseException) -> int | None:
    for attr in ("code", "status_code"):
        value = getattr(exc, attr, None)
        if isinstance(value, int) and not isinstance(value, bool):
            return value
    response = getattr(exc, "response", None)
    value = getattr(response, "status_code", None)
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def classify_error(exc: BaseException) -> str:
    """Map an exception to one of six kinds.

    The kinds are ``timeout``, ``rate_limit``, ``authentication``, ``network``,
    ``busy`` (HTTP 503) and ``model_unavailable`` (HTTP 404).
    """
    status = _status_of(exc)
    if status in (408, 504):
        return "timeout"
    if status == 429:
        return "rate_limit"
    if status in (401, 403):
        return "authentication"
    if status == 503:
        return "busy"
    if status == 404:
        return "model_unavailable"
    names = " ".join(c.__name__.lower() for c in type(exc).__mro__)
    if isinstance(exc, TimeoutError) or "timeout" in names or "deadlineexceeded" in names:
        return "timeout"
    message = str(exc).lower()
    if status == 400 and ("api key" in message or "api_key" in message):
        return "authentication"
    return "network"


def _default_client_factory(api_key: str) -> Any:
    from google import genai  # lazy: importing ghost_reader needs no SDK use

    return genai.Client(api_key=api_key)


class GeminiReader:
    """PageReader backed by the Gemini API. One attempt per read, no retry."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        timeout_s: float = 60.0,
        client_factory: Callable[[str], Any] | None = None,
        env: Mapping[str, str] | None = None,
    ) -> None:
        environ = env if env is not None else os.environ
        self._api_key: str | None = api_key if api_key is not None else environ.get(KEY_ENV_VAR)
        self.model = resolve_model(model, environ)
        self.timeout_s = timeout_s
        self._client_factory = client_factory

    def __repr__(self) -> str:
        return f"GeminiReader(model={self.model!r})"

    def check_config(self) -> None:
        """Raise ConfigError if the key is missing, empty or blank. No network."""
        if self._api_key is None or not self._api_key.strip():
            raise ConfigError(f"{KEY_ENV_VAR} is not set")

    def _safe(self, text: str) -> str:
        return redact(text, self._api_key)

    def read(self, image: bytes, schema: RegisterSchema) -> RawPage:
        self.check_config()
        assert self._api_key is not None
        try:
            from google.genai import types

            factory = self._client_factory or _default_client_factory
            client = factory(self._api_key)
            response = client.models.generate_content(
                model=self.model,
                contents=[
                    types.Part.from_bytes(data=image, mime_type=detect_mime(image)),
                    build_prompt(schema),
                ],
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=build_response_schema(schema),
                    temperature=0,
                    http_options=types.HttpOptions(timeout=int(self.timeout_s * 1000)),
                ),
            )
            text = response.text
        except Exception as exc:  # noqa: BLE001 - mapped to ReadError, one attempt only
            kind = classify_error(exc)
            raise ReadError(
                self._safe(f"Gemini request failed: {kind}"),
                kind=kind,
                details=self._safe(str(exc)),
            ) from None
        return self._parse(text)

    def _parse(self, text: str | None) -> RawPage:
        if not text or not text.strip():
            raise ReadError("Gemini returned an empty response", kind="invalid_response", details="empty response")
        try:
            return RawPage.model_validate_json(text)
        except ValidationError as exc:
            raise ReadError(
                "Gemini returned an invalid response",
                kind="invalid_response",
                details=self._safe(str(exc)),
            ) from None
