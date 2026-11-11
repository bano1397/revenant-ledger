"""Pure Hypothesis strategies for the reminders-and-voice tests.

Later tasks append their own strategies (ledger specs, intents, ...) to this module.
"""
from __future__ import annotations

from datetime import date

from hypothesis import strategies as st

MAX_PAISA = 99_999_999_999

_URDU_LETTERS = "ابپتٹثجچحخدڈذرڑزژسشصضطظعغفقکگلمنوہھءیے"
_LATIN = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
_NAME_EXTRAS = " 0123456789'\"/\\.-😀"
_NAME_ALPHABET = st.sampled_from(_URDU_LETTERS + _LATIN + _NAME_EXTRAS)

_ASCII_DIGITS = "0123456789"
_ARABIC_INDIC = "٠١٢٣٤٥٦٧٨٩"
_EXT_ARABIC_INDIC = "۰۱۲۳۴۵۶۷۸۹"


def _no_blank(s: str) -> bool:
    return bool(s.strip())


def customer_names() -> st.SearchStrategy[str]:
    """1 to 100 characters: Latin, Urdu script, digits, emoji, quotes, path separators."""
    return st.text(alphabet=_NAME_ALPHABET, min_size=1, max_size=100).filter(_no_blank)


def shop_names() -> st.SearchStrategy[str]:
    """1 to 100 characters, not blank, with no leading or trailing whitespace."""
    return (
        st.text(alphabet=_NAME_ALPHABET, min_size=1, max_size=100)
        .map(str.strip)
        .filter(bool)
    )


def iso_dates() -> st.SearchStrategy[str]:
    """ISO 8601 date strings, years 1000 to 9999."""
    return st.dates(min_value=date(1000, 1, 1), max_value=date(9999, 12, 31)).map(
        lambda d: d.isoformat()
    )


def paisa() -> st.SearchStrategy[int]:
    """Integer amount_paisa from 0 to 99,999,999,999."""
    return st.integers(min_value=0, max_value=MAX_PAISA)


def _digits(n_min: int, n_max: int, digit_sets: str) -> st.SearchStrategy[str]:
    return st.text(alphabet=digit_sets, min_size=n_min, max_size=n_max)


def _valid_phone() -> st.SearchStrategy[str]:
    body = st.integers(min_value=10**9, max_value=10**11 - 1).map(str)
    prefix = st.sampled_from(["", "+", "00", "0"])
    sep = st.sampled_from(["", " ", "-"])
    return st.builds(lambda p, b, s: f"{p}{b[:3]}{s}{b[3:]}", prefix, body, sep)


def _digit_set_variant(s: str, table: str) -> str:
    return s.translate({ord(a): b for a, b in zip(_ASCII_DIGITS, table)})


def phones() -> st.SearchStrategy[str]:
    """Valid and invalid phone input: ASCII or Arabic-Indic digits, separators, junk."""
    valid = _valid_phone()
    converted = st.builds(
        _digit_set_variant, valid, st.sampled_from([_ARABIC_INDIC, _EXT_ARABIC_INDIC])
    )
    invalid = st.one_of(
        st.just(""),
        _digits(1, 7, _ASCII_DIGITS),
        _digits(16, 20, _ASCII_DIGITS),
        st.text(alphabet=_ASCII_DIGITS + "+- ()abc", max_size=20),
    )
    return st.one_of(valid, converted, invalid)


_TEXT_ALPHABET = st.one_of(
    st.characters(
        min_codepoint=0x20,
        max_codepoint=0x7E,
    ),
    st.sampled_from(list(_URDU_LETTERS)),
    st.sampled_from(["😀", "🙏", "\n", "&", "=", "#", "+", "%"]),
)


def message_texts() -> st.SearchStrategy[str]:
    """1 to 1,000 characters: Urdu, emoji, URL-reserved characters, newlines. No lone surrogates."""
    return st.text(alphabet=_TEXT_ALPHABET, min_size=1, max_size=1000)


# --- query strategies (task 11.2) ----------------------------------------------------
from app.queries.intent import Intent  # noqa: E402
from app.services.name_matcher import name_key  # noqa: E402
from ghost_reader.errors import ReadError  # noqa: E402

_QUERY_NAME_ALPHABET = st.sampled_from(_URDU_LETTERS + _LATIN + "0123456789 ")
READ_ERROR_KINDS = (
    "busy",
    "rate_limit",
    "timeout",
    "authentication",
    "network",
    "model_unavailable",
    "invalid_response",
)


def query_names() -> st.SearchStrategy[str]:
    """Names that survive ``name_key`` as a non-empty fixed point."""
    return (
        st.text(alphabet=_QUERY_NAME_ALPHABET, min_size=1, max_size=40)
        .map(name_key)
        .filter(bool)
        .filter(lambda k: name_key(k) == k)
    )


def intents() -> st.SearchStrategy[Intent]:
    """Valid Intents of the three answerable kinds, plus ``unknown``."""
    return st.one_of(
        query_names().map(Intent.balance),
        st.just(Intent("total_outstanding")),
        st.just(Intent("top_overdue")),
        st.just(Intent("unknown")),
    )


_VARIANTS = (("udhaar", "udhar"), ("baqi", "bakaya"), ("kitna", "kitni"), ("hai", "he"))


@st.composite
def noisy_variants(draw, text: str) -> str:
    """The same question with trailing punctuation, extra whitespace, case or spelling changes."""
    out = text
    for a, b in _VARIANTS:
        if draw(st.booleans()):
            out = out.replace(a, b)
    if draw(st.booleans()):
        out = out.upper()
    out = out.replace(" ", draw(st.sampled_from([" ", "  ", "   "])))
    out = draw(st.sampled_from(["", " ", "  "])) + out + draw(st.sampled_from(["", " ", "?", "؟", ".", " ?"]))
    return out


def extractor_outcomes() -> st.SearchStrategy[object]:
    """What a fake extractor may do: valid Intent, invented name, wrong shape, ReadError, timeout."""
    valid = intents()
    invented = st.just(Intent("customer_balance", "zzqxj invented"))
    wrong_shape = st.sampled_from(
        [None, 42, "customer_balance", {"kind": "customer_balance"}, ["unknown"], object()]
    )
    errors = st.sampled_from(READ_ERROR_KINDS).map(lambda k: ReadError("fake", kind=k))
    return st.one_of(valid, invented, wrong_shape, errors, st.just(TimeoutError()))


# --- ledger specs (task 5.1) ---------------------------------------------------------
from tests.helpers.ledger import CustomerSpec, EntrySpec, LedgerSpec  # noqa: E402


def _normalised_phone() -> st.SearchStrategy[str]:
    return st.integers(min_value=10**9, max_value=10**12).map(lambda n: f"92{n}")


def customer_specs() -> st.SearchStrategy[CustomerSpec]:
    return st.builds(
        CustomerSpec,
        name=customer_names(),
        aliases=st.lists(customer_names(), max_size=3).map(tuple),
        deleted=st.booleans(),
        do_not_remind=st.booleans(),
        phone=st.one_of(st.none(), _normalised_phone()),
        has_settings=st.booleans(),
    )


def entry_specs(n_customers: int) -> st.SearchStrategy[EntrySpec]:
    return st.builds(
        EntrySpec,
        customer_index=st.integers(min_value=0, max_value=max(n_customers - 1, 0)),
        amount_paisa=st.integers(min_value=1, max_value=10_000_000),
        entry_type=st.sampled_from(["udhaar", "jama"]),
        entry_date=st.dates(min_value=date(2023, 1, 1), max_value=date(2026, 12, 31)).map(
            lambda d: d.isoformat()
        ),
        status=st.sampled_from(["confirmed", "confirmed", "proposed"]),
        deleted=st.booleans(),
        source=st.just("manual"),
        notes=st.one_of(st.none(), st.sampled_from(["a", "b", "c"])),
    )


@st.composite
def ledger_specs(draw, max_customers: int = 20, max_entries: int = 50) -> LedgerSpec:
    """0 to 20 Customers (0 to 3 aliases each), 0 to 50 Entries, Reminder_Settings."""
    customers = draw(st.lists(customer_specs(), max_size=max_customers))
    if not customers:
        return LedgerSpec()
    entries = draw(st.lists(entry_specs(len(customers)), max_size=max_entries))
    return LedgerSpec(customers=tuple(customers), entries=tuple(entries))
