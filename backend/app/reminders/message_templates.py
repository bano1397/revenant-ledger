"""Approved reminder wording (one module, so wording changes touch no logic).

Wording approved by Shehar Bano. The composer (``message_builder``) decides the
order of the parts; this module only holds the sentences.

Placeholders: ``{customer_name}``, ``{amount}``, ``{display_date}``,
``{shop_name}``.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from app.reminders import ReminderLanguage


class TemplateError(Exception):
    """A template is missing or a value to insert is unusable."""


@dataclass(frozen=True)
class MessageTemplate:
    greeting: str
    fact: str
    proof: str  # optional part
    ask: str
    closing: str
    sign_off: str  # optional part


TEMPLATES: dict[ReminderLanguage, MessageTemplate] = {
    "urdu": MessageTemplate(
        greeting="السلام علیکم {customer_name}،",
        fact="ہمارے کھاتے کے مطابق آپ کے ذمے {amount} باقی ہیں، جن میں سب سے پرانا حساب {display_date} کا ہے۔",
        proof="حوالے کے لیے ہمارے کھاتے کے صفحے کی تصویر ساتھ شامل ہے۔",
        ask="جب آپ کو سہولت ہو، براہِ مہربانی یہ رقم ادا کر دیجیے۔",
        closing="آپ کے تعاون کا شکریہ۔",
        sign_off="{shop_name}",
    ),
    "roman_urdu": MessageTemplate(
        greeting="Assalam o Alaikum {customer_name},",
        fact="Hamare khate ke mutabiq aap ke zimme {amount} baqi hain, jin mein sab se purana hisaab {display_date} ka hai.",
        proof="Hawale ke liye hamare khate ke safhe ki tasveer saath shamil hai.",
        ask="Jab aapko suhulat ho, meherbani karke yeh raqam ada kar dijiye.",
        closing="Aap ke taawun ka shukriya.",
        sign_off="{shop_name}",
    ),
}

MAX_TEMPLATE_CHARS = 500

# Order in which parts are composed, for length checks only.
_PART_NAMES = ("greeting", "fact", "proof", "ask", "closing", "sign_off")


def template_for(language: str) -> MessageTemplate:
    try:
        return TEMPLATES[language]  # type: ignore[index]
    except KeyError:
        raise TemplateError("no template for language") from None


def _total_length(t: MessageTemplate) -> int:
    return sum(len(getattr(t, n)) for n in _PART_NAMES)


for _lang, _tpl in TEMPLATES.items():
    assert _total_length(_tpl) <= MAX_TEMPLATE_CHARS, f"template {_lang} too long"

PLACEHOLDER_RE = re.compile(r"\{(\w+)\}")
