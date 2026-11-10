"""PBT-PR-17: the fallback is configured only by a non-blank value that differs from the primary.

# Feature: page-review, Property 15: The fallback is configured only by a non-blank value
# that differs from the primary
"""
from __future__ import annotations

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from app.config import get_settings
from app.services.messages import ErrorCode
from app.services.reader_gateway import ReaderGateway, ReadFailure, ReadSuccess
from ghost_reader import ReadError, load_bundled_schema
from tests.helpers import (
    PRIMARY_TEST_MODEL,
    FakeReaderFactory,
    RecordingSleeper,
    png_bytes,
    raw_page,
    raw_row,
)

ENV_NAME = "GHOST_READER_FALLBACK_MODEL"
_WS = st.text(alphabet=" \t\n", max_size=3)
_NAME = st.text(
    alphabet="abcdefghijklmnopqrstuvwxyz0123456789-.", min_size=1, max_size=12
).filter(lambda s: s != PRIMARY_TEST_MODEL)


@st.composite
def fallback_env_values(draw: st.DrawFn) -> str | None:
    """Unset, blank, padded, equal-to-primary (padded or not) or different values."""
    kind = draw(st.sampled_from(["unset", "blank", "different", "same"]))
    if kind == "unset":
        return None
    if kind == "blank":
        return draw(_WS)
    core = draw(_NAME) if kind == "different" else PRIMARY_TEST_MODEL
    return draw(_WS) + core + draw(_WS)


def _expected_fallback(value: str | None) -> str | None:
    stripped = (value or "").strip()
    if stripped and stripped != PRIMARY_TEST_MODEL:
        return stripped
    return None


SCHEMA = load_bundled_schema("khata")
IMAGE = png_bytes()
_OK = raw_page([raw_row()])


def _primary_outcomes(trigger: str) -> list[Exception]:
    if trigger == "busy":
        return [ReadError(kind="busy")] * 3
    # model_unavailable at the first attempt
    return [ReadError(kind="model_unavailable")]


@settings(suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(value=fallback_env_values(), trigger=st.sampled_from(["busy", "model_unavailable"]))
def test_fallback_active_only_for_nonblank_different_value(
    monkeypatch: pytest.MonkeyPatch, value: str | None, trigger: str
) -> None:
    """**Validates: Requirements 8.20, 8.21**"""
    if value is None:
        monkeypatch.delenv(ENV_NAME, raising=False)
    else:
        monkeypatch.setenv(ENV_NAME, value)
    cfg = get_settings()
    expected = _expected_fallback(value)
    assert cfg.fallback_model == ((value or "").strip() or None)

    primary = _primary_outcomes(trigger)
    script: dict[str, list] = {PRIMARY_TEST_MODEL: list(primary)}
    if expected is not None:
        script[expected] = [_OK]
    factory = FakeReaderFactory(script)
    sleeper = RecordingSleeper()
    outcome = ReaderGateway(factory, sleeper, cfg).read(IMAGE, SCHEMA, 2024)
    expected_waits = [2.0, 6.0] if trigger == "busy" else []

    if expected is not None:
        assert isinstance(outcome, ReadSuccess)
        assert outcome.fallback_used is True
        assert outcome.model_used == expected
        assert outcome.models_tried == [PRIMARY_TEST_MODEL, expected]
        assert factory.calls == [PRIMARY_TEST_MODEL] * len(primary) + [expected]
    else:
        # No fallback script exists, so any fallback call would raise AssertionError.
        assert isinstance(outcome, ReadFailure)
        assert outcome.fallback_used is False
        assert outcome.models_tried == [PRIMARY_TEST_MODEL]
        assert factory.calls == [PRIMARY_TEST_MODEL] * len(primary)
        code = (
            ErrorCode.READER_BUSY if trigger == "busy" else ErrorCode.READER_MODEL_UNAVAILABLE
        )
        assert outcome.error_code == code
    assert sleeper.waits == expected_waits


@pytest.mark.parametrize(
    "value, expected",
    [
        (None, None),
        ("", None),
        ("   ", None),
        (PRIMARY_TEST_MODEL, None),
        (f"  {PRIMARY_TEST_MODEL}\n", None),
        ("  fallback-x  ", "fallback-x"),
    ],
)
def test_fallback_examples(monkeypatch: pytest.MonkeyPatch, value, expected) -> None:
    if value is None:
        monkeypatch.delenv(ENV_NAME, raising=False)
    else:
        monkeypatch.setenv(ENV_NAME, value)
    assert _expected_fallback(value) == expected
    assert get_settings().fallback_model == ((value or "").strip() or None)
