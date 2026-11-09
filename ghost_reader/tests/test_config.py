"""Model resolution and single-literal tests.

The network guard trip (Req 14.6) is covered by
tests/test_harness.py::test_network_guard_blocks_connect_and_names_host_and_port.
"""

from pathlib import Path

from hypothesis import given
from hypothesis import strategies as st

import ghost_reader
from ghost_reader.config import DEFAULT_MODEL, MODEL_ENV_VAR, resolve_model
from strategies import model_env


def _env(value: str | None) -> dict[str, str]:
    return {} if value is None else {MODEL_ENV_VAR: value}


# Feature: ghost-reader, Property 27: Model resolution precedence
# **Validates: Requirements 3.2, 3.13, 15.13**
@given(explicit=model_env(), env_value=model_env())
def test_model_resolution_precedence(explicit: str | None, env_value: str | None) -> None:
    result = resolve_model(explicit, _env(env_value))
    assert result.strip() != ""
    assert result == result.strip()
    if explicit is not None and explicit.strip():
        assert result == explicit.strip()
    elif env_value is not None and env_value.strip():
        assert result == env_value.strip()
    else:
        assert result == DEFAULT_MODEL


def test_explicit_wins_over_env() -> None:
    assert resolve_model(" model-a ", {MODEL_ENV_VAR: "model-b"}) == "model-a"


def test_env_wins_over_default() -> None:
    assert resolve_model(None, {MODEL_ENV_VAR: " model-b\n"}) == "model-b"


def test_blank_or_whitespace_env_gives_default() -> None:
    for blank in ("", " ", "\t", " \n "):
        assert resolve_model(None, {MODEL_ENV_VAR: blank}) == DEFAULT_MODEL
    assert resolve_model("  ", {}) == DEFAULT_MODEL


def test_default_model_literal_appears_exactly_once_in_config() -> None:
    src_dir = Path(ghost_reader.__file__).resolve().parent
    counts: dict[str, int] = {}
    for path in src_dir.rglob("*"):
        if path.is_file() and "__pycache__" not in path.parts:
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            n = text.count(DEFAULT_MODEL)
            if n:
                counts[path.relative_to(src_dir).as_posix()] = n
    assert counts == {"config.py": 1}
