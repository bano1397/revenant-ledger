"""Query integration scenarios (a), (b) and (g) of reminders-and-voice, Req 11.17."""
from __future__ import annotations

import json

import pytest
from sqlalchemy import select

from app.database import Base
from app.queries.intent import Intent
from app.services.name_matcher import name_key
from tests.helpers.extractors import FakeExtractor, FakeExtractorProvider
from tests.helpers.ledger import CustomerSpec, EntrySpec, LedgerSpec, build_ledger

ASK = "Ahmed ka kitna baqi hai?"


@pytest.fixture
def ids(db):
    return build_ledger(
        db,
        LedgerSpec(
            customers=(CustomerSpec("Ahmed"),),
            entries=(
                EntrySpec(0, 125000, "udhaar", "2026-05-01"),
                EntrySpec(0, 25000, "jama", "2026-05-10"),
            ),
        ),
    )


def snapshot_all_tables(db):
    db.expire_all()
    return {
        t.name: sorted(map(tuple, db.execute(select(t)).all()), key=repr)
        for t in Base.metadata.sorted_tables
    }


def test_a_roman_urdu_question_without_gemini_uses_fallback(reminder_client, ids):
    provider = FakeExtractorProvider(None)  # Gemini unavailable
    reminder_client.provider.extractor_provider = provider

    r = reminder_client.client.post("/queries", json={"text": ASK})

    assert r.status_code == 200
    body = r.json()
    assert body["parser_used"] == "fallback"
    assert body["intent"]["kind"] == "customer_balance"
    assert body["match_status"] == "exact"
    assert body["customer_id"] == ids[0]
    assert body["balance_paisa"] == 100000
    assert body["answer_language"] == "roman_urdu"
    assert "Rs. 1,000" in body["answer_text"]


def test_b_same_question_through_fake_gemini_reports_gemini(reminder_client, ids):
    fake = FakeExtractor(Intent("customer_balance", name_key("Ahmed")))
    reminder_client.provider.extractor_provider = FakeExtractorProvider(fake)

    r = reminder_client.client.post("/queries", json={"text": ASK})

    assert r.status_code == 200
    body = r.json()
    assert body["parser_used"] == "gemini"
    assert body["customer_id"] == ids[0]
    assert body["balance_paisa"] == 100000
    assert fake.calls == 1 and fake.transcripts == [ASK]


def test_g_audio_content_type_is_415_and_nothing_stored(reminder_client, ids):
    provider = FakeExtractorProvider(FakeExtractor(Intent("total_outstanding")))
    reminder_client.provider.extractor_provider = provider
    before = snapshot_all_tables(reminder_client.db)

    r = reminder_client.client.post(
        "/queries",
        content=json.dumps({"text": ASK}).encode(),
        headers={"Content-Type": "audio/webm"},
    )

    assert r.status_code == 415
    assert r.json()["error_code"] == "UNSUPPORTED_MEDIA_TYPE"
    assert provider.calls == 0
    assert snapshot_all_tables(reminder_client.db) == before
