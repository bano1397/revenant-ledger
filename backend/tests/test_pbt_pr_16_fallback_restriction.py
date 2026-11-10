"""PBT-PR-16 / Property 14: the fallback is limited to busy and model_unavailable,
and the primary error wins.

**Validates: Requirements 8.23, 8.27**
"""
from __future__ import annotations

from pathlib import Path

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from app.services.reader_gateway import (
    ERROR_TABLE,
    IMAGE_ERROR_TABLE,
    KIND_CONFIG,
    KIND_IMAGE,
    ReaderGateway,
    ReadFailure,
)
from ghost_reader import ConfigError, ImageError, ReadError, load_bundled_schema
from tests.helpers import (
    PRIMARY_TEST_MODEL,
    FakeReaderFactory,
    RecordingSleeper,
    make_settings,
    png_bytes,
)

FALLBACK_MODEL = "fallback-test-model"
NON_FALLBACK_KINDS = (
    "timeout",
    "rate_limit",
    "authentication",
    "network",
    "invalid_response",
    "too_many_rows",
)
ALL_READ_KINDS = (*NON_FALLBACK_KINDS, "busy", "model_unavailable")
BUSY_RETRIES = 2

_SCHEMA = load_bundled_schema("khata")
_IMAGE = png_bytes()

PBT = settings(
    max_examples=60,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)


@st.composite
def non_fallback_errors(draw) -> Exception:
    """A primary failure that must never reach the Fallback_Model."""
    choice = draw(st.sampled_from([*NON_FALLBACK_KINDS, "image", "config"]))
    if choice == "image":
        return ImageError(draw(st.sampled_from(sorted(IMAGE_ERROR_TABLE))))
    if choice == "config":
        return ConfigError("config problem")
    return ReadError(kind=choice)


@st.composite
def any_fallback_failure(draw) -> Exception:
    """Any failure the Fallback_Model may return."""
    choice = draw(st.sampled_from([*ALL_READ_KINDS, "image", "config"]))
    if choice == "image":
        return ImageError(draw(st.sampled_from(sorted(IMAGE_ERROR_TABLE))))
    if choice == "config":
        return ConfigError("config problem")
    return ReadError(kind=choice)


@st.composite
def primary_script(draw) -> tuple[list[Exception], str]:
    """Primary outcomes ending in busy (retries used up) or model_unavailable at attempt k."""
    if draw(st.booleans()):
        return [ReadError(kind="busy") for _ in range(BUSY_RETRIES + 1)], "busy"
    k = draw(st.integers(min_value=1, max_value=BUSY_RETRIES + 1))
    outcomes: list[Exception] = [ReadError(kind="busy") for _ in range(k - 1)]
    outcomes.append(ReadError(kind="model_unavailable"))
    return outcomes, "model_unavailable"


def _gateway(
    tmp_path: Path, script: dict[str, list]
) -> tuple[ReaderGateway, FakeReaderFactory]:
    factory = FakeReaderFactory(script)
    cfg = make_settings(
        tmp_path, fallback_model=FALLBACK_MODEL, busy_retries=BUSY_RETRIES
    )
    return ReaderGateway(factory, RecordingSleeper(), cfg), factory


@PBT
@given(error=non_fallback_errors())
def test_fallback_never_called_for_other_primary_errors(
    tmp_path: Path, error: Exception
) -> None:
    gateway, factory = _gateway(
        tmp_path,
        {PRIMARY_TEST_MODEL: [error], FALLBACK_MODEL: [ReadError(kind="busy")]},
    )

    outcome = gateway.read(_IMAGE, _SCHEMA, 2024)

    assert isinstance(outcome, ReadFailure)
    assert FALLBACK_MODEL not in factory.calls
    assert factory.calls == [PRIMARY_TEST_MODEL]
    assert outcome.models_tried == [PRIMARY_TEST_MODEL]
    assert outcome.attempts == 1
    assert outcome.fallback_used is False
    assert outcome.model_used is None
    if isinstance(error, ReadError):
        row = ERROR_TABLE[error.kind]
        assert outcome.kind == error.kind
    elif isinstance(error, ImageError):
        row = IMAGE_ERROR_TABLE[error.code]
        assert outcome.kind == KIND_IMAGE
    else:
        row = ERROR_TABLE[KIND_CONFIG]
        assert outcome.kind == KIND_CONFIG
    assert outcome.error_code == row.error_code
    assert outcome.http_status == row.http_status


@PBT
@given(primary=primary_script(), fallback_error=any_fallback_failure())
def test_primary_error_wins_when_fallback_fails(
    tmp_path: Path, primary: tuple[list[Exception], str], fallback_error: Exception
) -> None:
    primary_outcomes, last_kind = primary
    gateway, factory = _gateway(
        tmp_path,
        {PRIMARY_TEST_MODEL: primary_outcomes, FALLBACK_MODEL: [fallback_error]},
    )

    outcome = gateway.read(_IMAGE, _SCHEMA, 2024)

    expected = ERROR_TABLE[last_kind]
    assert isinstance(outcome, ReadFailure)
    assert factory.calls == [PRIMARY_TEST_MODEL] * len(primary_outcomes) + [
        FALLBACK_MODEL
    ]
    assert outcome.kind == last_kind
    assert outcome.error_code == expected.error_code
    assert outcome.http_status == expected.http_status
    assert outcome.retry_after_seconds == expected.retry_after_seconds
    assert outcome.fallback_used is False
    assert outcome.model_used is None
    assert outcome.models_tried == [PRIMARY_TEST_MODEL, FALLBACK_MODEL]
    assert outcome.attempts == len(primary_outcomes) + 1
