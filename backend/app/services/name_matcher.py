"""Name_Matcher: Name_Key, scoring and customer match status.

Pure logic. The only database access is ``CustomerDirectory.load``. Scripts are
never transliterated: Urdu and Roman Urdu names meet only through stored
Aliases.
"""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import (
    MATCH_AMBIGUITY_MARGIN,
    MATCH_MAX_CANDIDATES,
    MATCH_MIN_SCORE,
)
from app.models.customer import Customer, CustomerAlias

_MAX_PASSES = 8

_ZERO_WIDTH = frozenset(
    ["\u200b", "\u200c", "\u200d", "\u2060", "\ufeff", "\u200e", "\u200f"]
)

_LETTER_FOLD = str.maketrans(
    {
        "\u064a": "\u06cc",  # ي -> ی
        "\u0649": "\u06cc",  # ى -> ی
        "\u0643": "\u06a9",  # ك -> ک
        "\u0647": "\u06c1",  # ه -> ہ
        "\u0623": "\u0627",  # أ -> ا
        "\u0625": "\u0627",  # إ -> ا
    }
)

_DIGIT_MAP = {
    **{chr(0x0660 + i): str(i) for i in range(10)},  # Arabic-Indic
    **{chr(0x06F0 + i): str(i) for i in range(10)},  # Extended Arabic-Indic
}
_DIGIT_TABLE = str.maketrans(_DIGIT_MAP)

_VARIANT_GROUPS: dict[str, tuple[str, ...]] = {
    "muhammad": ("muhammad", "mohammad", "muhammed", "mohamed"),
    "hussain": ("hussain", "hussein", "husain"),
    "ahmad": ("ahmed", "ahmad"),
    "ali": ("ali", "aly"),
    "khan": ("khan", "khaan"),
}
_VARIANT: dict[str, str] = {
    member: canonical
    for canonical, members in _VARIANT_GROUPS.items()
    for member in members
}


# --------------------------------------------------------------------------
# Name_Key
# --------------------------------------------------------------------------
def normalise_digits(text: str) -> str:
    """Convert Arabic-Indic and Extended Arabic-Indic digits to ASCII."""
    return text.translate(_DIGIT_TABLE)


def _name_key_once(text: str) -> str:
    s = unicodedata.normalize("NFKC", text)  # 1
    s = "".join(c for c in s if c not in _ZERO_WIDTH and c != "\u0640")  # 2
    s = unicodedata.normalize("NFD", s)  # 3 expose combining marks
    s = "".join(
        c for c in s if not ("\u064b" <= c <= "\u065f" or c == "\u0670")
    )
    s = unicodedata.normalize("NFC", s)
    s = s.translate(_LETTER_FOLD)  # 4
    s = normalise_digits(s)  # 5
    s = unicodedata.normalize("NFKC", s.casefold())  # 6
    s = "".join(
        " " if unicodedata.category(c)[0] in "PS" else c for c in s
    )  # 7
    tokens = s.split()  # 8
    return " ".join(_VARIANT.get(t, t) for t in tokens)  # 9


def name_key(text: str) -> str:
    """Normalised comparison key; idempotent (repeats until stable)."""
    current = text
    for _ in range(_MAX_PASSES):
        nxt = _name_key_once(current)
        if nxt == current:
            return nxt
        current = nxt
    return current


# --------------------------------------------------------------------------
# Scoring
# --------------------------------------------------------------------------
def _lev(a: str, b: str) -> int:
    """Levenshtein distance, iterative two-row DP."""
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            cur[j] = min(
                prev[j] + 1,
                cur[j - 1] + 1,
                prev[j - 1] + (ca != cb),
            )
        prev = cur
    return prev[-1]


def _sim(a: str, b: str) -> int:
    """Integer similarity 0..100, rounded half up."""
    m = max(len(a), len(b))
    if m == 0:
        return 0
    return (200 * (m - _lev(a, b)) + m) // (2 * m)


def _token_sorted(key: str) -> str:
    return " ".join(sorted(key.split()))


def score(written_key: str, candidate_key: str) -> int:
    """0..100; 100 only when the two keys are equal and non-empty."""
    if not written_key or not candidate_key:
        return 0
    if written_key == candidate_key:
        return 100
    best = max(
        _sim(written_key, candidate_key),
        _sim(_token_sorted(written_key), _token_sorted(candidate_key)),
    )
    return min(best, 99)


def _can_reach_min(a: str, b: str) -> bool:
    """Length-ratio pruning: False when similarity provably stays below the minimum."""
    m = max(len(a), len(b))
    if m == 0:
        return False
    diff = abs(len(a) - len(b))
    upper = (200 * (m - diff) + m) // (2 * m)
    return upper >= MATCH_MIN_SCORE


# --------------------------------------------------------------------------
# Response models
# --------------------------------------------------------------------------
MatchStatus = Literal["exact", "probable", "ambiguous", "none"]


class MatchCandidate(BaseModel):
    customer_id: str
    customer_name: str
    score: int
    matched_string: str
    matched_via: Literal["name", "alias"]


class NewCustomerSuggestion(BaseModel):
    suggestion: Literal["new_customer"] = "new_customer"
    proposed_name: str


class MatchResult(BaseModel):
    status: MatchStatus
    candidates: list[MatchCandidate]
    suggestion: NewCustomerSuggestion | None = None


# --------------------------------------------------------------------------
# Directory
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class DirectoryEntry:
    customer_id: str
    customer_name: str
    created_at: datetime
    # (string, via, key); the name comes first, then aliases oldest first
    strings: tuple[tuple[str, Literal["name", "alias"], str], ...]


def _aware(value: datetime | None) -> datetime:
    if value is None:
        return datetime.min.replace(tzinfo=timezone.utc)
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


class CustomerDirectory:
    """Snapshot of non-deleted Customers with their Aliases and Name_Keys."""

    def __init__(self, entries: list[DirectoryEntry]) -> None:
        self.entries = entries
        self._memo: dict[str, MatchResult] = {}

    def __iter__(self):
        return iter(self.entries)

    def __len__(self) -> int:
        return len(self.entries)

    @classmethod
    def load(cls, db: Session) -> "CustomerDirectory":
        customers = db.scalars(
            select(Customer).where(Customer.deleted.is_(False))
        ).all()
        entries: list[DirectoryEntry] = []
        for c in customers:
            aliases = sorted(
                c.aliases, key=lambda a: (_aware(a.created_at), a.id)
            )
            strings: list[tuple[str, Literal["name", "alias"], str]] = [
                (c.name, "name", name_key(c.name))
            ]
            strings.extend((a.alias, "alias", name_key(a.alias)) for a in aliases)
            entries.append(
                DirectoryEntry(
                    customer_id=c.id,
                    customer_name=c.name,
                    created_at=_aware(c.created_at),
                    strings=tuple(strings),
                )
            )
        return cls(entries)


# --------------------------------------------------------------------------
# Matching
# --------------------------------------------------------------------------
def _best_for(key: str, entry: DirectoryEntry) -> MatchCandidate | None:
    best: tuple[int, str, Literal["name", "alias"]] | None = None
    for text, via, cand_key in entry.strings:
        if not _can_reach_min(key, cand_key) and key != cand_key:
            continue
        s = score(key, cand_key)
        if s < MATCH_MIN_SCORE:
            continue
        if best is None or s > best[0]:  # strict: ties keep name, then oldest alias
            best = (s, text, via)
    if best is None:
        return None
    return MatchCandidate(
        customer_id=entry.customer_id,
        customer_name=entry.customer_name,
        score=best[0],
        matched_string=best[1],
        matched_via=best[2],
    )


def _compute(written_text: str, directory: CustomerDirectory) -> MatchResult:
    key = name_key(written_text)
    created = {e.customer_id: e.created_at for e in directory}
    scored: list[MatchCandidate] = []
    if key:
        for entry in directory:
            cand = _best_for(key, entry)
            if cand is not None:
                scored.append(cand)
    scored.sort(key=lambda c: (-c.score, created[c.customer_id], c.customer_id))

    n_exact = sum(1 for c in scored if c.score == 100)
    if n_exact >= 2:
        status: MatchStatus = "ambiguous"
    elif n_exact == 1:
        status = "exact"
    elif (
        len(scored) >= 2
        and scored[0].score - scored[1].score <= MATCH_AMBIGUITY_MARGIN
    ):
        status = "ambiguous"
    elif scored:
        status = "probable"
    else:
        status = "none"

    suggestion = (
        NewCustomerSuggestion(proposed_name=written_text.strip())
        if status == "none"
        else None
    )
    return MatchResult(
        status=status,
        candidates=scored[:MATCH_MAX_CANDIDATES],
        suggestion=suggestion,
    )


def match(written_text: str | None, directory: CustomerDirectory) -> MatchResult:
    """Match written customer text against the directory.

    Unclear or blank text gives ``none`` with no candidates and no suggestion.
    """
    if written_text is None or not written_text.strip():
        return MatchResult(status="none", candidates=[], suggestion=None)
    key = name_key(written_text)
    cached = directory._memo.get(key)
    if cached is not None and cached.suggestion is None:
        return cached.model_copy(deep=True)
    result = _compute(written_text, directory)
    if result.suggestion is None:
        directory._memo[key] = result
        return result.model_copy(deep=True)
    return result


def should_auto_link(result: MatchResult) -> bool:
    """Only an ``exact`` match links automatically."""
    return result.status == "exact" and len(result.candidates) >= 1
