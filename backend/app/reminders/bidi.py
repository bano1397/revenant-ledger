"""Unicode bidirectional isolate helpers for reminder messages."""
from __future__ import annotations

import unicodedata

from app.reminders import ReminderLanguage

FSI = "\u2068"  # First Strong Isolate
PDI = "\u2069"  # Pop Directional Isolate


def has_direction(text: str, *, rtl: bool) -> bool:
    """True when text has a character of bidi class R/AL (rtl=True) or L (rtl=False)."""
    wanted = ("R", "AL") if rtl else ("L",)
    return any(unicodedata.bidirectional(ch) in wanted for ch in text)


def isolate_always(value: str) -> str:
    return f"{FSI}{value}{PDI}"


def isolate_if_opposite(value: str, language: ReminderLanguage) -> str:
    """Wrap value in FSI..PDI when it has a character of the opposite direction."""
    language_is_rtl = language == "urdu"
    if has_direction(value, rtl=not language_is_rtl):
        return isolate_always(value)
    return value
