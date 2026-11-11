"""Compose a reminder message from the approved templates.

The order of the parts lives here (greeting, fact, optional proof sentence,
ask, closing, optional shop line); the wording lives in ``message_templates``.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from app.reminders import ReminderLanguage
from app.reminders.bidi import isolate_always, isolate_if_opposite
from app.reminders.display_date import format_display_date
from app.reminders.message_templates import TemplateError, template_for
from app.reminders.rupee_text import format_rupees


@dataclass(frozen=True)
class RenderedMessage:
    text: str
    # Every inserted value exactly as it appears in the text (isolates included).
    inserted: tuple[str, ...]


def build_message(
    language: ReminderLanguage,
    *,
    customer_name: str,
    amount_paisa: int,
    oldest_unpaid_date: str,
    shop_name: str | None,
    include_proof_sentence: bool,
) -> RenderedMessage:
    """Build the message text, or raise ``TemplateError`` (never a partial text)."""
    tpl = template_for(language)
    if not isinstance(customer_name, str) or customer_name == "":
        raise TemplateError("customer name is empty")
    if shop_name is not None and (not isinstance(shop_name, str) or shop_name == ""):
        raise TemplateError("shop name is empty")
    try:
        when = date.fromisoformat(oldest_unpaid_date)
        amount = format_rupees(amount_paisa)
    except (ValueError, TypeError):
        raise TemplateError("unusable amount or date") from None

    name_v = isolate_if_opposite(customer_name, language)
    amount_v = amount
    date_v = format_display_date(when, language)
    if language == "urdu":
        amount_v = isolate_always(amount_v)
        date_v = isolate_always(date_v)
    inserted = [name_v, amount_v, date_v]

    greeting = tpl.greeting.format(customer_name=name_v)
    fact = tpl.fact.format(amount=amount_v, display_date=date_v)
    sentences = [fact]
    if include_proof_sentence:
        sentences.append(tpl.proof)
    sentences.append(tpl.ask)
    block2 = " ".join(sentences)

    block3 = tpl.closing
    if shop_name is not None:
        shop_v = isolate_if_opposite(shop_name, language)
        inserted.append(shop_v)
        block3 = block3 + "\n" + tpl.sign_off.format(shop_name=shop_v)

    text = "\n\n".join([greeting, block2, block3])
    return RenderedMessage(text=text, inserted=tuple(inserted))
