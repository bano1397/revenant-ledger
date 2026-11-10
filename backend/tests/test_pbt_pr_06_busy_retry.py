"""Property 11 (PBT-PR-6): only ``busy`` is retried, with the configured waits.

Feature: page-review, Property 11
**Validates: Requirements 8.7, 8.8, 8.9, 8.10, 8.11**
"""
from __future__ import annotations

from pathlib import Path

from hypothesis import given, strategies as st

from app.services.reader_gateway import ReadFailure, ReaderGateway, ReadSuccess
from ghost_reader import ConfigError, ImageError, ReadError, load_bundled_schema
from tests.helpers import (
    FakeReaderFactory,
    RecordingSleeper,
    make_settings,
    png_bytes,
    raw_page,
    raw_row,
)

KINDS = (
    "busy",
    "rate_limit",
    "timeout",
    "authentication",
    "network",
    "invalid_response",
    "too_many_rows",
    "model_unavailable",
)
EXTRA = ("image_error", "config_error")
WAITS = [2.0, 6.0]

SCHEMA = load_bundled_schema("khata")
IMAGE = png_bytes()
PAGE = raw_page([raw_row()], written_total="100")

# "ok" is success; any other token is an error outcome.
outcome_tokens = st.sampled_from(("ok",) + KINDS + EXTRA)
# Three entries are always enough: the gateway never makes more than 3 calls.
sequences = st.lists(outcome_tokens, min_size=3, max_size=3)
# Bias towards busy so multi-retry paths are covered often.
biased_sequences = st.lists(
    st.sampled_from(("busy", "busy", "ok") + KINDS + EXTRA), min_size=3, max_size=3
)


def _outcome(token: str):
    if token == "ok":
        return PAGE
    if token == "image_error":
        return ImageError("undecodable")
    if token == "config_error":
        return ConfigError("not configured")
    return ReadError("provider text", kind=token)


def _expected(tokens: list[str]) -> tuple[int, str]:
    """Model: number of calls and the token that ended the run."""
    for index, token in enumerate(tokens):
        if token != "busy":
            return index + 1, token
    return len(tokens), "busy"


def _run(tokens: list[str]):
    factory = FakeReaderFactory({"primary-test-model": [_outcome(t) for t in tokens]})
    sleeper = RecordingSleeper()
    # The gateway never touches the filesystem, so a placeholder path is enough.
    settings = make_settings(Path("unused-dir"), fallback_model=None)
    outcome = ReaderGateway(factory, sleeper, settings).read(IMAGE, SCHEMA, 2024)
    return outcome, factory, sleeper


@given(st.one_of(sequences, biased_sequences))
def test_only_busy_is_retried_with_configured_waits(tokens):
    outcome, factory, sleeper = _run(tokens)
    calls, ended_with = _expected(tokens)

    assert len(factory.calls) == calls <= 3
    retries = calls - 1
    assert sleeper.waits == WAITS[:retries]
    # A retry happens only immediately after busy.
    assert all(t == "busy" for t in tokens[:retries])
    # Every call used a freshly created reader.
    assert len(factory.readers) == calls
    assert len({id(r) for r in factory.readers}) == calls
    assert factory.calls == [factory.primary] * calls

    if ended_with == "ok":
        assert isinstance(outcome, ReadSuccess)
        assert outcome.attempts == calls
        assert outcome.fallback_used is False
    else:
        assert isinstance(outcome, ReadFailure)
        assert outcome.attempts == calls


@given(st.integers(min_value=0, max_value=2))
def test_busy_then_success_equals_first_attempt_success(busy_count):
    outcome, factory, sleeper = _run(["busy"] * busy_count + ["ok"] + ["ok"] * (2 - busy_count))
    baseline, _, _ = _run(["ok", "ok", "ok"])

    assert isinstance(outcome, ReadSuccess) and isinstance(baseline, ReadSuccess)
    assert outcome.result == baseline.result
    assert outcome.model_used == baseline.model_used
    assert outcome.models_tried == baseline.models_tried
    assert outcome.attempts == len(factory.calls) == busy_count + 1
    assert sleeper.waits == WAITS[:busy_count]


def test_three_busy_outcomes_stop_after_three_calls():
    outcome, factory, sleeper = _run(["busy", "busy", "busy"])
    assert isinstance(outcome, ReadFailure)
    assert outcome.kind == "busy"
    assert outcome.attempts == 3
    assert len(factory.calls) == 3
    assert sleeper.waits == WAITS
