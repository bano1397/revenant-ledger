"""Intent model for voice and text questions."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.services.name_matcher import name_key

IntentKind = Literal["customer_balance", "total_outstanding", "top_overdue", "unknown"]
Family = Literal["roman_urdu", "urdu", "english"]


@dataclass(frozen=True)
class Intent:
    """One question's meaning. ``customer_name`` is a Name_Key for customer_balance."""

    kind: IntentKind
    customer_name: str | None = None

    @classmethod
    def balance(cls, name: str) -> "Intent":
        key = name_key(name)
        if not key:
            raise ValueError("customer name is empty after normalisation")
        return cls("customer_balance", key)
