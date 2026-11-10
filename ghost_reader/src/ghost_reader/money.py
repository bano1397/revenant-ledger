"""Money_Text_Parser: turn a money cell into integer paisa, never floats."""
from __future__ import annotations

import re

from pydantic import BaseModel, ConfigDict

from ghost_reader.digits import normalise_digits

MAX_PAISA = 999_999_999_999
# Longest first so "rs." is removed before "rs".
_MARKERS = re.compile(r"rs\.|rs|روپے|/-", re.IGNORECASE)
_ASCII_DIGITS = re.compile(r"[0-9]+")
# 10**20 paisa already exceeds MAX_PAISA; longer strings skip int().
_MAX_DIGITS = 20


class MoneyParse(BaseModel):
    model_config = ConfigDict(frozen=True)

    paisa: int | None
    raw_text: str


def parse_money_text(text: str | None) -> MoneyParse:
    """Parse a money string. Unclear input gives paisa=None; never raises."""
    if text is None:
        return MoneyParse(paisa=None, raw_text="")
    unclear = MoneyParse(paisa=None, raw_text=text)
    cleaned = _MARKERS.sub("", normalise_digits(text)).strip()
    cleaned = cleaned.replace(",", "").replace("،", "")
    if not _ASCII_DIGITS.fullmatch(cleaned):
        return unclear
    significant = cleaned.lstrip("0")
    if len(significant) > _MAX_DIGITS:
        return unclear
    paisa = int(significant or "0") * 100
    if paisa > MAX_PAISA:
        return unclear
    return MoneyParse(paisa=paisa, raw_text=text)
