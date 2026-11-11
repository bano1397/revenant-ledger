"""GeminiExtractor with a fake client. No network, no real key."""
import json

import pytest
from ghost_reader.errors import ReadError

from app.queries.gemini_extractor import INSTRUCTION, GeminiExtractor, UnusableIntent
from app.queries.intent import Intent

KEY = "secret-key-123"


class _Resp:
    def __init__(self, text):
        self.text = text


class _Models:
    def __init__(self, outcome, calls):
        self._outcome, self._calls = outcome, calls

    def generate_content(self, **kwargs):
        self._calls.append(kwargs)
        if isinstance(self._outcome, BaseException):
            raise self._outcome
        return _Resp(self._outcome)


class _Client:
    def __init__(self, outcome, calls):
        self.models = _Models(outcome, calls)


def make(outcome, model=None):
    calls: list[dict] = []
    keys: list[str] = []

    def factory(key):
        keys.append(key)
        return _Client(outcome, calls)

    return GeminiExtractor(KEY, model, 5.0, client_factory=factory), calls, keys


def j(kind, name):
    return json.dumps({"kind": kind, "customer_name": name})


def test_balance_intent_and_request_contents():
    ex, calls, keys = make(j("customer_balance", "Ahmed"))
    assert ex.extract("Ahmed ka kitna baqi hai?") == Intent.balance("Ahmed")
    assert len(calls) == 1 and keys == [KEY]
    call = calls[0]
    assert call["contents"] == [INSTRUCTION, "Ahmed ka kitna baqi hai?"]
    cfg = call["config"]
    assert cfg.response_mime_type == "application/json"
    assert set(cfg.response_schema["properties"]) == {"kind", "customer_name"}
    assert cfg.temperature == 0


@pytest.mark.parametrize("kind", ["total_outstanding", "top_overdue", "unknown"])
def test_other_kinds(kind):
    ex, _, _ = make(j(kind, None))
    assert ex.extract("x") == Intent(kind)


@pytest.mark.parametrize(
    "text",
    [
        None,
        "",
        "not json",
        "[]",
        '"x"',
        "{}",
        json.dumps({"kind": "unknown"}),
        json.dumps({"kind": "unknown", "customer_name": None, "extra": 1}),
        j("bogus", None),
        json.dumps({"kind": 3, "customer_name": None}),
        j("customer_balance", None),
        j("customer_balance", "  "),
        j("customer_balance", "!!!"),
        json.dumps({"kind": "customer_balance", "customer_name": 5}),
        j("total_outstanding", "Ali"),
        j("unknown", ""),
    ],
)
def test_unusable_shapes(text):
    ex, calls, _ = make(text)
    with pytest.raises(UnusableIntent):
        ex.extract("x")
    assert len(calls) == 1


@pytest.mark.parametrize(
    "exc,kind",
    [
        (TimeoutError("t"), "timeout"),
        (type("E", (Exception,), {"code": 429})("r"), "rate_limit"),
        (type("E", (Exception,), {"code": 401})("a"), "authentication"),
        (type("E", (Exception,), {"code": 503})("b"), "busy"),
        (type("E", (Exception,), {"code": 404})("m"), "model_unavailable"),
        (RuntimeError("boom"), "network"),
    ],
)
def test_failures_map_to_read_error_once(exc, kind):
    ex, calls, _ = make(exc)
    with pytest.raises(ReadError) as info:
        ex.extract("x")
    assert info.value.kind == kind
    assert len(calls) == 1  # no retry


def test_key_is_redacted():
    ex, _, _ = make(RuntimeError(f"bad key {KEY} in url"))
    with pytest.raises(ReadError) as info:
        ex.extract("x")
    assert KEY not in str(info.value)
    assert KEY not in (info.value.details or "")
    assert KEY not in repr(ex)


def test_model_resolution(monkeypatch):
    monkeypatch.setenv("GHOST_READER_MODEL", "env-model")
    assert make(j("unknown", None), "explicit-model")[0].model == "explicit-model"
    assert make(j("unknown", None), None)[0].model == "env-model"
    monkeypatch.delenv("GHOST_READER_MODEL")
    assert make(j("unknown", None), None)[0].model
