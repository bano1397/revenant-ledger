---
inclusion: fileMatch
fileMatchPattern: ["**/parsing/**", "**/*parse*", "**/*ocr*", "ghost_reader/src/ghost_reader/**", "backend/app/queries/**", "backend/tests/reader_regressions/**"]
---

# Urdu, Roman Urdu and number rules

Apply these whenever code reads or writes ledger text.

## Numerals
- Eastern Arabic-Indic (Urdu) digits: ۰ ۱ ۲ ۳ ۴ ۵ ۶ ۷ ۸ ۹ map to 0–9.
- Also accept Arabic-Indic ٠–٩ and Western 0–9. Mixed digits in one number are an error, mark "unclear".

## Entry type words
| Meaning | Urdu | Roman Urdu | English |
|---|---|---|---|
| Credit given (udhaar) | ادھار، باقی | udhaar, udhar, baqi | credit, due |
| Payment received (jama) | جمع، واپس، وصول | jama, wapis, wapas, wasool | paid, received |

## Months (Urdu)
جنوری=01, فروری=02, مارچ=03, اپریل=04, مئی=05, جون=06, جولائی=07, اگست=08, ستمبر=09, اکتوبر=10, نومبر=11, دسمبر=12

## Dates
- Shopkeepers often write `12/10` (day/month) without a year. Use the page year sent with the upload if present; otherwise leave the date unclear (ghost-reader Requirement 6.6). Never assume a year.
- `D/M/YY` and `D-M-YY` mean year 2000 + YY (for example `1/9/26` is 2026-09-01). Any other two-digit year is unclear.
- Never assume month/day order is American.

## Corrections
- A struck-through amount followed by a new amount: use the new amount and keep the old one in `notes`.
- "??" or an unreadable item: keep the row, set the field to null and confidence "low".
