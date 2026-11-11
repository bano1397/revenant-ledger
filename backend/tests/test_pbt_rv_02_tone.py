"""Property test: drafted messages contain no tone-denylist entry (PBT-RV-2)."""
from __future__ import annotations

from hypothesis import given, strategies as st

from app.reminders.message_builder import build_message
from app.reminders.message_templates import TEMPLATES
from app.reminders.tone_denylist import TONE_DENYLIST, denylist_hits
from tests.strategies_reminders import customer_names, iso_dates, paisa, shop_names

_LANGS = st.sampled_from(["urdu", "roman_urdu"])


def _without_inserted(text: str, inserted: tuple[str, ...]) -> str:
    """Remove the inserted values (clarification C4: a name like "Police Khan" is allowed)."""
    for value in sorted(inserted, key=len, reverse=True):
        text = text.replace(value, " ")
    return text


# Feature: reminders-and-voice, Property 2: Drafted messages contain no tone-denylist entry
# (PBT-RV-2)
@given(
    language=_LANGS,
    name=customer_names(),
    amount=paisa().filter(lambda p: p > 0),
    when=iso_dates(),
    shop=st.one_of(st.none(), shop_names()),
    proof=st.booleans(),
)
def test_drafted_message_has_no_denylist_entry(language, name, amount, when, shop, proof):
    msg = build_message(
        language,
        customer_name=name,
        amount_paisa=amount,
        oldest_unpaid_date=when,
        shop_name=shop,
        include_proof_sentence=proof,
    )
    wording = _without_inserted(msg.text, msg.inserted)
    assert denylist_hits(wording, language) == []


def test_no_denylist_entry_in_either_template():
    for language, tpl in TEMPLATES.items():
        wording = " ".join(
            getattr(tpl, part)
            for part in ("greeting", "fact", "proof", "ask", "closing", "sign_off")
        )
        assert denylist_hits(wording, language) == []
        assert TONE_DENYLIST[language]
