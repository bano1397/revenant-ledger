"""API-level tests for POST /queries."""
from __future__ import annotations

import json

import pytest
from sqlalchemy import func, select

from app.models.audit import AuditRecord
from app.models.customer import Customer
from app.models.entry import Entry
from app.queries.intent import Intent
from app.services.name_matcher import name_key
from tests.helpers.extractors import FakeExtractor, FakeExtractorProvider
from tests.helpers.ledger import CustomerSpec, EntrySpec, LedgerSpec, build_ledger

ASK = "Ahmed ka kitna baqi hai?"
ANSWER_KEYS = {
    "intent", "parser_used", "match_status", "answer_language", "direction",
    "answer_text", "message_ur", "candidates", "customer_id", "customer_name",
    "balance_paisa", "is_advance", "days_overdue", "oldest_unpaid_date",
    "total_outstanding_paisa", "customer_count", "items",
}


@pytest.fixture
def ids(db):
    return build_ledger(
        db,
        LedgerSpec(
            customers=(CustomerSpec("Ahmed"), CustomerSpec("Gone", deleted=True)),
            entries=(EntrySpec(0, 125000, "udhaar", "2026-05-01"),),
        ),
    )


def post(rc, **body):
    return rc.client.post("/queries", json=body)


def counts(db):
    return tuple(
        db.scalar(select(func.count()).select_from(m))
        for m in (Customer, Entry, AuditRecord)
    )


def test_success_body_keys(reminder_client, ids):
    r = post(reminder_client, text=ASK)
    assert r.status_code == 200
    body = r.json()
    assert set(body) == ANSWER_KEYS
    assert body["parser_used"] == "fallback"
    assert body["match_status"] == "exact"
    assert body["balance_paisa"] == 125000
    assert body["customer_id"] == ids[0]
    assert body["direction"] == "ltr"
    assert body["message_ur"]


def test_gemini_parser_through_provider(reminder_client, ids):
    fake = FakeExtractor(Intent("customer_balance", name_key("Ahmed")))
    reminder_client.provider.extractor_provider = FakeExtractorProvider(fake)
    body = post(reminder_client, text=ASK).json()
    assert body["parser_used"] == "gemini" and body["balance_paisa"] == 125000


@pytest.mark.parametrize("text", [None, "", "   ", "x" * 501, 5])
def test_query_text_invalid(reminder_client, text):
    body = {} if text is None else {"text": text}
    r = post(reminder_client, **body)
    assert r.status_code == 422
    assert r.json()["error_code"] == "QUERY_TEXT_INVALID"


def test_invalid_language(reminder_client, ids):
    r = post(reminder_client, text=ASK, answer_language="klingon")
    assert r.status_code == 422 and r.json()["error_code"] == "INVALID_LANGUAGE"


def test_customer_not_found_unknown_and_deleted(reminder_client, ids):
    for cid in ("missing", ids[1]):
        r = post(reminder_client, text=ASK, customer_id=cid)
        assert r.status_code == 404
        assert r.json()["error_code"] == "CUSTOMER_NOT_FOUND"


def test_customer_id_resolves_without_name_match(reminder_client, ids):
    r = post(reminder_client, text="Zzzqq ka kitna baqi hai", customer_id=ids[0])
    body = r.json()
    assert r.status_code == 200
    assert body["customer_id"] == ids[0] and body["balance_paisa"] == 125000


def test_urdu_answer_has_rtl_and_no_message_ur(reminder_client, ids):
    body = post(reminder_client, text=ASK, answer_language="urdu").json()
    assert body["direction"] == "rtl" and body["message_ur"] is None


@pytest.mark.parametrize(
    "headers",
    [
        {"Content-Type": "text/plain"},
        {"Content-Type": "audio/webm"},
        {},
    ],
)
def test_non_json_content_type_is_415(reminder_client, ids, headers):
    provider = FakeExtractorProvider(None)
    reminder_client.provider.extractor_provider = provider
    before = counts(reminder_client.db)
    r = reminder_client.client.post(
        "/queries", content=json.dumps({"text": ASK}).encode(), headers=headers
    )
    assert r.status_code == 415
    body = r.json()
    assert body["error_code"] == "UNSUPPORTED_MEDIA_TYPE" and body["message_ur"]
    assert provider.calls == 0
    assert counts(reminder_client.db) == before


def test_queries_do_not_change_data(reminder_client, ids):
    before = counts(reminder_client.db)
    post(reminder_client, text=ASK)
    post(reminder_client, text="Ali ne 500 diye")
    assert counts(reminder_client.db) == before
