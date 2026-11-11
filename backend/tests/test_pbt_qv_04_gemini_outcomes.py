"""Property test: any Gemini outcome gives a safe answer.

# Feature: reminders-and-voice, Property 12: Any Gemini outcome gives a safe answer
# PBT-QV-4

**Validates: Requirements 8.14, 8.15, 8.16, 8.18, 9.22, 9.23, 11.15**
"""
from __future__ import annotations

from datetime import date

from fastapi.testclient import TestClient
from hypothesis import given, strategies as st

from app import dependencies as deps
from app.main import app
from app.models.customer import Customer
from app.queries.intent import Intent
from app.services.name_matcher import name_key
from tests.helpers import make_env, make_settings
from tests.helpers.extractors import FakeExtractor, FakeExtractorProvider
from tests.strategies_reminders import extractor_outcomes

TODAY = date(2026, 6, 15)

TRANSCRIPTS = (
    "Ahmed ka kitna baqi hai?",
    "how much does Ahmed owe me",
    "احمد کا کتنا ادھار ہے؟",
    "kul kitna udhaar hai",
    "oldest debts",
    "Ali ne 500 diye",
    "bilkul alag sawal",
)

# Mix in an Intent that is genuinely valid for some transcripts, so the
# accepted branch is exercised as well as the rejected ones.
OUTCOMES = st.one_of(
    extractor_outcomes(),
    st.just(Intent.balance("ahmed")),
    st.just(Intent("total_outstanding")),
)


def _is_acceptable(outcome: object, transcript_key: str) -> bool:
    if not isinstance(outcome, Intent):
        return False
    if outcome.kind == "customer_balance":
        name = outcome.customer_name
        return bool(name) and f" {name} " in f" {transcript_key} "
    return outcome.customer_name is None


@given(st.sampled_from(TRANSCRIPTS), OUTCOMES)
def test_any_gemini_outcome_gives_a_safe_answer(tmp_path_factory, text, outcome) -> None:
    cfg = make_settings(tmp_path_factory.mktemp("qv04"))
    extractor = FakeExtractor(outcome)
    provider = FakeExtractorProvider(extractor)
    with make_env() as env:
        env.session.add(Customer(name="Ahmed"))
        env.session.commit()

        overrides = {
            deps.get_settings: lambda: cfg,
            deps.get_today: lambda: TODAY,
            deps.get_extractor_provider: lambda: provider,
        }
        app.dependency_overrides.update(overrides)
        try:
            resp = TestClient(app).post("/queries", json={"text": text})
        finally:
            for dependency in overrides:
                app.dependency_overrides.pop(dependency, None)

    assert resp.status_code == 200
    body = resp.json()

    # At most one provider call and one extract call per request (Req 8.18).
    assert provider.calls <= 1
    assert extractor.calls <= 1

    key = name_key(text)
    acceptable = _is_acceptable(outcome, key)

    # Unusable output or any error always means the fallback (Req 8.14 to 8.16).
    if not acceptable:
        assert body["parser_used"] == "fallback"

    # No invented name is ever accepted (Req 8.15).
    name = body["intent"]["customer_name"]
    if body["parser_used"] == "gemini" and name is not None:
        assert name in key
        assert f" {name} " in f" {key} "
    if body["intent"]["kind"] != "customer_balance":
        assert name is None
