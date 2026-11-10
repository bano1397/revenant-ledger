"""Sanity tests for GeminiReader using an injected fake client (no network)."""
import json
import sys

import pytest

from ghost_reader.config import DEFAULT_MODEL
from ghost_reader.errors import ConfigError, ReadError
from ghost_reader.readers.gemini import GeminiReader, build_prompt, classify_error, redact
from ghost_reader.schema import validate_schema_yaml

SCHEMA = validate_schema_yaml(
    "name: t\ncolumns:\n- {name: amount, type: integer_money}\n"
    "- {name: type, type: enum, values: [udhaar, jama]}\nlanguage_hints: [urdu]\n"
).schema_
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20


class _Resp:
    def __init__(self, text):
        self.text = text


class _Client:
    def __init__(self, text=None, exc=None):
        self.calls = []
        self.models = self
        self._text, self._exc = text, exc

    def generate_content(self, **kw):
        self.calls.append(kw)
        if self._exc:
            raise self._exc
        return _Resp(self._text)


def _reader(client, key="sekret-key"):
    return GeminiReader(api_key=key, client_factory=lambda k: client, env={})


def test_success_and_request_shape():
    body = {"rows": [{"cells": {"amount": {"text": "۵۰", "confidence": "high"}}, "box_2d": [1, 2, 3, 4]}]}
    client = _Client(json.dumps(body))
    page = _reader(client).read(PNG, SCHEMA)
    assert page.rows[0].box_2d == [1, 2, 3, 4]
    kw = client.calls[0]
    assert kw["model"] == DEFAULT_MODEL
    assert kw["config"].response_mime_type == "application/json"
    assert kw["contents"][0].inline_data.mime_type == "image/png"


def test_missing_key_raises_before_client():
    def boom(_):
        raise AssertionError("client built")

    for key in (None, "", "   "):
        r = GeminiReader(api_key=key, client_factory=boom, env={})
        with pytest.raises(ConfigError, match="GEMINI_API_KEY"):
            r.read(PNG, SCHEMA)


def test_invalid_response_and_redaction():
    for text in (None, "", "not json", '{"rows": 5}'):
        with pytest.raises(ReadError) as ei:
            _reader(_Client(text)).read(PNG, SCHEMA)
        assert ei.value.kind == "invalid_response"
    with pytest.raises(ReadError) as ei:
        _reader(_Client(exc=RuntimeError("bad sekret-key here"))).read(PNG, SCHEMA)
    assert "sekret-key" not in str(ei.value) and "sekret-key" not in (ei.value.details or "")
    assert "sekret-key" not in repr(_reader(_Client()))
    assert "k" not in redact("a k b", " k ").replace("a", "").replace("b", "")
    assert "sekret" not in redact("xx sekret yy", "sekret ")


def test_classify_error():
    class E(Exception):
        def __init__(self, code, msg=""):
            super().__init__(msg)
            self.code = code

    assert classify_error(E(429)) == "rate_limit"
    assert classify_error(E(504)) == "timeout"
    assert classify_error(E(403)) == "authentication"
    assert classify_error(E(400, "API key not valid")) == "authentication"
    assert classify_error(E(503)) == "busy"
    assert classify_error(E(404)) == "model_unavailable"
    assert classify_error(E(500)) == "network"
    assert classify_error(TimeoutError()) == "timeout"
    assert classify_error(ValueError("x")) == "network"


def test_prompt_contents():
    p = build_prompt(SCHEMA)
    for s in ("amount", "integer_money", "udhaar", "jama", "urdu", "box_2d", "written_total", "NEVER"):
        assert s in p


def test_lazy_export():
    import ghost_reader

    assert ghost_reader.GeminiReader is GeminiReader
