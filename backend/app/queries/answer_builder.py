"""Build a Query_Answer from an Intent using ledger Balances only (read-only)."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Callable

from sqlalchemy.orm import Session

from app.models.customer import Customer
from app.queries import answer_text as at
from app.queries.intent import Family, Intent
from app.schemas.balance import BalanceRecord
from app.schemas.query import IntentRead, QueryAnswer, TopOverdueItem
from app.services.balance import bulk_balance_views, compute_balance_and_overdue
from app.services.name_matcher import CustomerDirectory, MatchCandidate, match

TOP_OVERDUE_LIMIT = 5


@dataclass
class _Parts:
    """Language-independent result; ``text`` renders the wording for any language."""

    text: Callable[[Family], str]
    match_status: str | None = None
    candidates: list[MatchCandidate] = field(default_factory=list)
    record: BalanceRecord | None = None
    total_paisa: int | None = None
    count: int | None = None
    items: list[TopOverdueItem] = field(default_factory=list)


def _balance_text(record: BalanceRecord) -> Callable[[Family], str]:
    def render(lang: Family) -> str:
        if record.balance_paisa < 0:
            return at.paid_in_advance(lang, record.customer_name, record.balance_paisa)
        if record.balance_paisa == 0:
            return at.nothing_due(lang, record.customer_name)
        return at.customer_owes(
            lang, record.customer_name, record.balance_paisa, record.oldest_unpaid_date or ""
        )

    return render


def _customer_balance(
    db: Session, intent: Intent, customer_id: str | None, today: date
) -> _Parts:
    if customer_id is not None:
        customer = db.get(Customer, customer_id)
        if customer is None or customer.deleted:
            raise LookupError("customer not found")
        record = compute_balance_and_overdue(customer.id, db, today)
        return _Parts(_balance_text(record), match_status="exact", record=record)

    result = match(intent.customer_name, CustomerDirectory.load(db))
    candidates = list(result.candidates)
    if result.status == "exact" and candidates:
        record = compute_balance_and_overdue(candidates[0].customer_id, db, today)
        return _Parts(
            _balance_text(record), match_status="exact", candidates=candidates, record=record
        )
    if result.status == "none":
        return _Parts(at.no_customer, match_status="none", candidates=[])
    return _Parts(at.choose_customer, match_status=result.status, candidates=candidates)


def _total(db: Session, today: date) -> _Parts:
    positive = [v.record for v in bulk_balance_views(db, today) if v.record.balance_paisa > 0]
    total = sum(r.balance_paisa for r in positive)
    return _Parts(
        lambda lang: at.total_outstanding(lang, total, len(positive)),
        total_paisa=total,
        count=len(positive),
    )


def _top_overdue(db: Session, today: date) -> _Parts:
    records = [v.record for v in bulk_balance_views(db, today) if v.record.balance_paisa > 0]
    records.sort(
        key=lambda r: (-r.days_overdue, -r.balance_paisa, r.customer_name, r.customer_id)
    )
    top = records[:TOP_OVERDUE_LIMIT]
    items = [
        TopOverdueItem(
            customer_id=r.customer_id,
            customer_name=r.customer_name,
            balance_paisa=r.balance_paisa,
            days_overdue=r.days_overdue,
            oldest_unpaid_date=r.oldest_unpaid_date or "",
        )
        for r in top
    ]
    triples = [(r.customer_name, r.balance_paisa, r.days_overdue) for r in top]
    return _Parts(lambda lang: at.oldest_debts(lang, triples), items=items)


def build_answer(
    db: Session,
    intent: Intent,
    parser_used: str,
    answer_language: Family,
    today: date,
    customer_id: str | None = None,
) -> QueryAnswer:
    """Read-only. Raises ``LookupError`` when ``customer_id`` is given but unknown."""
    if intent.kind == "customer_balance":
        parts = _customer_balance(db, intent, customer_id, today)
    elif intent.kind == "total_outstanding":
        parts = _total(db, today)
    elif intent.kind == "top_overdue":
        parts = _top_overdue(db, today)
    else:
        parts = _Parts(at.not_understood)

    record = parts.record
    return QueryAnswer(
        intent=IntentRead(kind=intent.kind, customer_name=intent.customer_name),
        parser_used=parser_used,  # type: ignore[arg-type]
        match_status=parts.match_status,  # type: ignore[arg-type]
        answer_language=answer_language,
        direction="rtl" if answer_language == "urdu" else "ltr",
        answer_text=parts.text(answer_language),
        message_ur=None if answer_language == "urdu" else parts.text("urdu"),
        candidates=parts.candidates,
        customer_id=record.customer_id if record else None,
        customer_name=record.customer_name if record else None,
        balance_paisa=record.balance_paisa if record else None,
        is_advance=record.is_advance if record else None,
        days_overdue=record.days_overdue if record else None,
        oldest_unpaid_date=record.oldest_unpaid_date if record else None,
        total_outstanding_paisa=parts.total_paisa,
        customer_count=parts.count,
        items=parts.items,
    )
