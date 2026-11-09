"""Shared Hypothesis strategies. Later tasks extend this module."""

from datetime import date

from hypothesis import strategies as st

_ASCII = "0123456789"
_ARABIC_INDIC = "٠١٢٣٤٥٦٧٨٩"
_EXT_ARABIC_INDIC = "۰۱۲۳۴۵۶۷۸۹"
_DIGIT_SETS = (_ASCII, _ARABIC_INDIC, _EXT_ARABIC_INDIC)


@st.composite
def digit_mixed(draw: st.DrawFn, text: str) -> str:
    """Rewrite each ASCII digit in text into one of three digit sets."""
    out: list[str] = []
    for ch in text:
        if ch in _ASCII:
            digit_set = draw(st.sampled_from(_DIGIT_SETS))
            out.append(digit_set[int(ch)])
        else:
            out.append(ch)
    return "".join(out)


def valid_dates() -> st.SearchStrategy[date]:
    return st.dates(date(1900, 1, 1), date(2100, 12, 31))


def model_env() -> st.SearchStrategy[str | None]:
    """An explicit argument or env value: None, empty, whitespace, or a name."""
    names = st.from_regex(r"[a-z][a-z0-9.\-]{0,20}", fullmatch=True)
    padded = st.builds(
        lambda p, n, s: f"{p}{n}{s}", st.sampled_from(["", " ", "\t"]), names, st.sampled_from(["", " ", "\n"])
    )
    return st.one_of(st.none(), st.just(""), st.sampled_from([" ", "\t", " \n "]), padded)
