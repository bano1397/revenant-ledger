"""Phone normalisation for WhatsApp share links."""

from __future__ import annotations

from app.services.name_matcher import normalise_digits

_STRIP = frozenset("-()")


def normalise_phone(raw: str, default_country_code: str = "92") -> str | None:
    """Return the Normalised_Phone (digits only, international), or None if invalid."""
    s = normalise_digits(raw)
    s = "".join(ch for ch in s if not ch.isspace() and ch not in _STRIP)
    if s.startswith("+"):
        s = s[1:]
    if not s or not (s.isascii() and s.isdigit()):
        return None
    if s.startswith("00"):
        s = s[2:]
    if s.startswith("0"):
        s = default_country_code + s[1:]
    if 8 <= len(s) <= 15 and s[0] != "0":
        return s
    return None
