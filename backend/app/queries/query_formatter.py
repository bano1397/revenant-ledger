"""Query_Formatter: render an Intent into a canonical question (Req 8.10).

The printer that pairs with the Fallback_Parser. Pure, no I/O.
"""
from __future__ import annotations

from app.queries.intent import Family, Intent

_BALANCE: dict[str, str] = {
    "roman_urdu": "{N} ka kitna udhaar hai",
    "urdu": "{N} کا کتنا ادھار ہے",
    "english": "how much does {N} owe",
}

_FIXED: dict[str, dict[str, str]] = {
    "total_outstanding": {
        "roman_urdu": "kul kitna udhaar hai",
        "urdu": "کل کتنا ادھار ہے",
        "english": "total outstanding",
    },
    "top_overdue": {
        "roman_urdu": "sab se purana udhaar",
        "urdu": "سب سے پرانا ادھار",
        "english": "oldest debts",
    },
}


def format_intent(intent: Intent, language: Family) -> str:
    """Render ``intent`` in ``language``; ValueError for kind ``unknown``."""
    if language not in _BALANCE:
        raise ValueError(f"unsupported language: {language!r}")
    if intent.kind == "customer_balance":
        if not intent.customer_name:
            raise ValueError("customer_balance needs a customer_name")
        return _BALANCE[language].replace("{N}", intent.customer_name)
    if intent.kind in _FIXED:
        return _FIXED[intent.kind][language]
    raise ValueError("cannot format an unknown intent")
