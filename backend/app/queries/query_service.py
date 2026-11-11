"""Query_Service: parse a question and answer it from ledger Balances (Req 8, 9).

Read-only. Never logs or stores the transcript, names or answers.
"""
from __future__ import annotations

from datetime import date
from typing import Any, Callable

from sqlalchemy.orm import Session

from app.config import Settings
from app.models.customer import Customer
from app.queries.acceptance import accept_extracted
from app.queries.answer_builder import build_answer
from app.queries.extractor_runner import run_with_timeout
from app.queries.fallback_parser import FallbackParser
from app.queries.intent import Intent
from app.queries.language import choose_answer_language
from app.schemas.query import QueryAnswer, QueryRequest
from app.services.messages import ErrorCode, page_error
from app.services.name_matcher import name_key

MAX_TEXT_CHARS = 500
_LANGUAGES = frozenset({"urdu", "roman_urdu", "english"})


def _validate_text(raw: Any) -> str:
    if not isinstance(raw, str):
        raise page_error(422, ErrorCode.QUERY_TEXT_INVALID)
    text = raw.strip()
    if not 1 <= len(text) <= MAX_TEXT_CHARS:
        raise page_error(422, ErrorCode.QUERY_TEXT_INVALID)
    return text


def _validate_language(raw: Any) -> str | None:
    if raw is None:
        return None
    if not isinstance(raw, str) or raw not in _LANGUAGES:
        raise page_error(422, ErrorCode.INVALID_LANGUAGE)
    return raw


def _validate_customer(db: Session, raw: Any) -> str | None:
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise page_error(404, ErrorCode.CUSTOMER_NOT_FOUND)
    customer = db.get(Customer, raw)
    if customer is None or customer.deleted:
        raise page_error(404, ErrorCode.CUSTOMER_NOT_FOUND)
    return customer.id


def _try_gemini(
    provider: Callable[[], Any],
    transcript: str,
    transcript_key: str,
    timeout_s: float,
) -> Intent | None:
    """One provider call and at most one extract call. Any failure gives None."""
    try:
        extractor = provider()
        if extractor is None:
            return None
        result = run_with_timeout(lambda: extractor.extract(transcript), timeout_s)
        return accept_extracted(result, transcript_key)
    except Exception:  # noqa: BLE001 - every Gemini failure falls back (Req 8.16)
        return None


def answer_query(
    db: Session,
    body: QueryRequest,
    provider: Callable[[], Any],
    settings: Settings,
    today: date,
) -> QueryAnswer:
    transcript = _validate_text(body.text)
    requested_language = _validate_language(body.answer_language)
    customer_id = _validate_customer(db, body.customer_id)

    fallback = FallbackParser().parse(transcript)
    accepted = _try_gemini(
        provider,
        transcript,
        name_key(transcript),
        settings.query_gemini_timeout_seconds,
    )

    if accepted is not None and accepted.kind != "unknown":
        intent, parser_used = accepted, "gemini"
    elif accepted is not None and fallback.intent.kind == "unknown":
        # Gemini's usable "unknown"; the fallback added nothing (clarification C5).
        intent, parser_used = accepted, "gemini"
    else:
        intent, parser_used = fallback.intent, "fallback"

    language = requested_language or choose_answer_language(transcript, fallback.family)
    return build_answer(
        db,
        intent,
        parser_used,
        language,  # type: ignore[arg-type]
        today,
        customer_id,
    )
