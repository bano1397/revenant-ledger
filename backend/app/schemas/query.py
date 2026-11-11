"""Schemas for POST /queries (reminders-and-voice)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.services.name_matcher import MatchCandidate


class QueryRequest(BaseModel):
    """Lenient request: the service validates in the required order."""

    model_config = ConfigDict(extra="allow")

    text: Any = None
    answer_language: Any = None
    customer_id: Any = None


class IntentRead(BaseModel):
    kind: Literal["customer_balance", "total_outstanding", "top_overdue", "unknown"]
    customer_name: str | None = None


class TopOverdueItem(BaseModel):
    customer_id: str
    customer_name: str
    balance_paisa: int
    days_overdue: int
    oldest_unpaid_date: str


class QueryAnswer(BaseModel):
    intent: IntentRead
    parser_used: Literal["gemini", "fallback"]
    match_status: Literal["exact", "probable", "ambiguous", "none"] | None = None
    answer_language: Literal["urdu", "roman_urdu", "english"]
    direction: Literal["rtl", "ltr"]
    answer_text: str
    message_ur: str | None = None
    candidates: list[MatchCandidate] = Field(default_factory=list)
    customer_id: str | None = None
    customer_name: str | None = None
    balance_paisa: int | None = None
    is_advance: bool | None = None
    days_overdue: int | None = None
    oldest_unpaid_date: str | None = None
    total_outstanding_paisa: int | None = None
    customer_count: int | None = None
    items: list[TopOverdueItem] = Field(default_factory=list)
