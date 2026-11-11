"""Property 10: Fallback_Parser is total and never invents a name (PBT-QV-2).

# Feature: reminders-and-voice, Property 10: Fallback_Parser is total and never invents a name

**Validates: Requirements 8.6, 8.7, 8.8, 8.9, 11.13**
"""
from hypothesis import given, strategies as st

from app.queries.fallback_parser import FallbackParser
from app.services.name_matcher import name_key

_PARSER = FallbackParser()

# Arbitrary text (control chars included), plus text built from grammar words
# so that name patterns are actually exercised.
_WORDS = st.sampled_from(
    ["ka", "kitna", "udhaar", "udhar", "baqi", "hai", "ہے", "کا", "کتنا", "ادھار",
     "how", "much", "does", "owe", "me", "balance", "hisaab", "se", "lena",
     "Ahmed", "احمد", "?", "؟", "."]
)
_TEXT = st.one_of(
    st.text(max_size=1000),
    st.text(alphabet=st.characters(codec="utf-8"), max_size=1000),
    st.lists(_WORDS, max_size=12).map(" ".join),
)


@given(_TEXT)
def test_parser_total_and_name_is_substring(text: str) -> None:
    intent = _PARSER.parse(text).intent  # must not raise
    if intent.kind == "customer_balance":
        assert intent.customer_name
        assert intent.customer_name in name_key(text)
    else:
        assert intent.customer_name is None
