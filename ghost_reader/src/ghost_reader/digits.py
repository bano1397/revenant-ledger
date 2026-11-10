"""Digit_Normaliser: the single shared digit-set mapping for money and dates."""

from __future__ import annotations

_ASCII = "0123456789"
_ARABIC_INDIC = "".join(chr(c) for c in range(0x0660, 0x066A))
_PERSIAN_URDU = "".join(chr(c) for c in range(0x06F0, 0x06FA))

# One table covers both digit sets; every mapping is one char to one char.
_DIGIT_TABLE = str.maketrans(_ARABIC_INDIC + _PERSIAN_URDU, _ASCII + _ASCII)


def normalise_digits(text: str) -> str:
    """Map U+0660..U+0669 and U+06F0..U+06F9 to ASCII 0-9, digit by digit.

    All other characters, including ASCII digits, are unchanged. The result
    has the same length as the input.
    """
    return text.translate(_DIGIT_TABLE)
