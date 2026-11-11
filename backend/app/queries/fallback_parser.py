"""Deterministic, offline Fallback_Parser (Req 8.1-8.9).

Pure: no I/O, no environment access. Never raises.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.queries.grammar import CLASS_OF, PATTERNS, Pattern
from app.queries.intent import Family, Intent
from app.services.name_matcher import name_key

_UNKNOWN = Intent("unknown")

_NO_NAME: tuple[Pattern, ...] = tuple(p for p in PATTERNS if not p.has_name)
# Longest fixed part first; sorted() is stable so table order breaks ties.
_WITH_NAME: tuple[Pattern, ...] = tuple(
    sorted(
        (p for p in PATTERNS if p.has_name),
        key=lambda p: -(len(p.prefix) + len(p.suffix)),
    )
)


@dataclass(frozen=True)
class ParseResult:
    intent: Intent
    family: Family | None  # family of the matched pattern; None for unknown


_NO_MATCH = ParseResult(_UNKNOWN, None)


class FallbackParser:
    def parse(self, transcript: str) -> ParseResult:
        try:
            return self._parse(transcript)
        except Exception:  # totality: never raise on any input
            return _NO_MATCH

    def extract(self, transcript: str) -> Intent:
        return self.parse(transcript).intent

    @staticmethod
    def _parse(transcript: str) -> ParseResult:
        tokens = name_key(transcript).split()
        canon = tuple(CLASS_OF.get(t, t) for t in tokens)

        for p in _NO_NAME:
            if canon == p.prefix:
                return ParseResult(Intent(p.kind), p.family)

        n = len(canon)
        for p in _WITH_NAME:
            pre, suf = len(p.prefix), len(p.suffix)
            if n < pre + suf + 1:
                continue
            if canon[:pre] != p.prefix:
                continue
            if suf and canon[n - suf :] != p.suffix:
                continue
            name = " ".join(tokens[pre : n - suf])
            if not name:
                continue
            return ParseResult(Intent("customer_balance", name), p.family)
        return _NO_MATCH
