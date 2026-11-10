"""GeminiReader unit tests with an injected fake client (no network, no key).

**Validates: Requirements 3.2, 3.6, 3.7, 3.8, 3.10**
"""
import io
import json
import os
import subprocess
import sys

import pytest
from PIL import Image

from ghost_reader.config import DEFAULT_MODEL, MODEL_ENV_VAR
from ghost_reader.errors import ConfigError, ReadError
from ghost_reader.pipeline import read_page
from ghost_reader.readers.gemini import (
    GeminiReader,
    build_prompt,
    classify_error,
    detect_mime,
)
from ghost_reader.schema import validate_schema_yaml

KEY = "test-secret-key-123"
SCHEMA = validate_schema_yaml(
    "name: t\ncolumns:\n- {name: amount, type: integer_money}\n"
    "- {name: type, type: enum, values: [udhaar, jama]}\nlanguage_hints: [urdu]\n"
).schema_


def _image(fmt: str) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (16, 16), "white").save(buf, format=fmt)
    return buf.getvalue()


PNG = _image("PNG")
JPEG = _image("JPEG")
WEBP = _image("WEBP")

GOOD = {
    "rows": [
        {
            "cells": {
                "amount": {"text": "۵۰۰", "confidence": "high"},
                "type": {"text": "udhaar", "confidence": "medium"},
            },
            "box_2d": [100, 200, 300, 400],
        }
    ],
    "written_total": {"text": "500", "confidence": "high"},
}


class _Resp:
    def __init__(self, text):
        self.text = text


class FakeClient:
    def __init__(self, text=None, exc=None):
        self.calls: list[dict] = []
        self.models = self
        self._text, self._exc = text, exc

    def generate_content(self, **kw):
        self.calls.append(kw)
        if self._exc is not None:
            raise self._exc
        return _Resp(self._text)


def _reader(client, key=KEY, **kw):
    return GeminiReader(api_key=key, client_factory=lambda k: client, env={}, **kw)


class StatusError(Exception):
    def __init__(self, code, msg=""):
        super().__init__(msg)
        self.code = code


# --- request shape ---------------------------------------------------------


def test_prompt_has_no_guess_and_box_2d_format():
    p = build_prompt(SCHEMA)
    assert "null" in p and "NEVER guess" in p
    assert "box_2d" in p and "[y_min, x_min, y_max, x_max]" in p and "0-1000" in p


def test_request_asks_for_structured_json_with_box_2d():
    client = FakeClient(json.dumps(GOOD))
    _reader(client).read(PNG, SCHEMA)
    assert len(client.calls) == 1
    cfg = client.calls[0]["config"]
    assert cfg.response_mime_type == "application/json"
    assert cfg.temperature == 0
    rs = cfg.response_schema
    row = rs["rows"]["items"] if "rows" in rs else rs["properties"]["rows"]["items"]
    assert "box_2d" in row["properties"] and "bbox" not in row["properties"]
    box = row["properties"]["box_2d"]
    assert box["type"] == "ARRAY" and box["items"]["type"] == "INTEGER"
    assert (box["min_items"], box["max_items"]) == (4, 4)
    assert "bbox" not in json.dumps(rs)
    assert cfg.http_options.timeout == 60000


def test_custom_timeout_is_honoured():
    client = FakeClient(json.dumps(GOOD))
    _reader(client, timeout_s=12.5).read(PNG, SCHEMA)
    assert client.calls[0]["config"].http_options.timeout == 12500


# --- success path ----------------------------------------------------------


def test_raw_page_keeps_box_2d_raw_then_pipeline_converts():
    client = FakeClient(json.dumps(GOOD))
    reader = _reader(client, model="my-model")
    page = reader.read(PNG, SCHEMA)
    assert page.rows[0].box_2d == [100, 200, 300, 400]  # not converted by the reader
    assert page.rows[0].bbox is None

    result = read_page(PNG, SCHEMA, _reader(FakeClient(json.dumps(GOOD)), model="my-model"))
    box = result.rows[0].bbox
    assert (box.x_min, box.y_min, box.x_max, box.y_max) == (0.2, 0.1, 0.4, 0.3)
    assert result.model == "my-model"
    assert result.rows[0].status == "proposed"


# --- failure mapping -------------------------------------------------------


@pytest.mark.parametrize(
    ("exc", "kind"),
    [
        (TimeoutError("slow"), "timeout"),
        (StatusError(408), "timeout"),
        (StatusError(504), "timeout"),
        (StatusError(429), "rate_limit"),
        (StatusError(401), "authentication"),
        (StatusError(403), "authentication"),
        (StatusError(503), "busy"),
        (StatusError(404), "model_unavailable"),
        (StatusError(400, "API key not valid. Please pass a valid API key."), "authentication"),
        (ConnectionError("down"), "network"),
        (StatusError(500), "network"),
        (RuntimeError("???"), "network"),
    ],
)
def test_exception_maps_to_kind_with_single_call(exc, kind):
    client = FakeClient(exc=exc)
    with pytest.raises(ReadError) as ei:
        _reader(client).read(PNG, SCHEMA)
    assert ei.value.kind == kind
    assert len(client.calls) == 1  # no retry


@pytest.mark.parametrize(
    ("exc", "kind"),
    [
        (TimeoutError(), "timeout"),
        (StatusError(408), "timeout"),
        (StatusError(504), "timeout"),
        (StatusError(429), "rate_limit"),
        (StatusError(401), "authentication"),
        (StatusError(403), "authentication"),
        (StatusError(503), "busy"),
        (StatusError(404), "model_unavailable"),
        (StatusError(400, "API key not valid"), "authentication"),
        (StatusError(400, "bad request"), "network"),
        (ConnectionError(), "network"),
        (StatusError(500), "network"),
        (ValueError("x"), "network"),
    ],
)
def test_classify_error_table(exc, kind):
    assert classify_error(exc) == kind


def test_error_messages_are_redacted():
    client = FakeClient(exc=RuntimeError(f"failed with key {KEY} in url"))
    with pytest.raises(ReadError) as ei:
        _reader(client).read(PNG, SCHEMA)
    assert KEY not in str(ei.value)
    assert KEY not in (ei.value.details or "")
    assert KEY not in ei.value.message


@pytest.mark.parametrize("text", [None, "", "   ", "not json", '{"rows": 5}', '{"rows": [{"box_2d": [1,2,3,4]}]}'])
def test_bad_response_is_invalid_response(text):
    client = FakeClient(text)
    with pytest.raises(ReadError) as ei:
        read_page(PNG, SCHEMA, _reader(client))
    assert ei.value.kind == "invalid_response"
    assert KEY not in str(ei.value)
    assert len(client.calls) == 1


# --- model resolution ------------------------------------------------------


def test_model_resolution(monkeypatch):
    monkeypatch.delenv(MODEL_ENV_VAR, raising=False)
    assert GeminiReader().model == DEFAULT_MODEL
    monkeypatch.setenv(MODEL_ENV_VAR, "env-model")
    assert GeminiReader().model == "env-model"
    assert GeminiReader(model="explicit-model").model == "explicit-model"
    monkeypatch.setenv(MODEL_ENV_VAR, "   ")
    assert GeminiReader().model == DEFAULT_MODEL
    monkeypatch.setenv(MODEL_ENV_VAR, "")
    assert GeminiReader().model == DEFAULT_MODEL
    assert GeminiReader(env={MODEL_ENV_VAR: "m2"}).model == "m2"


def test_result_model_is_resolved_model():
    result = read_page(PNG, SCHEMA, GeminiReader(
        api_key=KEY, client_factory=lambda k: FakeClient(json.dumps(GOOD)), env={}
    ))
    assert result.model == DEFAULT_MODEL


# --- key handling ----------------------------------------------------------


def test_construction_without_key_builds_no_client():
    built = []
    reader = GeminiReader(client_factory=lambda k: built.append(k), env={})
    assert built == []
    assert reader.model == DEFAULT_MODEL


@pytest.mark.parametrize("key", [None, "", "   "])
def test_missing_key_is_config_error_with_zero_calls(key):
    client = FakeClient(json.dumps(GOOD))
    built = []

    def factory(k):
        built.append(k)
        return client

    reader = GeminiReader(api_key=key, client_factory=factory, env={})
    with pytest.raises(ConfigError, match="GEMINI_API_KEY"):
        reader.read(PNG, SCHEMA)
    assert built == [] and client.calls == []


def test_key_comes_from_explicit_env_mapping():
    client = FakeClient(json.dumps(GOOD))
    seen = []
    reader = GeminiReader(
        client_factory=lambda k: (seen.append(k), client)[1], env={"GEMINI_API_KEY": KEY}
    )
    reader.read(PNG, SCHEMA)
    assert seen == [KEY]


# --- imports and mime ------------------------------------------------------


def test_importing_ghost_reader_does_not_import_google_genai():
    code = "import sys, ghost_reader; sys.exit(1 if 'google.genai' in sys.modules else 0)"
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.parametrize(
    ("data", "mime"),
    [(JPEG, "image/jpeg"), (PNG, "image/png"), (WEBP, "image/webp")],
)
def test_detect_mime(data, mime):
    assert detect_mime(data) == mime


def test_request_part_uses_detected_mime():
    for data, mime in ((JPEG, "image/jpeg"), (PNG, "image/png"), (WEBP, "image/webp")):
        client = FakeClient(json.dumps(GOOD))
        _reader(client).read(data, SCHEMA)
        assert client.calls[0]["contents"][0].inline_data.mime_type == mime


# --- live smoke (never in the normal suite) --------------------------------


@pytest.mark.live
@pytest.mark.skipif(
    not os.environ.get("GEMINI_API_KEY") or not os.environ.get("GHOST_READER_LIVE"),
    reason="live Gemini test; set GEMINI_API_KEY and GHOST_READER_LIVE=1",
)
def test_live_smoke(monkeypatch):
    monkeypatch.undo()  # lift the autouse network guard for this opt-in test only
    result = read_page(PNG, SCHEMA, GeminiReader())
    assert result.model
    assert all(r.status == "proposed" for r in result.rows)


@pytest.mark.parametrize("status", [503, 404])
def test_busy_and_model_unavailable_leak_no_key(status):
    client = FakeClient(exc=StatusError(status, f"upstream said {KEY}"))
    with pytest.raises(ReadError) as ei:
        _reader(client).read(PNG, SCHEMA)
    assert len(client.calls) == 1
    assert KEY not in ei.value.message
    assert KEY not in (ei.value.details or "")
