"""Tests for the fake extractor helpers and the query strategies (task 11.2)."""
from __future__ import annotations

import threading

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app import dependencies as deps
from app.queries.intent import Intent
from app.services.name_matcher import name_key
from ghost_reader.errors import ReadError
from tests.helpers.extractors import FakeExtractor, FakeExtractorProvider
from tests.strategies_reminders import (
    extractor_outcomes,
    intents,
    noisy_variants,
    query_names,
)


def test_extractor_counts_calls_and_records_transcripts():
    intent = Intent("total_outstanding")
    fake = FakeExtractor(intent)
    assert fake.extract("a") is intent
    assert fake.extract("b") is intent
    assert fake.calls == 2
    assert fake.transcripts == ["a", "b"]


def test_extractor_raises_exception_outcome_and_still_counts():
    fake = FakeExtractor(ReadError("x", kind="busy"))
    with pytest.raises(ReadError) as info:
        fake.extract("q")
    assert info.value.kind == "busy"
    assert fake.calls == 1 and fake.transcripts == ["q"]


def test_extractor_returns_non_intent_objects_untouched():
    assert FakeExtractor({"kind": "x"}).extract("q") == {"kind": "x"}


def test_release_event_blocks_until_set():
    release = threading.Event()
    fake = FakeExtractor(Intent("unknown"), release=release)
    results = []
    worker = threading.Thread(target=lambda: results.append(fake.extract("q")))
    worker.start()
    worker.join(timeout=0.2)
    assert worker.is_alive() and results == []
    release.set()
    worker.join(timeout=5)
    assert results == [Intent("unknown")]


def test_provider_counts_requests_and_returns_extractor_or_none():
    fake = FakeExtractor(Intent("unknown"))
    provider = FakeExtractorProvider(fake)
    assert provider() is fake and provider() is fake
    assert provider.calls == 2
    empty = FakeExtractorProvider(None)
    assert empty() is None and empty.calls == 1


def test_reminder_client_uses_fake_provider_by_default(reminder_client):
    from app.main import app

    holder = app.dependency_overrides[deps.get_extractor_provider]()
    assert isinstance(reminder_client.provider.extractor_provider, FakeExtractorProvider)
    assert holder() is None
    assert reminder_client.provider.extractor_provider.calls == 1
    fake = FakeExtractor(Intent("top_overdue"))
    reminder_client.provider.extractor_provider = FakeExtractorProvider(fake)
    assert holder() is fake


@given(name=query_names())
def test_query_names_are_nonempty_fixed_points(name):
    assert name and name_key(name) == name
    assert Intent.balance(name).customer_name == name


@given(intent=intents())
def test_intents_respect_name_rules(intent):
    if intent.kind == "customer_balance":
        assert intent.customer_name and name_key(intent.customer_name) == intent.customer_name
    else:
        assert intent.customer_name is None


@given(variant=noisy_variants("ahmed ka kitna udhaar hai"))
def test_noisy_variants_keep_the_name_and_only_add_noise(variant):
    assert name_key(variant).split()[0] == name_key("ahmed")
    assert len(variant) < 200


@given(outcome=extractor_outcomes())
def test_extractor_outcomes_are_usable_by_the_fake(outcome):
    fake = FakeExtractor(outcome)
    if isinstance(outcome, BaseException):
        with pytest.raises(type(outcome)):
            fake.extract("q")
        if isinstance(outcome, ReadError):
            assert outcome.kind in {
                "busy", "rate_limit", "timeout", "authentication",
                "network", "model_unavailable", "invalid_response",
            }
    else:
        assert fake.extract("q") is outcome
    assert fake.calls == 1


def test_outcomes_cover_every_documented_category():
    seen = set()

    @given(outcome=extractor_outcomes())
    def collect(outcome):
        seen.add(type(outcome).__name__)

    collect()
    assert {"Intent", "ReadError", "TimeoutError", "NoneType"} <= seen
