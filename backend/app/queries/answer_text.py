"""All wording for query answers (APPROVED). Edit sentences here only.

Placeholders: {name}, {amount}, {date}, {count}, {days}. Code fills them in;
amounts come from ``format_rupees`` (integer arithmetic), dates are Display_Dates.
"""
from __future__ import annotations

from datetime import date
from typing import Literal

from app.queries.intent import Family
from app.reminders.bidi import isolate_always, isolate_if_opposite
from app.reminders.display_date import format_display_date
from app.reminders.rupee_text import format_rupees

Situation = Literal[
    "owes", "nothing_due", "advance", "choose_customer", "no_customer",
    "total", "oldest_header", "oldest_line", "nothing_overdue", "not_understood",
]

TEXTS: dict[str, dict[str, str]] = {
    "owes": {
        "urdu": "{name} کے ذمے {amount} باقی ہیں۔ سب سے پرانا حساب {date} کا ہے۔",
        "roman_urdu": "{name} ke zimme {amount} baqi hain. Sab se purana hisaab {date} ka hai.",
        "english": "{name} owes {amount}. The oldest unpaid date is {date}.",
    },
    "nothing_due": {
        "urdu": "{name} کا کوئی حساب باقی نہیں ہے۔",
        "roman_urdu": "{name} ka koi hisaab baqi nahin hai.",
        "english": "{name} has nothing due.",
    },
    "advance": {
        "urdu": "{name} نے {amount} پیشگی ادا کر رکھے ہیں۔",
        "roman_urdu": "{name} ne {amount} peshgi ada kiye hue hain.",
        "english": "{name} has paid {amount} in advance.",
    },
    "choose_customer": {
        "urdu": "ملتے جلتے نام ملے ہیں، براہ کرم صحیح گاہک منتخب کریں۔",
        "roman_urdu": "Milte julte naam mile hain, meherbani karke sahi customer chunein.",
        "english": "Several similar names were found. Please choose the right customer.",
    },
    "no_customer": {
        "urdu": "اس نام کا کوئی گاہک نہیں ملا۔",
        "roman_urdu": "Is naam ka koi customer nahin mila.",
        "english": "No customer with that name was found.",
    },
    "total": {
        "urdu": "کل {amount} باقی ہیں، {count} گاہکوں کے ذمے۔",
        "roman_urdu": "Kul {amount} baqi hain, {count} customers ke zimme.",
        "english": "A total of {amount} is owed by {count} customers.",
    },
    "oldest_header": {
        "urdu": "سب سے پرانے ادھار:",
        "roman_urdu": "Sab se purane udhaar:",
        "english": "Oldest debts:",
    },
    "oldest_line": {
        "urdu": "{name}: {amount}، {days} دن",
        "roman_urdu": "{name}: {amount}, {days} din",
        "english": "{name}: {amount}, {days} days",
    },
    "nothing_overdue": {
        "urdu": "کسی کا ادھار باقی نہیں ہے۔",
        "roman_urdu": "Kisi ka udhaar baqi nahin hai.",
        "english": "Nothing is overdue.",
    },
    "not_understood": {
        "urdu": (
            "سوال سمجھ نہیں آیا۔ مثال کے طور پر پوچھیں: «احمد کا کتنا ادھار ہے؟»، "
            "«کل کتنا ادھار ہے؟»، «سب سے پرانا ادھار»۔"
        ),
        "roman_urdu": (
            'Sawal samajh nahin aaya. Misal ke taur par poochein: "Ahmed ka kitna udhaar hai?", '
            '"Kul kitna udhaar hai?", "Sab se purana udhaar".'
        ),
        "english": (
            'I did not understand the question. For example, ask: "How much does Ahmed owe?", '
            '"Total outstanding", "Oldest debts".'
        ),
    },
}

LANGUAGES: tuple[Family, ...] = ("urdu", "roman_urdu", "english")


def _reminder_language(language: Family) -> Literal["urdu", "roman_urdu"]:
    return "urdu" if language == "urdu" else "roman_urdu"


def _name(name: str, language: Family) -> str:
    return isolate_if_opposite(name, _reminder_language(language))


def _amount(amount_paisa: int, language: Family) -> str:
    text = format_rupees(abs(amount_paisa))
    return isolate_always(text) if language == "urdu" else text


def _date(iso: str, language: Family) -> str:
    text = format_display_date(date.fromisoformat(iso), _reminder_language(language))
    return isolate_always(text) if language == "urdu" else text


def render(situation: Situation, language: Family, **values: str) -> str:
    return TEXTS[situation][language].format(**values)


def customer_owes(language: Family, name: str, balance_paisa: int, oldest_unpaid_date: str) -> str:
    return render("owes", language, name=_name(name, language),
                  amount=_amount(balance_paisa, language), date=_date(oldest_unpaid_date, language))


def nothing_due(language: Family, name: str) -> str:
    return render("nothing_due", language, name=_name(name, language))


def paid_in_advance(language: Family, name: str, balance_paisa: int) -> str:
    """``balance_paisa`` is negative; the text states its absolute value."""
    return render("advance", language, name=_name(name, language),
                  amount=_amount(balance_paisa, language))


def choose_customer(language: Family) -> str:
    return render("choose_customer", language)


def no_customer(language: Family) -> str:
    return render("no_customer", language)


def total_outstanding(language: Family, total_paisa: int, count: int) -> str:
    return render("total", language, amount=_amount(total_paisa, language), count=str(count))


def oldest_debts(language: Family, items: list[tuple[str, int, int]]) -> str:
    """``items`` are (customer_name, balance_paisa, days_overdue); empty means nothing overdue."""
    if not items:
        return render("nothing_overdue", language)
    lines = [render("oldest_header", language)]
    for name, paisa, days in items:
        lines.append(render("oldest_line", language, name=_name(name, language),
                            amount=_amount(paisa, language), days=str(days)))
    return "\n".join(lines)


def not_understood(language: Family) -> str:
    return render("not_understood", language)
