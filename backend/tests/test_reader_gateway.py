"""Example tests for Reader_Gateway: error table, secrecy, models and settings.

Feature: page-review, task 9.8
**Validates: Requirements 8.7, 8.10, 8.12, 8.14, 8.24, 8.25, 8.27, 8.31, 9.4**
"""
from __future__ import annotations

import logging
from pathlib import Path

import pytest

from app.services.messages import ErrorCode
from app.services.reader_gateway import (
    DEFAULT_MODEL_NAME,
    ERROR_TABLE,
    ReaderGateway,
    ReadFailure,
    ReadSuccess,
)
from ghost_reader import ConfigError, ImageError, ReadError, load_bundled_schema
from tests.helpers import (
    PRIMARY_TEST_MODEL,
    FakeReaderFactory,
    RecordingSleeper,
    make_settings,
    png_bytes,
    raw_page,
    raw_row,
)

SCHEMA = load_bundled_schema("khata")
IMAGE = png_bytes(32, 32, seed=3)
CFG_DIR = Path("unused-settings-dir")
FALLBACK = "fallback-test-model"

# kind -> (HTTP status, code, Retry-After)
EXPECTED_TABLE = {
    "busy": (503, ErrorCode.READER_BUSY, 60),
    "rate_limit": (429, ErrorCode.READER_RATE_LIMITED, 60),
    "timeout": (504, ErrorCode.READER_TIMEOUT, 60),
    "model_unavailable": (503, ErrorCode.READER_MODEL_UNAVAILABLE, None),
    "network": (502, ErrorCode.READER_UNREACHABLE, 60),
    "invalid_response": (502, ErrorCode.READER_INVALID_RESPONSE, None),
    "too_many_rows": (422, ErrorCode.READER_TOO_MANY_ROWS, None),
    "authentication": (503, ErrorCode.READER_NOT_CONFIGURED, None),
}


def _page():
    return raw_page([raw_row()])


def _gateway(script, *, primary=PRIMARY_TEST_MODEL, **overrides):
    factory = FakeReaderFactory(script, primary=primary)
    sleeper = RecordingSleeper()
    cfg = make_settings(CFG_DIR, **overrides)
    return ReaderGateway(factory, sleeper, cfg), factory, sleeper


def _read(script, **kwargs):
    gateway, factory, sleeper = _gateway(script, **kwargs)
    return gateway.read(IMAGE, SCHEMA, 2024), factory, sleeper


@pytest.mark.parametrize("kind", sorted(EXPECTED_TABLE))
def test_kind_maps_to_status_code_and_retry_after(kind):
    status, code, retry_after = EXPECTED_TABLE[kind]
    # Three outcomes cover busy retries; no fallback so the primary error is final.
    outcome, _, _ = _read(
        {PRIMARY_TEST_MODEL: [ReadError(kind=kind)] * 3}, fallback_model=None
    )
    assert isinstance(outcome, ReadFailure)
    assert (outcome.http_status, outcome.error_code, outcome.retry_after_seconds) == (
        status,
        code,
        retry_after,
    )
    assert outcome.kind == kind
    assert ERROR_TABLE[kind].error_code == code


def test_unknown_kind_maps_to_reader_unreachable():
    outcome, factory, _ = _read(
        {PRIMARY_TEST_MODEL: [ReadError(kind="something_new")]}, fallback_model=None
    )
    assert isinstance(outcome, ReadFailure)
    assert outcome.error_code == ErrorCode.READER_UNREACHABLE
    assert outcome.http_status == 502
    assert outcome.retry_after_seconds == 60
    assert len(factory.calls) == 1


def test_config_error_maps_to_reader_not_configured():
    outcome, factory, _ = _read({PRIMARY_TEST_MODEL: [ConfigError("no key")]})
    assert isinstance(outcome, ReadFailure)
    assert outcome.error_code == ErrorCode.READER_NOT_CONFIGURED
    assert outcome.http_status == 503
    assert outcome.retry_after_seconds is None
    assert outcome.fallback_used is False
    assert factory.calls == [PRIMARY_TEST_MODEL]


@pytest.mark.parametrize(
    ("code", "status", "error_code"),
    [
        ("empty", 422, ErrorCode.IMAGE_EMPTY),
        ("too_large", 413, ErrorCode.IMAGE_TOO_LARGE),
        ("unsupported_format", 422, ErrorCode.IMAGE_UNSUPPORTED_FORMAT),
        ("undecodable", 422, ErrorCode.IMAGE_UNDECODABLE),
        ("never_heard_of_it", 422, ErrorCode.IMAGE_UNDECODABLE),
    ],
)
def test_image_error_codes_are_mapped_without_retry_or_fallback(code, status, error_code):
    outcome, factory, sleeper = _read({PRIMARY_TEST_MODEL: [ImageError(code)]})
    assert isinstance(outcome, ReadFailure)
    assert (outcome.http_status, outcome.error_code) == (status, error_code)
    assert outcome.retry_after_seconds is None
    assert factory.calls == [PRIMARY_TEST_MODEL]
    assert sleeper.waits == []


class SecretReadError(ReadError):
    """ReadError whose ``message`` and ``details`` must never be read."""

    SECRET = "AIza-FAKE-SECRET-KEY"

    def __init__(self, kind: str) -> None:
        Exception.__init__(self, self.SECRET)
        self.kind = kind

    @property
    def message(self) -> str:  # type: ignore[override]
        raise AssertionError("gateway read exc.message")

    @property
    def details(self) -> str:  # type: ignore[override]
        raise AssertionError("gateway read exc.details")


def test_gateway_never_reads_message_or_details(caplog):
    caplog.set_level(logging.DEBUG)
    outcome, _, _ = _read(
        {
            PRIMARY_TEST_MODEL: [SecretReadError("busy")] * 3,
            FALLBACK: [SecretReadError("model_unavailable")],
        }
    )
    assert isinstance(outcome, ReadFailure)
    assert outcome.error_code == ErrorCode.READER_BUSY
    assert SecretReadError.SECRET not in caplog.text
    assert SecretReadError.SECRET not in repr(outcome)


def test_primary_success_reports_model_and_models_tried():
    outcome, factory, sleeper = _read({PRIMARY_TEST_MODEL: [_page()]})
    assert isinstance(outcome, ReadSuccess)
    assert outcome.model_used == PRIMARY_TEST_MODEL
    assert outcome.fallback_used is False
    assert outcome.models_tried == [PRIMARY_TEST_MODEL]
    assert outcome.attempts == 1
    assert factory.calls == [PRIMARY_TEST_MODEL]
    assert sleeper.waits == []


def test_fallback_success_reports_fallback_model_and_both_names():
    outcome, factory, sleeper = _read(
        {
            PRIMARY_TEST_MODEL: [ReadError(kind="busy")] * 3,
            FALLBACK: [_page()],
        }
    )
    assert isinstance(outcome, ReadSuccess)
    assert outcome.model_used == FALLBACK
    assert outcome.fallback_used is True
    assert outcome.models_tried == [PRIMARY_TEST_MODEL, FALLBACK]
    assert outcome.attempts == 4
    assert factory.calls == [PRIMARY_TEST_MODEL] * 3 + [FALLBACK]
    assert sleeper.waits == [2.0, 6.0]


def test_failure_after_fallback_failure_keeps_primary_error_and_no_model():
    outcome, _, _ = _read(
        {
            PRIMARY_TEST_MODEL: [ReadError(kind="model_unavailable")],
            FALLBACK: [ReadError(kind="timeout")],
        }
    )
    assert isinstance(outcome, ReadFailure)
    assert outcome.error_code == ErrorCode.READER_MODEL_UNAVAILABLE
    assert outcome.fallback_used is False
    assert outcome.model_used is None
    assert outcome.models_tried == [PRIMARY_TEST_MODEL, FALLBACK]


def test_blank_reader_model_name_becomes_placeholder_for_comparison():
    # The primary reports a blank name, so it is recorded as the placeholder.
    outcome, factory, _ = _read(
        {"": [_page()]}, primary="", fallback_model=FALLBACK
    )
    assert isinstance(outcome, ReadSuccess)
    assert outcome.models_tried == [DEFAULT_MODEL_NAME]
    assert outcome.model_used == DEFAULT_MODEL_NAME


def test_fallback_equal_to_placeholder_is_not_called_for_blank_primary():
    outcome, factory, _ = _read(
        {"": [ReadError(kind="model_unavailable")]},
        primary="",
        fallback_model=DEFAULT_MODEL_NAME,
    )
    assert isinstance(outcome, ReadFailure)
    assert factory.calls == [""]
    assert outcome.models_tried == [DEFAULT_MODEL_NAME]


def test_fallback_equal_to_primary_makes_no_second_call():
    outcome, factory, _ = _read(
        {PRIMARY_TEST_MODEL: [ReadError(kind="model_unavailable")]},
        fallback_model=PRIMARY_TEST_MODEL,
    )
    assert isinstance(outcome, ReadFailure)
    assert factory.calls == [PRIMARY_TEST_MODEL]
    assert outcome.models_tried == [PRIMARY_TEST_MODEL]
    assert outcome.attempts == 1


def test_retries_zero_means_one_primary_call_then_fallback():
    outcome, factory, sleeper = _read(
        {PRIMARY_TEST_MODEL: [ReadError(kind="busy")], FALLBACK: [_page()]},
        busy_retries=0,
    )
    assert isinstance(outcome, ReadSuccess)
    assert factory.calls == [PRIMARY_TEST_MODEL, FALLBACK]
    assert sleeper.waits == []


def test_retries_one_means_two_primary_calls_with_first_wait():
    outcome, factory, sleeper = _read(
        {PRIMARY_TEST_MODEL: [ReadError(kind="busy")] * 2},
        busy_retries=1,
        fallback_model=None,
    )
    assert isinstance(outcome, ReadFailure)
    assert outcome.attempts == 2
    assert factory.calls == [PRIMARY_TEST_MODEL] * 2
    assert sleeper.waits == [2.0]
