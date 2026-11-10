"""PBT-PR-14 / Property 12: the fallback attempt sequence is fixed by where the primary stops.

**Validates: Requirements 8.8, 8.22, 8.29, 8.32**
"""
from __future__ import annotations

from pathlib import Path

from hypothesis import given, settings, strategies as st

from app.services.reader_gateway import ReaderGateway, ReadFailure, ReadSuccess
from ghost_reader import ReadError, load_bundled_schema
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
IMAGE = png_bytes(32, 32, seed=1)
# The gateway never touches these directories; they only fill Settings.
CFG_DIR = Path("unused-settings-dir")
EXPECTED_WAITS = [2.0, 6.0]
FAILURE_KINDS = [
    "busy",
    "model_unavailable",
    "timeout",
    "rate_limit",
    "authentication",
    "network",
    "invalid_response",
    "too_many_rows",
]

fallback_names = st.text(
    alphabet="abcdefghijklmnopqrstuvwxyz-0123456789", min_size=1, max_size=12
).filter(lambda n: n != PRIMARY_TEST_MODEL)

# An outcome is a failure kind, or None for success.
outcomes = st.one_of(st.none(), st.sampled_from(FAILURE_KINDS))


def _to_outcome(kind: str | None):
    if kind is None:
        return raw_page([raw_row()])
    return ReadError(kind=kind)


def _run(primary: list, fallback: list, fallback_name: str):
    factory = FakeReaderFactory(
        {PRIMARY_TEST_MODEL: primary, fallback_name: fallback}
    )
    sleeper = RecordingSleeper()
    cfg = make_settings(CFG_DIR, fallback_model=fallback_name)
    result = ReaderGateway(factory, sleeper, cfg).read(IMAGE, SCHEMA, None)
    return result, factory, sleeper


@settings(max_examples=30, deadline=None)
@given(fallback_name=fallback_names, fallback_kind=outcomes)
def test_busy_three_times_then_fallback_once(fallback_name, fallback_kind):
    primary = [ReadError(kind="busy") for _ in range(3)]
    result, factory, sleeper = _run(
        primary, [_to_outcome(fallback_kind)], fallback_name
    )

    assert factory.calls == [PRIMARY_TEST_MODEL] * 3 + [fallback_name]
    assert sleeper.waits == EXPECTED_WAITS
    assert result.attempts == 4 == len(factory.calls)
    assert result.models_tried == [PRIMARY_TEST_MODEL, fallback_name]
    if fallback_kind is None:
        assert isinstance(result, ReadSuccess)
        assert result.fallback_used is True
        assert result.model_used == fallback_name
    else:
        assert isinstance(result, ReadFailure)
        assert result.kind == "busy"  # the primary's error wins


@settings(max_examples=30, deadline=None)
@given(
    k=st.integers(min_value=1, max_value=3),
    fallback_name=fallback_names,
    fallback_kind=outcomes,
)
def test_busy_then_model_unavailable_at_attempt_k(k, fallback_name, fallback_kind):
    primary = [ReadError(kind="busy") for _ in range(k - 1)]
    primary.append(ReadError(kind="model_unavailable"))
    result, factory, sleeper = _run(
        primary, [_to_outcome(fallback_kind)], fallback_name
    )

    assert factory.calls == [PRIMARY_TEST_MODEL] * k + [fallback_name]
    assert sleeper.waits == EXPECTED_WAITS[: k - 1]
    assert result.attempts == k + 1 == len(factory.calls)
    assert result.models_tried == [PRIMARY_TEST_MODEL, fallback_name]
    if fallback_kind is None:
        assert isinstance(result, ReadSuccess)
        assert result.fallback_used is True
    else:
        assert isinstance(result, ReadFailure)
        assert result.kind == "model_unavailable"


@settings(max_examples=100, deadline=None)
@given(
    primary_kinds=st.lists(outcomes, min_size=3, max_size=3),
    fallback_kind=outcomes,
    fallback_name=fallback_names,
)
def test_total_attempts_never_exceed_four(primary_kinds, fallback_kind, fallback_name):
    primary = [_to_outcome(kind) for kind in primary_kinds]
    result, factory, sleeper = _run(
        primary, [_to_outcome(fallback_kind)], fallback_name
    )

    assert 1 <= result.attempts <= 4
    assert result.attempts == len(factory.calls)
    assert len(sleeper.waits) <= 2
    assert sleeper.waits == EXPECTED_WAITS[: len(sleeper.waits)]
    assert factory.calls.count(PRIMARY_TEST_MODEL) <= 3
    assert factory.calls.count(fallback_name) <= 1
    # The fallback, when used, is always the last call and never waited for.
    if fallback_name in factory.calls:
        assert factory.calls[-1] == fallback_name
        assert len(sleeper.waits) == factory.calls.count(PRIMARY_TEST_MODEL) - 1
