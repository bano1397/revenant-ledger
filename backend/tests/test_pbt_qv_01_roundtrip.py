"""PBT-QV-1: Query_Formatter and Fallback_Parser round trip.

# Feature: reminders-and-voice, Property 9: Query_Formatter and Fallback_Parser round trip (PBT-QV-1)

**Validates: Requirements 8.1, 8.2, 8.3, 8.4, 8.5, 8.10, 11.12**
"""
from __future__ import annotations

from hypothesis import given, strategies as st

from app.queries.fallback_parser import FallbackParser
from app.queries.query_formatter import format_intent
from tests.strategies_reminders import intents, noisy_variants

LANGUAGES = ("roman_urdu", "urdu", "english")
# Vocabulary words that the noise strategy may respell; a name containing one
# would be altered by the respelling itself, which is not what is under test.
_VARIANT_SOURCES = ("udhaar", "baqi", "kitna", "hai")

_answerable = intents().filter(lambda i: i.kind != "unknown")
_parser = FallbackParser()


@given(intent=_answerable, language=st.sampled_from(LANGUAGES))
def test_format_then_parse_returns_original_intent(intent, language):
    assert _parser.extract(format_intent(intent, language)) == intent


@given(
    intent=_answerable.filter(
        lambda i: not any(v in (i.customer_name or "") for v in _VARIANT_SOURCES)
    ),
    language=st.sampled_from(LANGUAGES),
    data=st.data(),
)
def test_noise_and_spelling_variants_do_not_change_intent(intent, language, data):
    text = format_intent(intent, language)
    noisy = data.draw(noisy_variants(text))
    assert _parser.extract(noisy) == intent
