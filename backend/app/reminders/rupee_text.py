"""Rupee_Text: integer-only presentation of amount_paisa.

No float, Decimal or rounding is used anywhere in this module.
"""

from __future__ import annotations

import re

_RUPEE_RE = re.compile(r"Rs\. (\d{1,3}(?:,\d{3})*|\d+)(?:\.(\d{2}))?")


def format_rupees(amount_paisa: int) -> str:
    """Format paisa as ``Rs. 1,250`` or ``Rs. 1,250.50`` (decimals only if paisa != 0)."""
    if amount_paisa < 0:
        raise ValueError("amount_paisa must not be negative")
    rupees, paisa = divmod(amount_paisa, 100)
    base = f"Rs. {rupees:,}"
    return base if paisa == 0 else f"{base}.{paisa:02d}"


def parse_rupees(text: str) -> int:
    """Inverse of format_rupees. Raises ValueError for malformed text."""
    m = _RUPEE_RE.fullmatch(text)
    if m is None:
        raise ValueError("not a Rupee_Text")
    rupees = int(m.group(1).replace(",", ""))
    paisa = int(m.group(2)) if m.group(2) else 0
    return rupees * 100 + paisa
