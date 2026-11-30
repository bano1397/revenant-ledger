---
inclusion: always
---

# Product: Revenant Ledger

Tagline: Revenant Ledger — brings dead paper khata registers back to life.

Revenant Ledger brings the paper shop ledger (khata / bahi khata) back to life. Small shopkeepers in Pakistan and South Asia keep customer credit (udhaar) in handwritten notebooks. They do not want to change how they write. Revenant Ledger reads a photo of a ledger page and turns it into a digital ledger.

## Users
- Primary: a small shopkeeper (kiryana store, dairy, pharmacy) who writes the khata by hand in Urdu, Roman Urdu or English. Often low on time, uses an Android phone, may read Urdu better than English.
- Secondary: the shopkeeper's family member who helps with accounts.

## Core promise
1. Photograph a page, and every line becomes an entry: date, customer, item, amount, type (credit given = udhaar, payment received = jama).
2. The shopkeeper reviews each line before it is saved. Nothing is saved silently.
3. Per-customer balances, oldest debts first.
4. Polite reminder messages in Urdu or English, sent through WhatsApp share links (no paid API).
5. Voice or text questions: "Ali ka kitna udhaar hai?"

## Non-negotiable rules
- Never invent a value. If a field is unreadable, mark it "unclear" and ask the user.
- Money is stored as integer paisa, never floats.
- A balance is always the sum of its entries. No hidden adjustments.
- Customer data stays private: no analytics, no third-party sharing beyond the vision model call.
- UI text available in Urdu and English. Urdu text is right-to-left.

## Theme
Kiroween Resurrection category. The "ghost" is the dead paper ledger rising back to life. Spooky touches (ink lifting off the page, a lantern glow on unclear lines) must help the user, never hide information.
