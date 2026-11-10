"""Properties 21-23: key handling and prompt content of GeminiReader.

Everything uses an injected fake client_factory and explicit env mappings. No
network, no GEMINI_API_KEY, no os.environ.
"""

import json
import string

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ghost_reader.config import DEFAULT_MODEL, MODEL_ENV_VAR
from ghost_reader.errors import ConfigError, ReadError
from ghost_reader.readers.gemini import KEY_ENV_VAR, GeminiReader, build_prompt, redact
from strategies import model_env, register_schemas

from ghost_reader.schema import validate_schema_yaml

SCHEMA = validate_schema_yaml(
    "name: t\ncolumns:\n- {name: amount, type: integer_money}\nlanguage_hints: [urdu]\n"
).schema_
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20
JPEG = b"\xff\xd8\xff\xe0" + b"0" * 20
WEBP = b"RIFF\x00\x00\x00\x00WEBP" + b"0" * 20
IMAGES = {"image/png": PNG, "image/jpeg": JPEG, "image/webp": WEBP}
GOOD_JSON = json.dumps({"rows": []})

_BLANK_CHARS = " \t\n\r\x0b\x0c\x1c\x1d\x1e\x1f\x85\xa0\u2003\u3000"
blank_keys = st.text(alphabet=_BLANK_CHARS, max_size=12)
missing_or_blank = st.one_of(st.none(), blank_keys)


class FakeApiError(Exception):
    """Stand-in for an SDK error with an HTTP status code."""

    def __init__(self, message: str, code: int | None = None) -> None:
        super().__init__(message)
        self.code = code


class RecordingClient:
    def __init__(self, text: str | None = GOOD_JSON, exc: BaseException | None = None) -> None:
        self.calls: list[dict] = []
        self.models = self
        self._text, self._exc = text, exc

    def generate_content(self, **kw):
        self.calls.append(kw)
        if self._exc is not None:
            raise self._exc

        class _Resp:
            text = self._text

        return _Resp()


class Factory:
    """client_factory that records every call (so tests can assert zero)."""

    def __init__(self, client: RecordingClient | None = None) -> None:
        self.keys: list[str] = []
        self.client = client or RecordingClient()

    def __call__(self, key: str) -> RecordingClient:
        self.keys.append(key)
        return self.client


# --- Property 21 --------------------------------------------------------------


# Feature: ghost-reader, Property 21: Blank API key fails fast with no network
# **Validates: Requirements 3.4, 12.12**
@given(arg=missing_or_blank, env_value=missing_or_blank, use_arg=st.booleans(), mime=st.sampled_from(sorted(IMAGES)))
def test_blank_key_fails_fast_without_client(arg, env_value, use_arg, mime) -> None:
    env = {} if env_value is None else {KEY_ENV_VAR: env_value}
    factory = Factory()
    # Either the explicit argument is blank/missing and env is blank/missing,
    # or only the env carries the (blank) value.
    reader = GeminiReader(api_key=arg if use_arg else None, client_factory=factory, env=env if (not use_arg or arg is None) else {})
    for call in (reader.check_config, lambda: reader.read(IMAGES[mime], SCHEMA)):
        with pytest.raises(ConfigError) as ei:
            call()
        msg = str(ei.value)
        assert KEY_ENV_VAR in msg
        assert "AIza" not in msg
    assert factory.keys == []
    assert factory.client.calls == []


# Feature: ghost-reader, Property 21: Blank API key fails fast with no network
# **Validates: Requirements 3.4, 12.12**
@given(
    key=st.text(alphabet=string.printable, min_size=8, max_size=40).filter(lambda s: s.strip()),
    from_env=st.booleans(),
)
def test_non_blank_key_does_not_raise_config_error(key: str, from_env: bool) -> None:
    factory = Factory()
    if from_env:
        reader = GeminiReader(client_factory=factory, env={KEY_ENV_VAR: key})
    else:
        reader = GeminiReader(api_key=key, client_factory=factory, env={})
    reader.check_config()
    reader.read(PNG, SCHEMA)
    assert factory.keys == [key]


# --- Property 22 --------------------------------------------------------------

_SPECIAL = ".*+?[](){}|^$\\"
_plain_keys = st.text(alphabet=string.printable, min_size=8, max_size=40)
_special_keys = st.text(alphabet=_SPECIAL + "ab1 ", min_size=8, max_size=40)
keys = st.one_of(_plain_keys, _special_keys).filter(lambda s: s.strip() != "")
# Text the reader itself writes; a generated key that is a piece of it is not a leak.
_FIXED = "Gemini request failed: Gemini returned an invalid response empty response rate_limit timeout authentication network ***"


def _safe_key(key: str) -> bool:
    return key not in _FIXED and key.strip() not in _FIXED


def _assert_clean(exc: BaseException, reader: GeminiReader, key: str) -> None:
    texts = [str(exc), repr(exc), repr(reader), str(reader), *map(str, exc.args)]
    for attr in ("message", "details"):
        value = getattr(exc, attr, None)
        if value is not None:
            texts.append(value)
    for text in texts:
        assert key not in text
        assert key.strip() not in text


_error_classes = st.sampled_from([FakeApiError, RuntimeError, ValueError, TimeoutError, ConnectionError])
_codes = st.sampled_from([None, 400, 401, 403, 408, 429, 500, 503, 504])


# Feature: ghost-reader, Property 22: Errors never contain the API key
# **Validates: Requirements 3.3, 12.9**
@given(
    key=keys.filter(_safe_key),
    cls=_error_classes,
    code=_codes,
    prefix=st.sampled_from(["", "bad key: ", "url?key=", "Authorization: Bearer "]),
    suffix=st.sampled_from(["", " rejected", "\n"]),
    twice=st.booleans(),
)
def test_client_errors_never_contain_key(key, cls, code, prefix, suffix, twice) -> None:
    body = f"{prefix}{key}{suffix}"
    message = f"{body} | {body}" if twice else body
    exc = FakeApiError(message, code) if cls is FakeApiError else cls(message)
    factory = Factory(RecordingClient(exc=exc))
    reader = GeminiReader(api_key=key, client_factory=factory, env={})
    with pytest.raises(ReadError) as ei:
        reader.read(PNG, SCHEMA)
    assert len(factory.client.calls) == 1
    _assert_clean(ei.value, reader, key)
    assert ei.value.kind in {"timeout", "rate_limit", "authentication", "network", "busy", "model_unavailable"}


# Feature: ghost-reader, Property 22: Errors never contain the API key
# **Validates: Requirements 3.3, 12.9**
@given(
    key=keys.filter(_safe_key),
    template=st.sampled_from(["{k}", "not json {k}", '{{"rows": "{k}"}}', '{{"rows": [{k}]', '{{"rows": 5, "x": "{k}"}}']),
)
def test_invalid_response_errors_never_contain_key(key: str, template: str) -> None:
    text = template.replace("{k}", key) if "{{" not in template else template.format(k=json.dumps(key)[1:-1])
    reader = GeminiReader(api_key=key, client_factory=Factory(RecordingClient(text=text)), env={})
    with pytest.raises(ReadError) as ei:
        reader.read(PNG, SCHEMA)
    assert ei.value.kind == "invalid_response"
    _assert_clean(ei.value, reader, key)


# Feature: ghost-reader, Property 22: Errors never contain the API key
# **Validates: Requirements 3.3, 12.9**
@given(arg=missing_or_blank)
def test_config_errors_never_contain_key(arg) -> None:
    reader = GeminiReader(api_key=arg, client_factory=Factory(), env={})
    with pytest.raises(ConfigError) as ei:
        reader.read(PNG, SCHEMA)
    assert KEY_ENV_VAR in str(ei.value)
    assert repr(reader) == str(reader)
    if arg and arg.strip():
        pytest.fail("generator should only produce blank keys")


# Feature: ghost-reader, Property 22: Errors never contain the API key
# **Validates: Requirements 3.3, 12.9**
@given(
    key=keys,
    pieces=st.lists(st.text(alphabet=string.printable + "\u0627\u0644", max_size=30), min_size=1, max_size=5),
    pad=st.sampled_from(["", " ", "\t"]),
)
def test_redact_removes_every_occurrence(key: str, pieces: list[str], pad: str) -> None:
    secret = pad + key + pad
    text = secret.join(pieces)
    out = redact(text, secret)
    assert secret not in out
    assert secret.strip() not in out
    # Case-sensitive exact match: a different-case copy is left alone.
    swapped = key.swapcase()
    if swapped != key and swapped.strip():
        assert redact(swapped, secret) == swapped


# Short keys (< 4 chars): chosen behaviour is to redact them like any other key.
# Safety wins over readability, so every exact occurrence becomes "***". The
# message stays non-empty, and kind/type information (the ``kind`` attribute) is
# kept so the failure is still diagnosable.
# Feature: ghost-reader, Property 22: Errors never contain the API key
# **Validates: Requirements 3.3, 12.9**
@given(key=st.text(alphabet=string.ascii_letters + string.digits, min_size=1, max_size=3), code=_codes)
def test_short_keys_are_redacted_but_messages_survive(key: str, code) -> None:
    exc = FakeApiError(f"boom {key} boom", code)
    reader = GeminiReader(api_key=key, client_factory=Factory(RecordingClient(exc=exc)), env={})
    with pytest.raises(ReadError) as ei:
        reader.read(PNG, SCHEMA)
    assert ei.value.message.strip() != ""
    assert ei.value.details and ei.value.details.strip() != ""
    assert ei.value.kind in {"timeout", "rate_limit", "authentication", "network", "busy", "model_unavailable"}
    assert key not in ei.value.message
    assert key not in (ei.value.details or "")
    # A short key can occur in the class name by chance; repr must simply carry no key field.
    assert repr(reader) == f"GeminiReader(model={reader.model!r})"
    assert redact("xyz", key) == "xyz".replace(key, "***")


# --- Property 23 --------------------------------------------------------------


# Feature: ghost-reader, Property 23: Prompt carries the whole schema
# **Validates: Requirements 3.6**
@given(schema=register_schemas())
def test_prompt_carries_whole_schema(schema) -> None:
    prompt = build_prompt(schema)
    for col in schema.columns:
        assert col.name in prompt
        assert col.type.value in prompt
        for value in col.values or []:
            assert value in prompt
    for hint in schema.language_hints:
        assert hint.value in prompt
    assert "null" in prompt and "NEVER guess" in prompt
    assert "box_2d" in prompt and "[y_min, x_min, y_max, x_max]" in prompt and "0-1000" in prompt
    for level in ("high", "medium", "low"):
        assert level in prompt


# Feature: ghost-reader, Property 23: Prompt carries the whole schema
# **Validates: Requirements 3.6**
@given(
    schema=register_schemas(),
    mime=st.sampled_from(sorted(IMAGES)),
    explicit=model_env(),
    env_value=model_env(),
)
def test_request_contains_prompt_image_and_resolved_model(schema, mime, explicit, env_value) -> None:
    env = {} if env_value is None else {MODEL_ENV_VAR: env_value}
    client = RecordingClient()
    reader = GeminiReader(api_key="k" * 12, model=explicit, client_factory=Factory(client), env=env)
    reader.read(IMAGES[mime], schema)
    assert len(client.calls) == 1
    kw = client.calls[0]
    if explicit is not None and explicit.strip():
        expected = explicit.strip()
    elif env_value is not None and env_value.strip():
        expected = env_value.strip()
    else:
        expected = DEFAULT_MODEL
    assert kw["model"] == expected
    contents = kw["contents"]
    assert build_prompt(schema) in contents
    parts = [c for c in contents if not isinstance(c, str)]
    assert len(parts) == 1
    assert parts[0].inline_data.mime_type == mime
    assert parts[0].inline_data.data == IMAGES[mime]
