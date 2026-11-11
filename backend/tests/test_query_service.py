"""Unit tests for queries/query_service.py and the Gemini-enabled provider branch."""
from __future__ import annotations

import threading
import time
from datetime import date
from pathlib import Path

import pytest
from fastapi import HTTPException
from ghost_reader.errors import ReadError

from app.dependencies import get_extractor_provider
from app.queries.gemini_extractor import GeminiExtractor
from app.queries.intent import Intent
from app.queries.query_service import answer_query
from app.schemas.query import QueryRequest
from app.services.name_matcher import name_key
from tests.helpers import make_settings
from tests.helpers.extractors import FakeExtractor, FakeExtractorProvider
from tests.helpers.ledger import CustomerSpec, EntrySpec, LedgerSpec, build_ledger

TODAY = date(2026, 6, 15)
ASK = "Ahmed ka kitna baqi hai?"


@pytest.fixture
def settings(tmp_path: Path):
    return make_settings(tmp_path, query_gemini_timeout_seconds=0.2)


@pytest.fixture
def ids(db):
    return build_ledger(
        db,
        LedgerSpec(
            customers=(CustomerSpec("Ahmed"), CustomerSpec("Gone", deleted=True)),
            entries=(EntrySpec(0, 125000, "udhaar", "2026-05-01"),),
        ),
    )


def run(db, settings, provider=None, **body):
    prov = provider if provider is not None else FakeExtractorProvider(None)
    return answer_query(db, QueryRequest(**body), prov, settings, TODAY)


def code_of(exc: HTTPException) -> str:
    return exc.detail["error_code"]


# --- validation order ---------------------------------------------------------------


@pytest.mark.parametrize("text", [None, 5, "", "   ", "x" * 501])
def test_bad_text(db, settings, text):
    with pytest.raises(HTTPException) as e:
        run(db, settings, text=text)
    assert e.value.status_code == 422 and code_of(e.value) == "QUERY_TEXT_INVALID"


def test_text_500_ok_after_strip(db, settings):
    run(db, settings, text="  " + "x" * 500 + "  ")


def test_text_checked_before_language_and_customer(db, settings):
    with pytest.raises(HTTPException) as e:
        run(db, settings, text="", answer_language="klingon", customer_id="nope")
    assert code_of(e.value) == "QUERY_TEXT_INVALID"


def test_language_checked_before_customer(db, settings):
    with pytest.raises(HTTPException) as e:
        run(db, settings, text=ASK, answer_language="klingon", customer_id="nope")
    assert code_of(e.value) == "INVALID_LANGUAGE"


def test_unknown_and_deleted_customer(db, settings, ids):
    for cid in ("nope", ids[1], 7):
        with pytest.raises(HTTPException) as e:
            run(db, settings, text=ASK, customer_id=cid)
        assert e.value.status_code == 404 and code_of(e.value) == "CUSTOMER_NOT_FOUND"


# --- fallback / gemini selection ----------------------------------------------------


def test_no_extractor_uses_fallback(db, settings, ids):
    prov = FakeExtractorProvider(None)
    a = run(db, settings, prov, text=ASK)
    assert a.parser_used == "fallback"
    assert a.match_status == "exact" and a.balance_paisa == 125000
    assert a.answer_language == "roman_urdu"
    assert prov.calls == 1


def test_valid_gemini_intent(db, settings, ids):
    fake = FakeExtractor(Intent("customer_balance", name_key("Ahmed")))
    a = run(db, settings, FakeExtractorProvider(fake), text=ASK)
    assert a.parser_used == "gemini" and a.balance_paisa == 125000
    assert fake.calls == 1 and fake.transcripts == [ASK]


def test_invented_name_falls_back(db, settings, ids):
    fake = FakeExtractor(Intent("customer_balance", "bilal"))
    a = run(db, settings, FakeExtractorProvider(fake), text=ASK)
    assert a.parser_used == "fallback" and a.intent.customer_name == name_key("Ahmed")


@pytest.mark.parametrize("obj", [{"kind": "total_outstanding"}, "x", None, 3])
def test_wrong_shape_falls_back(db, settings, ids, obj):
    a = run(db, settings, FakeExtractorProvider(FakeExtractor(obj)), text=ASK)
    assert a.parser_used == "fallback"


@pytest.mark.parametrize(
    "kind",
    ["busy", "rate_limit", "timeout", "authentication", "network",
     "model_unavailable", "invalid_response"],
)
def test_read_errors_fall_back(db, settings, ids, kind):
    fake = FakeExtractor(ReadError("boom", kind=kind))
    a = run(db, settings, FakeExtractorProvider(fake), text=ASK)
    assert a.parser_used == "fallback" and a.balance_paisa == 125000
    assert fake.calls == 1


def test_timeout_falls_back(db, settings, ids):
    release = threading.Event()
    fake = FakeExtractor(Intent("total_outstanding"), release=release)
    try:
        a = run(db, settings, FakeExtractorProvider(fake), text=ASK)
    finally:
        release.set()
    assert a.parser_used == "fallback" and a.intent.kind == "customer_balance"


def test_provider_exception_falls_back(db, settings, ids):
    def boom():
        raise RuntimeError("no")

    a = run(db, settings, boom, text=ASK)
    assert a.parser_used == "fallback"


def test_gemini_unknown_with_recognised_fallback(db, settings, ids):
    fake = FakeExtractor(Intent("unknown"))
    a = run(db, settings, FakeExtractorProvider(fake), text=ASK)
    assert a.parser_used == "fallback" and a.intent.kind == "customer_balance"


def test_both_unknown_reports_gemini(db, settings, ids):
    fake = FakeExtractor(Intent("unknown"))
    a = run(db, settings, FakeExtractorProvider(fake), text="Ali ne 500 diye")
    assert a.parser_used == "gemini" and a.intent.kind == "unknown"
    assert a.balance_paisa is None


def test_at_most_one_call_each(db, settings, ids):
    fake = FakeExtractor(Intent("customer_balance", name_key("Ahmed")))
    prov = FakeExtractorProvider(fake)
    run(db, settings, prov, text=ASK)
    assert prov.calls == 1 and fake.calls == 1


def test_customer_id_shortcut_and_language(db, settings, ids):
    a = run(db, settings, text="kuch bhi", customer_id=ids[0], answer_language="english")
    assert a.intent.kind == "unknown" and a.balance_paisa is None
    a = run(db, settings, text=ASK, customer_id=ids[0], answer_language="urdu")
    assert a.answer_language == "urdu" and a.direction == "rtl"


def test_thousand_customers_fast(db, settings):
    build_ledger(
        db,
        LedgerSpec(
            customers=tuple(CustomerSpec(f"C{i:04d}") for i in range(1000)),
            entries=tuple(
                EntrySpec(i, 1000 + i, "udhaar", "2026-01-01") for i in range(1000)
            ),
        ),
    )
    start = time.perf_counter()
    a = run(db, settings, text="kul kitna udhaar hai")
    assert time.perf_counter() - start < 0.5
    assert a.customer_count == 1000


# --- get_extractor_provider, Gemini-enabled branch ----------------------------------


def test_provider_builds_extractor_when_key_set(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-not-real")
    s = make_settings(tmp_path, query_use_gemini=True, query_gemini_timeout_seconds=3.0)
    assert isinstance(get_extractor_provider(s)(), GeminiExtractor)


def test_provider_none_when_disabled_or_no_key(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-not-real")
    off = make_settings(tmp_path, query_use_gemini=False)
    assert get_extractor_provider(off)() is None
    monkeypatch.setenv("GEMINI_API_KEY", "   ")
    on = make_settings(tmp_path, query_use_gemini=True)
    assert get_extractor_provider(on)() is None
    monkeypatch.delenv("GEMINI_API_KEY")
    assert get_extractor_provider(on)() is None
