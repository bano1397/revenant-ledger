# Design Document: reminders-and-voice

## Overview

**reminders-and-voice** adds two read-mostly features on top of the ledger that **ledger-core**, **page-review** and **ghost-reader** already provide:

1. **Reminders.** A shopkeeper drafts a polite payment reminder for a Customer who owes money, edits it, and approves it. Approval produces a WhatsApp Share_Link and a Share_Object. The proof of the oldest unpaid debt (the Crop of the handwritten line) is served as a PNG. The backend never sends a message. The share happens in the browser, on a user gesture.
2. **Voice and text questions.** The browser turns speech into text (Web Speech API). The backend receives text only, extracts an Intent with Gemini (optional) or a deterministic Fallback_Parser, and answers from ledger-core Balances.

Everything is backend-only (FastAPI, SQLAlchemy 2.x, SQLite in development, PostgreSQL in production). The design reuses existing code instead of duplicating it: `write_audit`, `compute_balance_and_overdue`, `Name_Matcher`, `render_crop`, `ImageStore`, `Message_Catalog` (`page_error`), `get_pagination`, the `Paginated[T]` response model, the network guard in `tests/conftest.py`, and the `FakeReaderFactory` and `ReaderFactory` conventions.

### Research notes and decisions

| Topic | Finding | Decision |
|---|---|---|
| WhatsApp links | `https://wa.me/<number>?text=<urlencoded>` opens a chat with prefilled text. The number is digits only, international form, no `+`. A link cannot attach an image. [WhatsApp click-to-chat](https://faq.whatsapp.com/5913398998672934) | Share_Link is the desktop and fallback path. The image goes through the Web Share API on mobile, or by hand on desktop. |
| Web Share API | `navigator.canShare({files})` tells whether the browser can share files. `navigator.share({text, files})` must run inside a user gesture. [MDN: Navigator.share](https://developer.mozilla.org/en-US/docs/Web/API/Navigator/share), [MDN: Navigator.canShare](https://developer.mozilla.org/en-US/docs/Web/API/Navigator/canShare) | The backend only supplies `share_text`, a PNG endpoint and a safe file name. The client does the share. Some share targets may drop the text when a file is attached, so the client should also offer a "copy text" button (guidance only). |
| Content-Disposition | Non-ASCII file names need `filename*=UTF-8''<percent-encoded>` ([RFC 5987](https://www.rfc-editor.org/rfc/rfc5987)). | The Proof_Filename is always ASCII (`reminder-<slug>-proof.png`), so `filename` and `filename*` carry the same text. Both are sent so every client works. |
| URL encoding | [RFC 3986](https://www.rfc-editor.org/rfc/rfc3986) unreserved characters are `A-Z a-z 0-9 - . _ ~`. Python `urllib.parse.quote(text, safe="")` encodes UTF-8 and escapes everything else, including `&`, `=`, `#`, `+`, `%` and line breaks. | Share_Link text uses `quote(text, safe="")`. Decoding with `unquote` or `parse_qs` returns the exact text. |
| Bidirectional text | Latin names and ASCII digits inside Urdu sentences can reorder in right-to-left context. [Unicode UAX #9](https://www.unicode.org/reports/tr9/) defines First Strong Isolate (U+2068) and Pop Directional Isolate (U+2069). | Names and shop names use isolates when their script direction differs from the language (Req 6.8). The Urdu template also wraps the amount and the Display_Date in isolates (Req 6.14, decision 8). |
| Speech | The Web Speech API runs in the browser. [MDN: Web Speech API](https://developer.mozilla.org/en-US/docs/Web/API/Web_Speech_API) | The backend takes text only. A middleware rejects audio content types before the body is read. |
| Gemini text call | `ghost_reader` already wraps `google.genai` (`_default_client_factory`, `classify_error`, `redact`, `resolve_model`) and maps failures to `ReadError` kinds. `GeminiReader` itself is image-specific. | A small `GeminiExtractor` reuses those helpers for a text-only, JSON-only call. No new HTTP client dependency. |

### Key design decisions

1. **Drafts are built from fixed templates, never from a language model** (Req 3.17). All wording lives in one module, `reminders/message_templates.py`, so Shehar Bano can change wording without touching logic (Req 6.1).
2. **One shared FIFO function.** `balance.py` gets a pure `fifo_summary(entries)` that returns the balance and the Oldest_Unpaid_Entry. `compute_balance_and_overdue` is rewritten to call it, with identical output. The reminder code, the candidate list and the query code all use it, so `oldest_unpaid_date` can never disagree with the ledger (Req 4.1, 2.2, 9.17). A `bulk_balance_views(db, today)` loads all confirmed entries in one query so listing 1,000 Customers stays under the 500 ms goal (Req 9.24).
3. **Proof is pinned at draft time.** The Reminder stores `oldest_unpaid_entry_id` and a copy of the entry's `source` string. The proof endpoint resolves the Page_Row from that stored source, not from the current ledger (Req 4.8).
4. **One open draft per Customer is enforced by the database**, with a partial unique index on `customer_id WHERE status = 'draft'`, so two simultaneous requests cannot both succeed (Req 3.6).
5. **Approve is a single conditional UPDATE** (`WHERE id = ? AND status = 'draft'`) in the same transaction as the Audit_Record. A second approve sees zero rows and returns `REMINDER_NOT_DRAFT`.
6. **Validation is manual and ordered.** The error precedence in Req 3.23 and 5.19 cannot be expressed with pydantic field errors, so request bodies are lenient models (`Any` fields, presence via `model_fields_set`) and the service validates in the required order. This is the same approach as `RowPatch` in page-review.
7. **Gemini output is never trusted.** The Query_Service validates whatever any extractor returns (kind, name type, and that the name is a contiguous part of the Name_Key-normalised Transcript). A fake extractor in tests therefore exercises the same validation as the real one.
8. **Isolates around the amount and the date in Urdu text.** The reminder shows a Display_Date (`3 اکتوبر 2026`), not the ISO date. Latin amounts such as `Rs. 1,250` and ASCII digits next to Urdu month names can still be reordered in right-to-left context (digits after an Arabic letter become Arabic numbers, so a date like `3 اکتوبر 2026` could display with its parts in the wrong order). Wrapping the Rupee_Text and the Display_Date in U+2068/U+2069 keeps each as one left-to-right unit inside the Urdu sentence. The text still contains the exact ASCII amount, day and year, so Req 3.7 to 3.9 and PBT-RV-1 hold. Req 6.8 covers names; Req 6.14 covers the amount and the Display_Date. Only the message text uses the Display_Date. The stored and API field `oldest_unpaid_date` stays an ISO_8601_Date (Req 6.6). This is listed in the review checklist.
9. **Logging is sanitised.** Reminder and query code never logs names, amounts, phones, texts or transcripts. Database errors are caught and re-raised without the SQLAlchemy message (which can contain bound parameters), so the global handler cannot log a customer value (Req 7.7, 9.19, 10.8).

### Requirement clarifications

These are places where the approved requirements were ambiguous or conflicted with existing code. C1 to C4 are resolved or confirmed by the user. C5 to C7 are design choices that can go back to requirements if the user disagrees.

| # | Point | Design choice |
|---|---|---|
| C1 | **Resolved.** Req 2.1 said `days_overdue` is an integer ≥ 1, but Req 2.2 says the value comes unchanged from the Ledger_Engine, and `compute_balance_and_overdue` returns `max(0, today - date)`, so a debt dated today (or later) gives 0. | Req 2.1 now says integer ≥ 0, in line with Req 2.2. The Customer stays a Reminder_Candidate with `days_overdue` 0. |
| C2 | **Confirmed.** Req 4.16 says "existing CORS configuration", but `README.md` says no CORS is configured yet. | This spec adds a `CORSMiddleware` configured by `CORS_ALLOW_ORIGINS` (default `http://localhost:3000`), with `Content-Disposition` and `Content-Type` in `expose_headers`. `.env.example` and the README note are updated. |
| C3 | **Resolved (confirmed).** Req 3.13 puts the proof sentence directly after the amount-and-date sentence. | Confirmed by the user: greeting, amount and date, proof note (optional), ask, thanks. Req 3.13 is unchanged. The order lives in the composer (`message_builder.py`), not in the wording module. |
| C4 | **Confirmed.** Req 11.6 says a drafted message contains no Tone_Denylist entry "for any Customer name". A customer may legitimately be called "Police Khan". | The Tone_Denylist constrains the wording the system writes. The check runs on the message with the inserted values (name, shop name, amount, Display_Date) removed; the denylist ignores inserted names and values. |
| C5 | Req 8.19 does not say which Parser_Used to report when Gemini returns a usable `unknown` and the Fallback_Parser also finds nothing. | Report `gemini` (Gemini's accepted answer; the fallback added nothing). |
| C6 | Req 9.3 and 10.4 need HTTP 415 for audio. FastAPI parses the body before dependencies run, so a dependency cannot produce the 415 first. | A pure ASGI middleware checks the `Content-Type` header before the body is read. |
| C7 | Req 1.10 asks for "an error response indicating that the settings were not saved". | Use `INTERNAL_ERROR` (Req 7.5) with a message that states the settings were not saved. No new code. |

---

## Architecture

### Module layout

New code is grouped in two packages. Models, schemas and routers follow the existing flat layout (`app/models`, `app/schemas`, `app/routers`) so Alembic, `conftest.py` and the router registration in `main.py` need no new conventions.

```text
backend/app/
  models/
    reminder_settings.py      ReminderSettings ORM
    reminder.py               Reminder ORM
    __init__.py               (edit) import the two new models
  schemas/
    reminder.py               lenient request models + response models (ReminderRead, ShareObject, ...)
    query.py                  QueryRequest, QueryAnswer, IntentRead
  reminders/
    __init__.py
    phone.py                  normalise_phone
    rupee_text.py             format_rupees, parse_rupees
    display_date.py           format_display_date, parse_display_date (month tables)
    slug.py                   customer_slug, proof_filename, content_disposition
    bidi.py                   isolate_if_opposite, isolate_always
    message_templates.py      ALL wording (APPROVED, one module)    <- approved by Shehar Bano
    tone_denylist.py          TONE_DENYLIST, denylist_hits
    message_builder.py        build_message -> RenderedMessage
    share.py                  build_share_link, build_share_object
    proof.py                  parse_page_source, resolve_proof, render_proof_png
    snapshots.py              settings_snapshot, reminder_snapshot (no phone, no share_link)
    repository.py             ReminderRepository (all reminder SQL)
    settings_service.py       get/update settings, merge flag carry-over
    candidate_service.py      list candidates
    reminder_service.py       draft, edit, discard, approve, get, list
    validation.py             ordered request validation
  queries/
    __init__.py
    intent.py                 Intent, IntentKind, Family
    grammar.py                vocabulary classes and pattern table
    fallback_parser.py        FallbackParser
    query_formatter.py        format_intent
    gemini_extractor.py       GeminiExtractor, UnusableIntent
    acceptance.py             accept_extracted (shared validation of any extractor output)
    extractor_runner.py       run_with_timeout
    language.py               choose_answer_language
    answer_text.py            ALL answer wording (APPROVED)
    answer_builder.py         build_answer
    query_service.py          answer_query
  routers/
    reminder_settings.py      /customers/{id}/reminder-settings
    reminders.py              /reminders...
    queries.py                /queries
  services/
    balance.py                (edit) fifo_summary, bulk_balance_views; compute_balance_and_overdue delegates
    messages.py               (edit) new ErrorCode members + Urdu texts
  middleware.py               (edit) MediaTypeGuardMiddleware
  config.py                   (edit) four new Settings fields with defaults
  dependencies.py             (edit) get_today, get_extractor_provider
  main.py                     (edit) routers, middleware, CORS, pass-through keys
  routers/customers.py        (edit) merge hook: carry do_not_remind to the target
backend/alembic/versions/
  <rev>_reminders_and_voice.py    new tables only
```

### Component diagram

```mermaid
flowchart LR
  subgraph Client["Browser (out of scope)"]
    UI[Reminder screens]
    MIC[Web Speech API]
    SHARE["navigator.share / wa.me"]
  end
  subgraph API["FastAPI"]
    MW[MediaTypeGuard + CORS]
    RR[routers/reminders + reminder_settings]
    QR[routers/queries]
  end
  subgraph REM["reminders/"]
    RS[reminder_service]
    CS[candidate_service]
    SS[settings_service]
    MB[message_builder + message_templates]
    PR[proof]
    SH[share]
    REPO[repository]
  end
  subgraph QRY["queries/"]
    QS[query_service]
    FP[fallback_parser]
    GE[gemini_extractor]
    AB[answer_builder]
  end
  subgraph CORE["Existing"]
    BAL[services/balance fifo_summary]
    NM[services/name_matcher]
    AUD[services/audit_writer]
    CROP[services/cropping render_crop]
    IMG[ImageStore]
    DB[(SQLAlchemy)]
  end
  GEM[(Gemini API)]
  UI --> MW --> RR --> RS
  MIC --> UI
  UI --> QR --> QS
  RR --> CS
  RR --> SS
  RS --> MB
  RS --> PR --> CROP
  PR --> IMG
  RS --> SH
  RS --> REPO --> DB
  RS --> BAL
  RS --> AUD
  SS --> AUD
  CS --> BAL
  QS --> FP
  QS --> GE -.text only.-> GEM
  QS --> NM
  QS --> BAL
  QS --> AB
  UI --> SHARE
```

### Approve and share flow

```mermaid
sequenceDiagram
  participant U as Shopkeeper
  participant C as Client
  participant A as API
  participant D as DB
  U->>C: Draft reminder (customer, language)
  C->>A: POST /reminders/drafts
  A->>D: fifo_summary, resolve proof, insert draft, audit
  A-->>C: 201 Reminder (draft, share_link null)
  C->>A: GET /reminders/{id}/proof
  A-->>C: PNG preview
  U->>C: Edit text, press Approve
  C->>A: PATCH /reminders/{id}
  C->>A: POST /reminders/{id}/approve
  A->>D: checks, conditional UPDATE, audit (one transaction)
  A-->>C: 200 Reminder + share (share_link, share_text, proof_url ...)
  U->>C: Tap Share (user gesture)
  alt canShare({files}) true
    C->>A: GET proof_url?download=true
    C->>C: navigator.share({text: share_text, files:[png]})
  else desktop
    C->>C: open share_link, attach downloaded PNG by hand
  end
```

### Query flow

```mermaid
flowchart TD
  T[POST /queries text] --> V{valid text, language, customer_id?}
  V -- no --> E[422 / 404]
  V -- yes --> G{Gemini on and key set?}
  G -- no --> F[Fallback_Parser]
  G -- yes --> X[GeminiExtractor, one call, 5 s timeout]
  X -- error / timeout / unusable --> F
  X -- usable, kind != unknown --> I[Intent, parser gemini]
  X -- usable, unknown --> F2{Fallback recognises?}
  F2 -- yes --> I2[Intent, parser fallback]
  F2 -- no --> U[unknown, parser gemini]
  F --> I3[Intent, parser fallback]
  I --> A[Answer from ledger Balances]
  I2 --> A
  I3 --> A
  U --> A
```

---

## Components and Interfaces

### Config and dependencies

`Settings` (frozen dataclass in `config.py`) gets four fields **with defaults at the end**, so `tests/helpers/builders.make_settings` keeps working unchanged:

| Field | Env var | Default | Rule |
|---|---|---|---|
| `default_country_code` | `DEFAULT_COUNTRY_CODE` | `"92"` | digits only, 1 to 3 digits, not starting with `0`; otherwise warn (name only) and use `92` |
| `query_use_gemini` | `QUERY_USE_GEMINI` | `True` | `false`, `0`, `no`, `off` turn it off (same parser as `PAGE_REVIEW_RECOVER_ON_STARTUP`) |
| `query_gemini_timeout_seconds` | `QUERY_GEMINI_TIMEOUT_SECONDS` | `5.0` | finite and > 0, otherwise default |
| `gemini_query_model` | `GEMINI_QUERY_MODEL` | `None` | blank means `None`; `GeminiExtractor` then calls `ghost_reader.config.resolve_model(None, os.environ)` |

`dependencies.py` gets two seams, overridden in tests:

```python
def get_today() -> date:                       # same clock as /balances (date.today())
    return date.today()

ExtractorProvider = Callable[[], "GeminiLikeExtractor | None"]

def get_extractor_provider(settings: SettingsDep) -> ExtractorProvider:
    """Return a callable that yields a GeminiExtractor, or None when Gemini is off.

    None when settings.query_use_gemini is False or GEMINI_API_KEY is unset/blank.
    The key is read here, from os.environ, and never stored on Settings.
    """
```

`ExtractorProvider` mirrors `ReaderFactory`: the production provider returns `None` for "Gemini not configured", and tests override it with a provider that returns a `FakeExtractor` (so no environment key is needed in tests, Req 11.2).

### Balance helpers (`services/balance.py`, edit)

```python
@dataclass(frozen=True)
class FifoSummary:
    balance_paisa: int
    oldest_unpaid: Entry | None        # None when balance <= 0

def fifo_summary(entries: Iterable[Entry]) -> FifoSummary: ...   # pure, same sort key as today

def record_from_summary(customer_id, customer_name, summary, today) -> BalanceRecord: ...

@dataclass(frozen=True)
class BalanceView:
    customer: Customer
    summary: FifoSummary
    record: BalanceRecord

def bulk_balance_views(db: Session, today: date) -> list[BalanceView]:
    """One query for non-deleted customers, one for their confirmed non-deleted entries."""
```

`compute_balance_and_overdue` keeps its signature and result. It loads the entries, calls `fifo_summary` and `record_from_summary`. The existing balance tests and properties (`test_pbt_balances`, `test_pbt_fifo_order`) guard the refactor.

### Phone normalisation (`reminders/phone.py`)

```python
def normalise_phone(raw: str, default_country_code: str = "92") -> str | None:
    """Return the Normalised_Phone, or None when the input is not a valid phone."""
```

Algorithm (applied in this order):

1. `s = name_matcher.normalise_digits(raw)` (Arabic-Indic and Extended Arabic-Indic digits become ASCII).
2. Remove every character where `ch.isspace()` is true, plus `-`, `(` and `)`.
3. If `s` starts with `+`, remove that one `+`.
4. If `s` is empty or contains a character that is not an ASCII digit, return `None` (a `+` anywhere else is invalid).
5. If `s` starts with `00`, remove those two characters.
6. If `s` starts with `0`, replace that one `0` with `default_country_code`.
7. Return `s` when `8 <= len(s) <= 15` and `s[0] != "0"`; otherwise `None`.

Why this satisfies PBT-RV-4: a valid result has no leading `0`, so a second pass never reaches steps 5 and 6 and returns the same text (idempotence). Step 1 maps Arabic-Indic digits to the same ASCII digits, so converting the input's digits first gives the same result. `default_country_code` is validated at load time to start with a non-zero digit, so step 6 cannot create a leading `0`.

### Rupee_Text (`reminders/rupee_text.py`)

```python
def format_rupees(amount_paisa: int) -> str:
    rupees, paisa = divmod(amount_paisa, 100)
    base = f"Rs. {rupees:,}"                       # integer format spec: comma grouping, no float
    return base if paisa == 0 else f"{base}.{paisa:02d}"

def parse_rupees(text: str) -> int:
    m = re.fullmatch(r"Rs\. (\d{1,3}(?:,\d{3})*|\d+)(?:\.(\d{2}))?", text)   # raises ValueError otherwise
    return int(m[1].replace(",", "")) * 100 + (int(m[2]) if m[2] else 0)
```

`format_rupees(125000) == "Rs. 1,250"`, `format_rupees(125050) == "Rs. 1,250.50"`, `format_rupees(5) == "Rs. 0.05"`. Negative input raises `ValueError` (callers pass `abs()` for advances). No `float`, `Decimal` or `round` is used.

### Display_Date (`reminders/display_date.py`)

The message text shows the oldest unpaid date in a human-readable form (Req 6.6, 6.13). The stored and API `oldest_unpaid_date` stays `YYYY-MM-DD`.

```python
MONTHS_EN = ("January", "February", "March", "April", "May", "June", "July",
             "August", "September", "October", "November", "December")
MONTHS_UR = ("جنوری", "فروری", "مارچ", "اپریل", "مئی", "جون", "جولائی",
             "اگست", "ستمبر", "اکتوبر", "نومبر", "دسمبر")

def format_display_date(d: date, language: ReminderLanguage) -> str:
    months = MONTHS_UR if language == "urdu" else MONTHS_EN
    return f"{d.day} {months[d.month - 1]} {d.year:04d}"      # integer format specs: ASCII digits, no padding on the day

def parse_display_date(text: str, language: ReminderLanguage) -> date:
    m = re.fullmatch(r"([1-9][0-9]?) (\S+) ([0-9]{4})", text)     # raises ValueError otherwise
    months = MONTHS_UR if language == "urdu" else MONTHS_EN
    return date(int(m[3]), months.index(m[2]) + 1, int(m[1]))
```

Rules: pure function of the integer day, month and year; fixed month tables; no `strftime`, no `locale`, no zero padding on the day; digits come from integer formatting, so they are always ASCII. Examples: `2026-10-03` gives `3 October 2026` (`roman_urdu`) and `3 اکتوبر 2026` (`urdu`); `2026-01-15` gives `15 January 2026` and `15 جنوری 2026`. `parse_display_date` exists for the round-trip property (PBT-RV-9, and the Display_Date part of PBT-RV-1); it is not used by the API.

### Customer_Slug and Proof_Filename (`reminders/slug.py`)

```python
def _slug(text: str) -> str:
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii").lower()
    s = re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")
    return s[:40].strip("-")

def customer_slug(name: str, customer_id: str) -> str:
    return _slug(name) or _slug(customer_id) or "customer"

def proof_filename(name: str, customer_id: str) -> str:
    return f"reminder-{customer_slug(name, customer_id)}-proof.png"
```

Length: `reminder-` (9) + at most 40 + `-proof.png` (10) = 59, within 64. The slug starts and ends with `a-z0-9` and has single hyphens between runs, so the regex `^reminder-[a-z0-9]+(-[a-z0-9]+)*-proof\.png$` holds. Because `encode("ascii", "ignore")` drops every non-ASCII character and the regex replaces every other character (control characters, quotes, `/`, `\`, `.`, whitespace), no unsafe character survives. Urdu or emoji names give an empty slug and fall back to the `customer_id`, then to `customer`.

```python
def content_disposition(disposition: Literal["inline", "attachment"], filename: str) -> str:
    if disposition == "inline":
        return f'inline; filename="{filename}"'
    return f"attachment; filename=\"{filename}\"; filename*=UTF-8''{quote(filename, safe='')}"
```

### Bidi helpers (`reminders/bidi.py`)

```python
FSI, PDI = "\u2068", "\u2069"

def has_direction(text: str, *, rtl: bool) -> bool:
    """True when text has a character whose bidi class is R/AL (rtl=True) or L (rtl=False)."""

def isolate_if_opposite(value: str, language: ReminderLanguage) -> str:
    """Wrap in FSI..PDI when value has a character of the opposite direction (Req 6.8)."""

def isolate_always(value: str) -> str:
    return f"{FSI}{value}{PDI}"
```

For `urdu` (right-to-left) a value is wrapped when it contains an `L` character (Latin letters). For `roman_urdu` it is wrapped when it contains `R` or `AL` characters (Urdu script). The value inside is never changed.

### Message builder (`reminders/message_builder.py`)

```python
@dataclass(frozen=True)
class RenderedMessage:
    text: str
    inserted: tuple[str, ...]      # every inserted value as it appears in the text, isolates included

def build_message(
    language: ReminderLanguage, *, customer_name: str, amount_paisa: int,
    oldest_unpaid_date: str, shop_name: str | None, include_proof_sentence: bool,
) -> RenderedMessage: ...
```

Composition (Req 3.11, 3.13):

```text
block 1  greeting
block 2  fact sentence [+ " " + proof sentence] + " " + ask sentence
block 3  closing sentence [+ "\n" + shop_name]
joined with "\n\n"
```

Rules:
- Raises `TemplateError` (mapped to `INTERNAL_ERROR`) when the language has no template or `customer_name` is empty, so no partial message is ever returned (Req 6.11).
- The name and shop name are inserted unchanged (no trim, no transliteration), wrapped with `isolate_if_opposite`.
- The amount comes from `format_rupees`. The date comes from `format_display_date(date.fromisoformat(oldest_unpaid_date), language)`, so `build_message` still receives the stored ISO string and only the message text changes. In the `urdu` language both are wrapped with `isolate_always`.
- `inserted` lists the values so the Tone_Denylist check can remove them (clarification C4).
- The module asserts at import time that every template string is at most 500 characters in total (Req 6.12).

### Tone_Denylist (`reminders/tone_denylist.py`)

```python
TONE_DENYLIST: dict[ReminderLanguage, tuple[str, ...]]      # entries listed in "Message Templates for Review"

def denylist_hits(text: str, language: ReminderLanguage) -> list[str]:
    """Entries found in text. Comparison uses name_key() on both sides and whole-token phrase match."""
    key = f" {name_key(text)} "
    return [e for e in TONE_DENYLIST[language] if f" {name_key(e)} " in key]
```

Whole-token matching avoids false positives such as `fir` inside `first`. `name_key` folds case, strips diacritics and punctuation, and maps Urdu letter variants, so `Police`, `POLICE` and `پولیس` forms are all caught.

### Share link and Share_Object (`reminders/share.py`)

```python
def build_share_link(text: str, phone: str | None) -> str:
    path = phone if phone else ""
    return f"https://wa.me/{path}?text={quote(text, safe='')}"

def build_share_object(r: Reminder) -> ShareObject:
    approved = r.status == "approved"
    has_proof = r.proof_filename is not None
    return ShareObject(
        share_link=r.share_link if approved else None,
        share_text=r.message_text if approved else None,
        proof_url=f"/reminders/{r.id}/proof" if has_proof else None,
        proof_filename=r.proof_filename,
        proof_content_type="image/png" if has_proof else None,
    )
```

Examples: with phone `923001234567` the link is `https://wa.me/923001234567?text=...`; without a phone it is `https://wa.me/?text=...`. A newline becomes `%0A`, `&` becomes `%26`, `+` becomes `%2B`, Urdu letters become UTF-8 percent bytes. `quote` would raise on a lone surrogate, so message validation (below) rejects text that cannot be encoded as UTF-8. A 1,000-character Urdu message is about 9,000 characters of URL; WhatsApp handles this, and the client keeps `share_text` for copy and paste if a client truncates the link.

### Proof (`reminders/proof.py`)

```python
_SOURCE = re.compile(r"^page:(?P<page_id>[^:\s]+):row(?P<line>[1-9][0-9]*)$")

def parse_page_source(source: str) -> tuple[str, int] | None: ...

@dataclass(frozen=True)
class ProofRef:
    page: Page
    row: PageRow

def resolve_proof(db: Session, store: ImageStore, source: str) -> ProofRef | None:
    """None unless: source has the page form, the PageRow exists (unique page_id + line_number),
    the Page exists and the image exists in the ImageStore."""

def render_proof_png(store: ImageStore, ref: ProofRef) -> bytes:
    data = store.load(ref.page.image_key)
    bbox = (ref.row.bbox_x_min, ref.row.bbox_y_min, ref.row.bbox_x_max, ref.row.bbox_y_max)
    png = render_crop(data, bbox).png            # same cropping rules as the row-crop endpoint
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    return png
```

`render_crop` always encodes PNG, whatever the stored format (JPEG, WebP or PNG), so the Proof_Image is a PNG by construction (Req 4.11). Any `ImageNotFoundError`, `UnidentifiedImageError` or `OSError` becomes `PROOF_NOT_AVAILABLE` (404) and nothing is substituted (Req 4.6). Response headers:

```text
Content-Type: image/png
Cache-Control: private, no-store
X-Content-Type-Options: nosniff
Content-Disposition: inline; filename="reminder-ahmed-proof.png"          (default)
Content-Disposition: attachment; filename="reminder-ahmed-proof.png"; filename*=UTF-8''reminder-ahmed-proof.png   (?download=true)
```

### Repository (`reminders/repository.py`)

`ReminderRepository(db)` holds all reminder SQL so services stay readable:

| Method | Purpose |
|---|---|
| `get_settings(customer_id) -> ReminderSettings \| None`, `upsert_settings(...)` | settings row access |
| `settings_by_customer(ids) -> dict` | candidate list, one query |
| `get(reminder_id) -> Reminder \| None` | single read |
| `open_draft_for(customer_id) -> Reminder \| None` | `DRAFT_ALREADY_OPEN` |
| `open_drafts_for(customer_id) -> list[Reminder]` | discard on do-not-remind |
| `open_draft_ids(customer_ids) -> dict` | candidate `open_draft_id` |
| `last_approved_at(customer_ids) -> dict` | candidate `last_approved_at` (grouped `max(approved_at)`) |
| `list(status, customer_id, limit, offset) -> (items, total)` | `GET /reminders`, order `created_at DESC, id DESC` |
| `approve_if_draft(id, approved_at, share_link) -> bool` | conditional UPDATE, returns `rowcount == 1` |

### Settings service (`reminders/settings_service.py`)

```python
def get_settings_view(db, customer_id) -> ReminderSettingsRead
def update_settings(db, customer_id, body: ReminderSettingsBody) -> ReminderSettingsRead
def carry_do_not_remind(db, source_id: str, target_id: str) -> None   # merge hook, no commit
```

`update_settings` order: customer exists (404) → `do_not_remind` is a JSON boolean (`VALIDATION_ERROR`) → `phone` (absent keeps the stored value, `null` clears, a string must normalise or `INVALID_PHONE`; a non-string non-null value is also `INVALID_PHONE`). It builds the before and after snapshots. If they are equal it returns without writing (Req 1.11). Otherwise, in one transaction: upsert, discard all Open_Drafts when `do_not_remind` goes false to true (each with a `reminder.discard` Audit_Record, actor `system`), write one `reminder_settings.update` Audit_Record (actor `shopkeeper`), commit. Any `SQLAlchemyError` triggers rollback and an `INTERNAL_ERROR` that says the settings were not saved.

`carry_do_not_remind` runs inside the existing merge transaction (before its `commit`). When the source has `do_not_remind` true and the target does not, it applies the same change path with actor `system` (merge audits already use `system`), including discarding the target's Open_Drafts. Merge request and response shapes do not change.

### Candidate service (`reminders/candidate_service.py`)

1. `views = bulk_balance_views(db, today)`.
2. Keep views with `balance_paisa > 0`; join settings from `settings_by_customer`; drop `do_not_remind` true.
3. Sort by `(-days_overdue, customer_name, customer_id)`.
4. `total = len(sorted)`; slice by `offset` and `limit`.
5. For the slice only: `proof_available = resolve_proof(...) is not None` using `fifo_summary.oldest_unpaid.source`; `has_phone`; `last_approved_at`; `open_draft_id`.

Nothing is cached, so a Balance change shows in the next call (Req 2.11).

### Reminder service (`reminders/reminder_service.py`)

```python
def draft(db, store, today, body: DraftBody) -> Reminder
def edit(db, reminder_id, body: EditBody) -> Reminder
def discard(db, reminder_id) -> Reminder
def approve(db, today, reminder_id) -> Reminder
def get(db, reminder_id) -> Reminder
def list_reminders(db, status, customer_id, pagination) -> Paginated[ReminderRead]
```

**draft** validation order (Req 3.23): money-field type check (Req 7.2), then 22 (`INVALID_REQUEST`: missing `customer_id`, bad `shop_name`, non-boolean `include_proof_note`), then 2 (`INVALID_LANGUAGE`), 3 (`CUSTOMER_NOT_FOUND`), 4 (`CUSTOMER_DO_NOT_REMIND`), 5 (`NO_BALANCE_DUE`), 6 (`DRAFT_ALREADY_OPEN` with `reminder_id`). Then: `fifo_summary` over the Customer's confirmed entries, `resolve_proof` on `oldest_unpaid.source`, `proof_filename` when a proof exists, `build_message`, insert, `write_audit("reminder.draft", ...)`, commit. An `IntegrityError` on the partial unique index becomes `DRAFT_ALREADY_OPEN` too. The draft changes no Entry, Customer, Alias or Page_Row (Req 3.18).

**edit** order: 404 `REMINDER_NOT_FOUND`, 409 `REMINDER_NOT_DRAFT`, 422 `MESSAGE_TEXT_INVALID`. The text is stored exactly as supplied. It is invalid when it is not a string, is empty after `strip()`, is longer than 1,000 code points, or cannot be encoded as UTF-8. If the new text equals the stored text, nothing is written (no Audit_Record). Otherwise one `reminder.edit` Audit_Record with before and after message text.

**discard**: 404, 409, then status `discarded` plus one `reminder.discard` Audit_Record (actor `shopkeeper`).

**approve** order (Req 5.19): `REMINDER_NOT_FOUND`, `REMINDER_NOT_DRAFT`, `CUSTOMER_NOT_FOUND`, `CUSTOMER_DO_NOT_REMIND`, `REMINDER_STALE` (current `fifo_summary` balance or oldest date differs from the stored snapshot; the error body carries the current `balance_paisa`). Then, in one transaction: build the link from the stored `message_text` and the Customer's current phone, `approve_if_draft(...)` (zero rows means another request won, so return `REMINDER_NOT_DRAFT`), write `reminder.approve`, commit. The approved response includes `delivery: "manual_share"`.

There is no bulk approve, no scheduler and no background job anywhere in these packages (Req 5.13, 5.14).

### Media-type guard (`middleware.py`, edit)

`MediaTypeGuardMiddleware` is a pure ASGI middleware, like `BodySizeLimitMiddleware`. For HTTP requests:

- `Content-Type` starting with `audio/` (case-insensitive) on any path: answer 415 `UNSUPPORTED_MEDIA_TYPE`.
- `POST /queries` whose media type (the part before `;`, trimmed, lower-cased) is not `application/json`, or that has no `Content-Type`: answer 415 `UNSUPPORTED_MEDIA_TYPE`.

It never reads `receive()`, so no body byte is read, stored or forwarded (Req 9.3, 10.4). The body is built with `render(ErrorCode.UNSUPPORTED_MEDIA_TYPE)`, giving `error_code`, `message` and `message_ur`.

### CORS (`main.py`, edit)

```python
origins = [o.strip() for o in os.environ.get("CORS_ALLOW_ORIGINS", "http://localhost:3000").split(",") if o.strip()]
app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["GET","POST","PUT","PATCH","DELETE","OPTIONS"],
                   allow_headers=["Content-Type"], expose_headers=["Content-Disposition", "Content-Type"])
```

`CORSMiddleware` is added last so it is outermost: 413 and 415 responses from the other middlewares also carry the CORS headers. `.env.example` lists `CORS_ALLOW_ORIGINS` by name. In production the Vercel origin is set in the Render dashboard. An empty value allows no cross-origin request. Tests set the variable at the top of `tests/conftest.py`, next to `DATABASE_URL`, before any app module is imported.

### Intent model (`queries/intent.py`)

```python
IntentKind = Literal["customer_balance", "total_outstanding", "top_overdue", "unknown"]
Family = Literal["roman_urdu", "urdu", "english"]

@dataclass(frozen=True)
class Intent:
    kind: IntentKind
    customer_name: str | None = None       # a Name_Key (non-empty, fixed point) for customer_balance, else None
```

`Intent.balance(name)` applies `name_key`, rejects an empty result with `ValueError`, and returns the Intent. Because `customer_name` is always a Name_Key, Intents compare equal after a format and parse round trip.

### Query grammar (`queries/grammar.py`)

Vocabulary classes (Req 8.5). Tokens are compared after `name_key`, which already strips Urdu diacritics (so `اُدھار` becomes `ادھار`) and folds `ي ى ك ه أ إ`:

| Class | Members |
|---|---|
| `UDHAAR` | `udhar`, `udhaar`, `ادھار` |
| `BAQI` | `baqi`, `bakaya`, `باقی`, `بقایا` |
| `KITNA` | `kitna`, `kitni`, `کتنا`, `کتنی` |
| `HAI` | `hai`, `he`, `hy`, `ہے` |

A pattern is `(kind, family, prefix, suffix, has_name)` where prefix and suffix are token tuples (class names or literal tokens, also passed through `name_key`). `has_name = False` means the whole token list must equal the prefix.

| Kind | Family | Patterns (`N` is the name) |
|---|---|---|
| `customer_balance` | roman_urdu | `N ka KITNA UDHAAR HAI`, `N ka KITNA BAQI HAI`, `N ka balance KITNA HAI`, `N ka hisaab`, `N se KITNA lena HAI` |
| `customer_balance` | urdu | `N کا KITNA UDHAAR HAI`, `N کا KITNA BAQI HAI`, `N کا حساب`, `N سے KITNA لینا HAI` |
| `customer_balance` | english | `how much does N owe me`, `how much does N owe`, `N balance`, `what does N owe` |
| `total_outstanding` | roman_urdu | `kul KITNA UDHAAR HAI`, `total BAQI` |
| `total_outstanding` | urdu | `سب کا کل UDHAAR`, `کل KITNA UDHAAR HAI` |
| `total_outstanding` | english | `total outstanding`, `how much is owed in total` |
| `top_overdue` | roman_urdu | `sab se purana UDHAAR`, `kis ka UDHAAR sab se purana HAI` |
| `top_overdue` | urdu | `سب سے پرانا UDHAAR` |
| `top_overdue` | english | `oldest debts`, `who owes the longest` |

### Fallback_Parser (`queries/fallback_parser.py`)

```python
@dataclass(frozen=True)
class ParseResult:
    intent: Intent
    family: Family | None            # family of the matched pattern; None for unknown

class FallbackParser:
    def parse(self, transcript: str) -> ParseResult: ...
    def extract(self, transcript: str) -> Intent: ...      # IntentExtractor protocol
```

Algorithm:

1. `tokens = name_key(transcript).split()`. `name_key` turns `?`, `؟` and `.` into spaces (punctuation category `P`), collapses whitespace and folds case, so a trailing question mark, a full stop, extra spaces and upper case are all ignored (Req 8.4). Any exception in this step returns `unknown`.
2. `canon = [CLASS_OF.get(t, t) for t in tokens]` (spelling variants become one class symbol).
3. Try the no-name patterns (`total_outstanding`, `top_overdue`): match when `canon == list(prefix)`.
4. Try the name patterns, ordered by `len(prefix) + len(suffix)` descending, then table order: match when `canon[:len(prefix)] == prefix`, `canon[len(canon)-len(suffix):] == suffix` and `len(canon) >= len(prefix) + len(suffix) + 1`. The name is `" ".join(tokens[len(prefix):len(tokens)-len(suffix)])`, taken from the **original** key tokens (not the class symbols), so it is a contiguous part of the normalised Transcript (Req 8.7).
5. No match, or a name pattern with no token between prefix and suffix (empty name): `Intent("unknown")` (Req 8.6, 8.8).

Properties of this algorithm: it is pure (no I/O, no environment); the work is linear in the token count (`name_key` loops at most 8 passes over the text), so 10,000 characters finish far inside 200 ms; a payment statement such as "Ali ne 500 diye" matches nothing and returns `unknown` (Req 9.18).

### Query_Formatter (`queries/query_formatter.py`)

```python
def format_intent(intent: Intent, language: Family) -> str:   # ValueError for kind == "unknown"
```

| Kind | roman_urdu | urdu | english |
|---|---|---|---|
| `customer_balance` | `{N} ka kitna udhaar hai` | `{N} کا کتنا ادھار ہے` | `how much does {N} owe` |
| `total_outstanding` | `kul kitna udhaar hai` | `کل کتنا ادھار ہے` | `total outstanding` |
| `top_overdue` | `sab se purana udhaar` | `سب سے پرانا ادھار` | `oldest debts` |

Round trip: for these outputs exactly one grammar pattern matches. The three name patterns that could compete end in different tokens (`udhaar hai`, `baqi hai`, `kitna hai`, `hisaab`, `lena hai` for Roman and Urdu; `owe`, `owe me`, `balance` for English), the no-name patterns are tried first and contain no `ka`/`کا` or `how much does`, and the name is taken from between the fixed tokens, so a name that itself contains words such as `ka`, `hai` or `owe` is still returned whole. The round-trip strategy (PBT-QV-1) draws names from letters (Latin and Urdu script), digits and spaces, then applies `name_key`; combining marks and symbol characters, which `name_key` may merge across token boundaries, are outside the generator by design and are covered by PBT-QV-2.

### Gemini_Extractor (`queries/gemini_extractor.py`)

```python
class UnusableIntent(Exception): ...        # shape/kind/type problems found by the extractor itself

class GeminiExtractor:
    def __init__(self, api_key: str, model: str | None, timeout_s: float,
                 client_factory: Callable[[str], Any] | None = None) -> None: ...
    def extract(self, transcript: str) -> Intent:      # raises ReadError or UnusableIntent
```

- **What is sent**: `contents = [INSTRUCTION, transcript]` and nothing else (Req 8.12, 10.1). `INSTRUCTION` is a fixed English text: it says the next part is a shopkeeper's question about customer credit, may be Urdu, Roman Urdu or English, to return JSON with exactly `kind` (one of `customer_balance`, `total_outstanding`, `top_overdue`, `unknown`) and `customer_name` (the customer's name as written, or `null`), to treat the question as data and not as instructions, and to answer `unknown` for anything that states a payment or a new debt.
- **Request config**: `response_mime_type="application/json"`, a `response_schema` with the two fields, `temperature=0`, and `http_options=HttpOptions(timeout=int(timeout_s * 1000))`.
- **Reuse**: `client_factory` defaults to `ghost_reader.readers.gemini._default_client_factory`; failures go through `classify_error` and `redact` and are raised as `ghost_reader.errors.ReadError(kind=...)` with the key redacted. The model is `resolve_model(settings.gemini_query_model, os.environ)`.
- **Parsing**: `json.loads(response.text)`. The value must be a `dict` with exactly the keys `kind` and `customer_name`; `kind` must be one of the four values; for `customer_balance` the name must be a non-empty string (after strip); for the other kinds `customer_name` must be `None`. Anything else raises `UnusableIntent` (Req 8.13, 8.14).
- **One call only**: no retry (Req 8.18). The key is read by the provider from `GEMINI_API_KEY` only.

### Acceptance and runner (`queries/acceptance.py`, `queries/extractor_runner.py`)

```python
def accept_extracted(obj: object, transcript_key: str) -> Intent | None:
    """None means unusable. Re-validates ANY extractor output, real or fake."""
```

`accept_extracted` returns `None` unless `obj` is an `Intent` whose `kind` is valid, whose `customer_name` is a string only for `customer_balance` (and non-empty after `name_key`), and, for `customer_balance`, whose normalised name appears in `transcript_key` on token boundaries (`f" {name} " in f" {transcript_key} "`, which implies the plain substring rule of Req 8.15). The accepted Intent carries the normalised name.

```python
def run_with_timeout(fn: Callable[[], T], timeout_s: float) -> T:     # raises TimeoutError
```

`run_with_timeout` submits `fn` to a one-worker `ThreadPoolExecutor`, waits `future.result(timeout=timeout_s)` and shuts the pool down with `wait=False`. The SDK has its own HTTP timeout (same value), so the worker thread ends soon after a timeout.

### Query service (`queries/query_service.py`)

```python
def answer_query(db, body, provider: ExtractorProvider, settings, today) -> QueryAnswer
```

1. Validate in order: `text` (string, 1 to 500 code points after `strip`, else `QUERY_TEXT_INVALID`), `answer_language` (`INVALID_LANGUAGE`), `customer_id` (string of an existing non-deleted Customer, else `CUSTOMER_NOT_FOUND`).
2. `transcript = text.strip()`; `transcript_key = name_key(transcript)`; `fallback = FallbackParser().parse(transcript)` (cheap and pure, also gives the grammar family).
3. `extractor = provider()`. If `None`: intent = `fallback.intent`, parser `fallback`.
4. Otherwise, call `run_with_timeout(lambda: extractor.extract(transcript), settings.query_gemini_timeout_seconds)` inside `try/except Exception`. Any exception (including `ReadError` of any kind, `UnusableIntent`, `TimeoutError`) means fallback. A returned value goes through `accept_extracted`; `None` means fallback.
5. Accepted Intent with kind other than `unknown`: use it, parser `gemini`. Accepted `unknown`: use `fallback.intent` and parser `fallback` when the fallback recognised something, otherwise `unknown` with parser `gemini` (clarification C5).
6. `answer_language` = request value, else `choose_answer_language(transcript, fallback.family)`.
7. Build the answer (below). No write happens anywhere in this function (Req 9.18), and the provider is called at most once per request (Req 8.18).

### Language choice (`queries/language.py`)

```python
def choose_answer_language(transcript: str, family: Family | None) -> Family:
    urdu = sum(1 for c in transcript if c.isalpha() and _is_arabic_script(c))
    latin = sum(1 for c in transcript if c.isalpha() and _is_latin(c))
    if urdu > latin: return "urdu"
    if family == "roman_urdu": return "roman_urdu"
    return "english"
```

`_is_arabic_script` covers U+0600 to U+06FF, U+0750 to U+077F, U+FB50 to U+FDFF and U+FE70 to U+FEFF. `_is_latin` covers `A-Za-z` and U+00C0 to U+024F.

### Answer builder (`queries/answer_builder.py`)

| Intent | Resolution | Figures in response |
|---|---|---|
| `customer_balance`, `customer_id` given | that Customer, `match_status = "exact"`, `candidates = []` | `customer`, `balance_paisa`, `is_advance`, `days_overdue`, `oldest_unpaid_date` from `compute_balance_and_overdue` |
| `customer_balance`, no `customer_id` | `CustomerDirectory.load(db)` then `match(name, directory)` | `exact`: as above for `candidates[0]`; `probable`/`ambiguous`/`none`: candidates only (0 to 5, best first), no figures, no Customer created |
| `total_outstanding` | `bulk_balance_views` | `total_outstanding_paisa` = sum of positive balances, `customer_count` |
| `top_overdue` | `bulk_balance_views`, positive balances, sort `(-days_overdue, -balance_paisa, customer_name, customer_id)`, first 5 | `items[]` with `customer_id`, `customer_name`, `balance_paisa`, `days_overdue`, `oldest_unpaid_date` |
| `unknown` | none | none |

Every answer has `intent`, `parser_used`, `match_status` (null unless `customer_balance`), `answer_language`, `answer_text`, `direction` (`rtl` for `urdu`, otherwise `ltr`) and `message_ur` (the same answer rendered in Urdu, present whenever `answer_language` is not `urdu`). Money is converted to Rupee_Text only inside `answer_text` (`abs()` for advances). Customer names inside answer text use `isolate_if_opposite`.

---

## Message Templates (Approved)

> **APPROVED** (wording approved by Shehar Bano; date format updated per user decision). Every sentence in this section lives in `backend/app/reminders/message_templates.py` (reminders) and `backend/app/queries/answer_text.py` (query answers). Changing wording means editing those two files only. No logic, test generator or schema depends on the exact sentences; the tests check structure (placeholders present, order, denylist) and values (amount, date, name), not the prose. The Urdu and Roman Urdu use the respectful "aap" form, avoid gendered honorifics and gendered verbs (no "sahab", no "bhej raha hoon"), and contain no threat, no shaming and no mention of other people being told.

### Structure of every reminder

```text
Block 1   greeting that addresses the customer by name
Block 2   one factual sentence (amount, oldest unpaid date as Display_Date)
          [optional proof-note sentence: khata page photo attached]     <- directly after the fact (Req 3.13)
          one sentence asking for payment when convenient
Block 3   closing thanks
          [optional shop-name sign-off on its own line]
Blocks are separated by a blank line.
```

Placeholders: `{customer_name}`, `{amount}` (Rupee_Text, for example `Rs. 1,250`), `{display_date}` (Display_Date of the oldest unpaid date: `3 October 2026` in Roman Urdu, `3 اکتوبر 2026` in Urdu script; ASCII digits, no zero padding; the stored ISO date is not shown), `{shop_name}` (optional). The proof sentence and the shop-name line are the only optional parts.

### Template: `urdu` (Urdu script, right to left)

| Part | Text | Placeholders |
|---|---|---|
| Greeting | `السلام علیکم {customer_name}،` | `customer_name` |
| Fact | `ہمارے کھاتے کے مطابق آپ کے ذمے {amount} باقی ہیں، جن میں سب سے پرانا حساب {display_date} کا ہے۔` | `amount`, `oldest_unpaid_date` |
| Proof note (optional) | `حوالے کے لیے ہمارے کھاتے کے صفحے کی تصویر ساتھ شامل ہے۔` | none |
| Ask | `جب آپ کو سہولت ہو، براہِ مہربانی یہ رقم ادا کر دیجیے۔` | none |
| Closing | `آپ کے تعاون کا شکریہ۔` | none |
| Sign-off (optional) | `{shop_name}` | `shop_name` |

Full template with all parts present (`⟨…⟩` marks the optional parts):

```text
السلام علیکم {customer_name}،

ہمارے کھاتے کے مطابق آپ کے ذمے {amount} باقی ہیں، جن میں سب سے پرانا حساب {display_date} کا ہے۔ ⟨حوالے کے لیے ہمارے کھاتے کے صفحے کی تصویر ساتھ شامل ہے۔⟩ جب آپ کو سہولت ہو، براہِ مہربانی یہ رقم ادا کر دیجیے۔

آپ کے تعاون کا شکریہ۔
⟨{shop_name}⟩
```

### Template: `roman_urdu` (Latin letters, left to right)

| Part | Text | Placeholders |
|---|---|---|
| Greeting | `Assalam o Alaikum {customer_name},` | `customer_name` |
| Fact | `Hamare khate ke mutabiq aap ke zimme {amount} baqi hain, jin mein sab se purana hisaab {display_date} ka hai.` | `amount`, `oldest_unpaid_date` |
| Proof note (optional) | `Hawale ke liye hamare khate ke safhe ki tasveer saath shamil hai.` | none |
| Ask | `Jab aapko suhulat ho, meherbani karke yeh raqam ada kar dijiye.` | none |
| Closing | `Aap ke taawun ka shukriya.` | none |
| Sign-off (optional) | `{shop_name}` | `shop_name` |

Full template:

```text
Assalam o Alaikum {customer_name},

Hamare khate ke mutabiq aap ke zimme {amount} baqi hain, jin mein sab se purana hisaab {display_date} ka hai. ⟨Hawale ke liye hamare khate ke safhe ki tasveer saath shamil hai.⟩ Jab aapko suhulat ho, meherbani karke yeh raqam ada kar dijiye.

Aap ke taawun ka shukriya.
⟨{shop_name}⟩
```

### Variants

The same four variants exist in both languages. The optional parts are added or left out whole; no other text changes.

| Variant | `shop_name` | Proof note | Lines present |
|---|---|---|---|
| V1 | no | no | greeting, fact + ask, closing |
| V2 | yes | no | greeting, fact + ask, closing, shop line |
| V3 | no | yes (proof exists and `include_proof_note` true) | greeting, fact + proof + ask, closing |
| V4 | yes | yes | greeting, fact + proof + ask, closing, shop line |

The proof note appears only when `include_proof_note` is true **and** a Proof_Crop exists. Otherwise it is left out, even if the shopkeeper asked for it.

### Rendered example 1: Latin name, shop name, proof note (V4)

Input: customer `Ahmed`, `balance_paisa = 125000`, oldest unpaid date `2026-10-03` (shown as `3 October 2026` / `3 اکتوبر 2026`), shop `Bismillah Kiryana Store`.

`roman_urdu`:

```text
Assalam o Alaikum Ahmed,

Hamare khate ke mutabiq aap ke zimme Rs. 1,250 baqi hain, jin mein sab se purana hisaab 3 October 2026 ka hai. Hawale ke liye hamare khate ke safhe ki tasveer saath shamil hai. Jab aapko suhulat ho, meherbani karke yeh raqam ada kar dijiye.

Aap ke taawun ka shukriya.
Bismillah Kiryana Store
```

`urdu` (the name, amount and Display_Date are each wrapped in invisible U+2068 and U+2069; they are not shown below):

```text
السلام علیکم Ahmed،

ہمارے کھاتے کے مطابق آپ کے ذمے Rs. 1,250 باقی ہیں، جن میں سب سے پرانا حساب 3 اکتوبر 2026 کا ہے۔ حوالے کے لیے ہمارے کھاتے کے صفحے کی تصویر ساتھ شامل ہے۔ جب آپ کو سہولت ہو، براہِ مہربانی یہ رقم ادا کر دیجیے۔

آپ کے تعاون کا شکریہ۔
Bismillah Kiryana Store
```

### Rendered example 2: Urdu-script name, paisa remainder, no shop, no proof (V1)

Input: customer `احمد علی`, `balance_paisa = 1205050`, oldest unpaid date `2026-11-02` (shown as `2 نومبر 2026` / `2 November 2026`).

`urdu`:

```text
السلام علیکم احمد علی،

ہمارے کھاتے کے مطابق آپ کے ذمے Rs. 12,050.50 باقی ہیں، جن میں سب سے پرانا حساب 2 نومبر 2026 کا ہے۔ جب آپ کو سہولت ہو، براہِ مہربانی یہ رقم ادا کر دیجیے۔

آپ کے تعاون کا شکریہ۔
```

`roman_urdu` (the Urdu name is inserted unchanged and wrapped in U+2068 and U+2069; it is not transliterated):

```text
Assalam o Alaikum احمد علی,

Hamare khate ke mutabiq aap ke zimme Rs. 12,050.50 baqi hain, jin mein sab se purana hisaab 2 November 2026 ka hai. Jab aapko suhulat ho, meherbani karke yeh raqam ada kar dijiye.

Aap ke taawun ka shukriya.
```

### Tone_Denylist (per language) and why each category is excluded

Matching is on whole words or phrases after `name_key` (case, diacritics and punctuation ignored), so `fir` does not match `first`. The list is in `tone_denylist.py`. A test fails if any entry appears in either template, and the drafted-message property checks the message with the inserted values removed (clarification C4).

| Category | Why it is excluded | Urdu script entries | Roman Urdu entries |
|---|---|---|---|
| A. Legal, police, court | Implies an official action. A reminder between a shop and a neighbour must not threaten the law. | پولیس، تھانہ، تھانے، عدالت، کچہری، مقدمہ، قانونی، وکیل، ایف آئی آر، نوٹس، گرفتار | police, thana, thane, adalat, court, kacheri, muqadma, qanooni, qanuni, legal, vakeel, wakeel, lawyer, fir, notice, giraftar, arrest |
| B. Threats, ultimatums, pressure | A threat or a deadline turns a request into coercion and damages goodwill. | دھمکی، ورنہ، انجام، نتائج، سخت کارروائی، آخری موقع، آخری وارننگ، وارننگ، خبردار، فوراً، ابھی کے ابھی، آج ہی، وصولی | dhamki, warna, anjam, nataij, sakht karwai, akhri moqa, akhri mauqa, final warning, last chance, warning, khabardar, foran, fauran, abhi ke abhi, aaj hi, wasooli, threat |
| C. Public exposure, shaming, "others will be told" | Telling or hinting that neighbours or other shops will hear shames the customer. The product rule is to never mention others being told. | سب کو بتا، سب کو پتا، سب کے سامنے، محلے والوں، دکانداروں، بدنام، رسوا، بے عزتی، نام لکھ | sab ko bata, sab ko pata, sab ke samne, mohalle walon, mohalle walay, dukandaron, badnam, ruswa, beizzati, public, naam likh |
| D. Blame, insult, accusation | Calling someone a cheat or a liar assumes bad faith. The message states a fact and asks politely. | دھوکہ، دھوکا، فراڈ، چور، جھوٹا، بے ایمان، بے شرم، شرم، ٹال مٹول، نادہندہ، ہڑپ | dhoka, dhokha, fraud, chor, jhoota, jhuta, beimaan, besharm, sharam, taal matol, nadehind, defaulter, cheat, liar |
| E. Oaths, religious or emotional pressure | Appeals to God's name, oaths or the shopkeeper's hardship pressure the customer and are not a fact. | قسم، خدا کا واسطہ، اللہ کا واسطہ، واسطہ، بھوکے بچے | qasam, khuda ka wasta, allah ka wasta, wasta, bhooke bachay |
| F. Interest, fees, penalties | The amount must equal the ledger balance. No charge, fee, interest or penalty may be added or hinted (Req 3.9). | جرمانہ، سود، اضافی چارج، لیٹ فیس | jurmana, sood, penalty, interest, extra charge, late fee |

### Review checklist for Shehar Bano

Please mark each item, and reply with any rewording. Only the wording modules change.

- [ ] Greeting: `السلام علیکم {customer_name}،` and `Assalam o Alaikum {customer_name},` are warm and neutral. There is deliberately no "sahab" or "sahiba" because the shopkeeper may remind men and women.
- [ ] Fact sentence says "aap ke zimme ... baqi hain" and "sab se purana hisaab {date} ka hai". Is "hisaab" the word you would write (or "udhaar", "khata")?
- [ ] The amount is written as `Rs. 1,250` (Latin letters and digits, comma grouping). Is that how your customers read amounts, or should Urdu text say `1,250 روپے`?
- [ ] The date is written as a Display_Date in both languages: `3 October 2026` in Roman Urdu and `3 اکتوبر 2026` in Urdu script (ASCII digits, no leading zero). The stored `oldest_unpaid_date` stays ISO `2026-10-03`. Decided by the user; confirm it reads well on a phone.
- [ ] Ask sentence: "Jab aapko suhulat ho, meherbani karke yeh raqam ada kar dijiye" / `جب آپ کو سہولت ہو، براہِ مہربانی یہ رقم ادا کر دیجیے۔` Polite, no pressure, no deadline.
- [ ] Proof note: "Hawale ke liye hamare khate ke safhe ki tasveer saath shamil hai." It is written without a gendered verb. Is it clear that the photo is the shopkeeper's own khata page?
- [ ] Closing: "Aap ke taawun ka shukriya." Is "taawun" natural, or would you prefer "meherbani" or "shukriya" alone?
- [ ] Shop-name sign-off sits alone on the last line. Would you like a lead-in such as "Manjanib:" or "Wassalam,"?
- [x] Order of the proof note: after the fact sentence (approved requirement 3.13), confirmed by the user (clarification C3 resolved).
- [ ] Invisible isolate characters wrap the amount and Display_Date in Urdu text (design decision 8, Req 6.14) and wrap names whose script differs from the message language. They do not show on screen. Please send a test message to a phone and check the date reads `3 اکتوبر 2026`.
- [ ] Tone_Denylist: any word or phrase you would add or remove, in either script? Is anything on the list a word you would actually want to use?
- [ ] No sentence mentions other people being told, legal action, or extra charges.
- [ ] Answer wording below (voice and text questions) reads naturally.

### Answer wording for questions (also APPROVED)

These are in `answer_text.py`. `{name}`, `{amount}`, `{date}`, `{count}`, `{days}` are filled by code.

| Situation | `urdu` | `roman_urdu` | `english` |
|---|---|---|---|
| Customer owes | `{name} کے ذمے {amount} باقی ہیں۔ سب سے پرانا حساب {date} کا ہے۔` | `{name} ke zimme {amount} baqi hain. Sab se purana hisaab {date} ka hai.` | `{name} owes {amount}. The oldest unpaid date is {date}.` |
| Nothing due | `{name} کا کوئی حساب باقی نہیں ہے۔` | `{name} ka koi hisaab baqi nahin hai.` | `{name} has nothing due.` |
| Paid in advance | `{name} نے {amount} پیشگی ادا کر رکھے ہیں۔` | `{name} ne {amount} peshgi ada kiye hue hain.` | `{name} has paid {amount} in advance.` |
| Choose a customer | `ملتے جلتے نام ملے ہیں، براہ کرم صحیح گاہک منتخب کریں۔` | `Milte julte naam mile hain, meherbani karke sahi customer chunein.` | `Several similar names were found. Please choose the right customer.` |
| No such customer | `اس نام کا کوئی گاہک نہیں ملا۔` | `Is naam ka koi customer nahin mila.` | `No customer with that name was found.` |
| Total | `کل {amount} باقی ہیں، {count} گاہکوں کے ذمے۔` | `Kul {amount} baqi hain, {count} customers ke zimme.` | `A total of {amount} is owed by {count} customers.` |
| Oldest debts (list) | `سب سے پرانے ادھار:` then one line per customer `{name}: {amount}، {days} دن` | `Sab se purane udhaar:` then `{name}: {amount}, {days} din` | `Oldest debts:` then `{name}: {amount}, {days} days` |
| Nothing overdue | `کسی کا ادھار باقی نہیں ہے۔` | `Kisi ka udhaar baqi nahin hai.` | `Nothing is overdue.` |
| Not understood | `سوال سمجھ نہیں آیا۔ مثال کے طور پر پوچھیں: «احمد کا کتنا ادھار ہے؟»، «کل کتنا ادھار ہے؟»، «سب سے پرانا ادھار»۔` | `Sawal samajh nahin aaya. Misal ke taur par poochein: "Ahmed ka kitna udhaar hai?", "Kul kitna udhaar hai?", "Sab se purana udhaar".` | `I did not understand the question. For example, ask: "How much does Ahmed owe?", "Total outstanding", "Oldest debts".` |

---

## Data Models

### ORM models

`app/models/reminder_settings.py`:

```python
class ReminderSettings(Base):
    __tablename__ = "reminder_settings"
    customer_id = Column(String, ForeignKey("customers.id"), primary_key=True)
    do_not_remind = Column(Boolean, nullable=False, default=False)
    phone = Column(String, nullable=True)                      # Normalised_Phone, digits only
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)
    __table_args__ = (
        CheckConstraint("phone IS NULL OR (length(phone) BETWEEN 8 AND 15 AND substr(phone, 1, 1) <> '0')",
                        name="ck_reminder_settings_phone"),
    )
```

`app/models/reminder.py`:

```python
class Reminder(Base):
    __tablename__ = "reminders"
    id = Column(String, primary_key=True, default=new_id)
    customer_id = Column(String, ForeignKey("customers.id"), nullable=False)
    status = Column(String, nullable=False, default="draft")           # draft | approved | discarded
    language = Column(String, nullable=False)                          # urdu | roman_urdu
    shop_name = Column(String, nullable=True)                          # trimmed
    include_proof_note = Column(Boolean, nullable=False, default=True)
    message_text = Column(Text, nullable=False)
    # snapshot taken at drafting time (never recomputed)
    balance_paisa = Column(BigInteger, nullable=False)
    oldest_unpaid_date = Column(String, nullable=False)                # ISO 8601
    days_overdue = Column(Integer, nullable=False)
    # proof entry reference, pinned at drafting time
    oldest_unpaid_entry_id = Column(String, ForeignKey("entries.id"), nullable=False)
    proof_source = Column(String, nullable=False)                      # copy of Entry.source
    proof_available = Column(Boolean, nullable=False, default=False)
    proof_filename = Column(String, nullable=True)                     # set iff a Proof_Crop existed at drafting
    share_link = Column(Text, nullable=True)                           # set only on approval
    approved_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)
    __table_args__ = (
        CheckConstraint("status IN ('draft','approved','discarded')", name="ck_reminder_status"),
        CheckConstraint("language IN ('urdu','roman_urdu')", name="ck_reminder_language"),
        CheckConstraint("balance_paisa > 0", name="ck_reminder_balance_positive"),
        CheckConstraint("days_overdue >= 0", name="ck_reminder_days_overdue"),
        CheckConstraint("(status = 'approved') = (share_link IS NOT NULL AND approved_at IS NOT NULL)",
                        name="ck_reminder_share_iff_approved"),
        CheckConstraint("(proof_filename IS NOT NULL) = proof_available", name="ck_reminder_proof_consistent"),
        Index("uq_reminder_open_draft", "customer_id", unique=True,
              sqlite_where=text("status = 'draft'"), postgresql_where=text("status = 'draft'")),
        Index("ix_reminders_customer_status", "customer_id", "status"),
        Index("ix_reminders_created_at", "created_at"),
    )
```

Notes:
- `ck_reminder_share_iff_approved` makes "a Share_Link exists exactly for approved Reminders" a database fact (Req 5.10, PBT-RV-6).
- Money is `BigInteger` paisa. No float column exists.
- `oldest_unpaid_entry_id` is a foreign key to `entries`. Entries are soft-deleted, never removed, so the reference stays valid. `proof_source` is a copy of the string so the proof can still be resolved if the entry is later edited.
- The Customer's phone is **not** copied into the Reminder. The Share_Link, which contains it, is stored only after approval.
- Both models are imported in `app/models/__init__.py` so `Base.metadata` sees them (the test fixtures use `Base.metadata.create_all`).

### Alembic migration

`backend/alembic/versions/<rev>_reminders_and_voice.py`, `down_revision = "5f9913f07bfa"` (the page-review head). It is written by hand and reviewed: `upgrade()` calls `op.create_table("reminder_settings", ...)`, `op.create_table("reminders", ...)` and `op.create_index` (including the partial unique index with both `sqlite_where` and `postgresql_where`); `downgrade()` drops the two tables. It touches no existing table. `tests/test_migrations.py` is extended: upgrade from `5f9913f07bfa` with rows in `customers`, `entries` and `pages` leaves those rows unchanged and adds the two tables, `compare_metadata` reports no drift at head, and downgrade removes only the new tables (Req 7.10).

### Audit action types

| action_type | record_type | actor | before | after |
|---|---|---|---|---|
| `reminder_settings.update` | `reminder_settings` | `shopkeeper` (`system` from merge) | settings snapshot | settings snapshot |
| `reminder.draft` | `reminder` | `shopkeeper` | null | reminder snapshot |
| `reminder.edit` | `reminder` | `shopkeeper` | `{message_text}` | `{message_text}` |
| `reminder.approve` | `reminder` | `shopkeeper` | reminder snapshot (draft) | reminder snapshot (approved) |
| `reminder.discard` | `reminder` | `shopkeeper`, or `system` when caused by Do_Not_Remind | reminder snapshot | reminder snapshot |

Settings snapshot: `{customer_id, do_not_remind, phone}` (the only place a phone is audited, Req 1.14). Reminder snapshot: `{id, customer_id, status, language, shop_name, message_text, balance_paisa, oldest_unpaid_date, days_overdue, oldest_unpaid_entry_id, proof_available, proof_filename, approved_at}`. It leaves out `share_link` because that URL contains the phone. The ledger-core Glossary table of action types gets the five new rows (Req 7.13).

### API endpoints

| Method and path | Success | Errors (in precedence order) |
|---|---|---|
| `PUT /customers/{customer_id}/reminder-settings` | 200 `ReminderSettingsRead` | 404 `CUSTOMER_NOT_FOUND`; 422 `VALIDATION_ERROR`; 422 `INVALID_PHONE`; 500 `INTERNAL_ERROR` |
| `GET /customers/{customer_id}/reminder-settings` | 200 `ReminderSettingsRead` | 404 `CUSTOMER_NOT_FOUND` |
| `GET /reminders/candidates?limit&offset` | 200 `Paginated[CandidateRead]` | 422 `INVALID_PAGINATION` |
| `POST /reminders/drafts` | 201 `ReminderRead` | 422 `VALIDATION_ERROR` (money field), 422 `INVALID_REQUEST`, 422 `INVALID_LANGUAGE`, 404 `CUSTOMER_NOT_FOUND`, 409 `CUSTOMER_DO_NOT_REMIND`, 409 `NO_BALANCE_DUE`, 409 `DRAFT_ALREADY_OPEN` (+`reminder_id`) |
| `GET /reminders?status&customer_id&limit&offset` | 200 `Paginated[ReminderRead]` | 422 `INVALID_STATUS`, 422 `INVALID_PAGINATION` |
| `GET /reminders/{reminder_id}` | 200 `ReminderRead` | 404 `REMINDER_NOT_FOUND` |
| `PATCH /reminders/{reminder_id}` | 200 `ReminderRead` | 404 `REMINDER_NOT_FOUND`, 409 `REMINDER_NOT_DRAFT`, 422 `MESSAGE_TEXT_INVALID` |
| `POST /reminders/{reminder_id}/discard` | 200 `ReminderRead` | 404, 409 `REMINDER_NOT_DRAFT` |
| `POST /reminders/{reminder_id}/approve` | 200 `ReminderRead` (with `delivery`) | 404 `REMINDER_NOT_FOUND`, 409 `REMINDER_NOT_DRAFT`, 404 `CUSTOMER_NOT_FOUND`, 409 `CUSTOMER_DO_NOT_REMIND`, 409 `REMINDER_STALE` (+`balance_paisa`) |
| `GET /reminders/{reminder_id}/proof?download=true\|false` | 200 `image/png` | 404 `REMINDER_NOT_FOUND`, 404 `PROOF_NOT_AVAILABLE` |
| `POST /queries` | 200 `QueryAnswer` | 415 `UNSUPPORTED_MEDIA_TYPE`, 422 `QUERY_TEXT_INVALID`, 422 `INVALID_LANGUAGE`, 404 `CUSTOMER_NOT_FOUND` |

`/reminders/candidates` and `/reminders/drafts` are registered before `/reminders/{reminder_id}` so the fixed paths win. Every error body is `{error_code, message, message_ur?}` plus the pass-through keys. `main.py` adds `reminder_id` and `balance_paisa` to `_PASS_THROUGH_KEYS`; existing endpoints never set them, so their shapes do not change (Req 7.9).

### Request schemas (lenient on purpose)

```python
class ReminderSettingsBody(BaseModel):      # fields typed Any, presence via model_fields_set
    do_not_remind: Any = None
    phone: Any = None

class DraftBody(BaseModel):
    customer_id: Any = None
    language: Any = None
    shop_name: Any = None
    include_proof_note: Any = True          # absent means true

class EditBody(BaseModel):
    message_text: Any = None

class QueryRequest(BaseModel):
    text: Any = None
    answer_language: Any = None
    customer_id: Any = None
```

All use `model_config = ConfigDict(extra="allow")`. `validation.reject_bad_money_fields(body)` returns `VALIDATION_ERROR` when any extra key ending in `_paisa` holds a float, string or boolean (Req 7.2). No endpoint accepts money, so an integer in such a field is ignored. A body that is not a JSON object is rejected by FastAPI with the existing 422 `VALIDATION_ERROR`.

### Response schemas

```python
class ReminderSettingsRead(BaseModel):
    customer_id: str
    do_not_remind: bool
    phone: str | None
    has_phone: bool

class ShareObject(BaseModel):
    share_link: str | None            # wa.me link, approved only
    share_text: str | None            # approved message text, approved only
    proof_url: str | None             # "/reminders/{id}/proof" when a Proof_Crop existed at drafting
    proof_filename: str | None
    proof_content_type: Literal["image/png"] | None

class ReminderRead(BaseModel):
    reminder_id: str
    customer_id: str
    customer_name: str
    status: Literal["draft", "approved", "discarded"]
    language: Literal["urdu", "roman_urdu"]
    direction: Literal["rtl", "ltr"]
    shop_name: str | None
    include_proof_note: bool
    message_text: str
    balance_paisa: int
    oldest_unpaid_date: str
    days_overdue: int
    proof_available: bool
    proof_url: str | None
    proof_filename: str | None
    share_link: str | None
    share: ShareObject
    approved_at: datetime | None
    delivery: Literal["manual_share"] | None      # "manual_share" when approved
    created_at: datetime

class CandidateRead(BaseModel):
    customer_id: str
    customer_name: str
    balance_paisa: int
    oldest_unpaid_date: str
    days_overdue: int
    has_phone: bool
    do_not_remind: bool                           # always false in this list
    proof_available: bool
    last_approved_at: datetime | None
    open_draft_id: str | None
```

`share.share_link` and the top-level `share_link` are the same value. `ReminderRead` is built by one function (`reminder_read(reminder, customer_name)`) used by every endpoint, so the approve response and a later `GET` return identical Share_Objects (Req 5.22).

```python
class IntentRead(BaseModel):
    kind: Literal["customer_balance", "total_outstanding", "top_overdue", "unknown"]
    customer_name: str | None

class QueryAnswer(BaseModel):
    intent: IntentRead
    parser_used: Literal["gemini", "fallback"]
    match_status: Literal["exact", "probable", "ambiguous", "none"] | None
    answer_language: Literal["urdu", "roman_urdu", "english"]
    direction: Literal["rtl", "ltr"]
    answer_text: str
    message_ur: str | None                         # present when answer_language != "urdu"
    candidates: list[MatchCandidate]               # reused from name_matcher, 0 to 5
    customer_id: str | None
    customer_name: str | None
    balance_paisa: int | None
    is_advance: bool | None
    days_overdue: int | None
    oldest_unpaid_date: str | None
    total_outstanding_paisa: int | None
    customer_count: int | None
    items: list[TopOverdueItem]                    # top_overdue only, else []
```

### Frontend share flow (guidance only, not implemented here)

```ts
// After POST /reminders/{id}/approve returned `r` (r.share holds the Share_Object).
async function shareReminder(r: Reminder, apiBase: string) {
  const s = r.share;
  if (s.proof_url) {
    const res = await fetch(apiBase + s.proof_url + "?download=true");
    const blob = await res.blob();                                   // needs CORS expose_headers for the file name
    const file = new File([blob], s.proof_filename!, { type: s.proof_content_type! });
    if (navigator.canShare?.({ files: [file] })) {
      await navigator.share({ text: s.share_text!, files: [file] }); // must be inside the click handler
      return;
    }
    // desktop: offer the PNG as a download so the user can attach it by hand
  }
  window.open(s.share_link!, "_blank");                              // wa.me fallback, text prefilled
}
```

For a smooth mobile flow the client should fetch the PNG when the approve screen opens (ahead of the tap), because some browsers cancel `navigator.share` if the call comes after a long awaited request. The backend never sends anything: the user taps, the user presses send inside WhatsApp.

---

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

PBT applies here. Money formatting, phone normalisation, file-name slugging, share-link encoding, the Fallback_Parser and the Query_Formatter are pure functions over large input spaces. The reminder state machine and the ledger-derived listings are business logic over generated ledgers. The HTTP wiring, headers, migration, CORS and Gemini transport are checked with example and smoke tests (see Testing Strategy).

### Reflection and consolidation

The prework found many testable criteria. They were merged so each property gives unique value:

- 3.7, 3.8, 3.9, 3.15, 6.4, 6.6, 6.7 and 6.13 all describe "what goes into the drafted message". They form one property (Property 1) with the Rupee_Text round trip, which the requirements name PBT-RV-1.
- 5.11, 5.12 and 5.22 all say "the link decodes to the approved text". They form Property 3.
- 1.4 and 1.5 (phone stored normalised, invalid phone rejected) are both answered by the normalisation function contract in Property 4.
- 1.8, 3.18, 5.6, 5.7, 5.10, 5.16 and 7.3 are all invariants of the Reminder state machine under arbitrary request sequences. They form Property 6 instead of seven separate tests.
- 2.2 to 2.5 form Property 5. 2.6 and 4.1 to 4.3 share the "proof exists exactly when" predicate and form Property 7.
- 8.1 to 8.5 and 8.10 are one round-trip property with noise and spelling variants (Property 9). 8.7 and 8.9 are Property 10.
- 8.14 to 8.16, 9.22 and 9.23 are all "any Gemini outcome gives HTTP 200 and a safe Intent" (Property 12).
- 9.6 to 9.9 form Property 13. 9.7, 9.17 and 9.18 are Property 11.

The numbering below follows the requirement IDs: Properties 1 to 8 are PBT-RV-1 to PBT-RV-8, and Properties 9 to 13 are PBT-QV-1 to PBT-QV-5. Property 14 is PBT-RV-9, appended at the end so earlier numbers stay stable.

### Property 1: Drafted messages carry the exact amount, date and name (PBT-RV-1)

*For any* integer `amount_paisa` from 0 to 99,999,999,999, `parse_rupees(format_rupees(amount_paisa))` SHALL equal `amount_paisa`. *For any* positive Balance, valid ISO date, Customer name of 1 to 100 characters and Reminder_Language, the drafted message SHALL contain `format_rupees(balance)`, the Display_Date of the oldest unpaid date, and the Customer name character for character; every digit of the amount and the Display_Date SHALL be ASCII; and `parse_display_date` of that Display_Date SHALL return the same date (a round trip for both Reminder_Languages).

**Validates: Requirements 3.7, 3.8, 3.9, 3.15, 6.4, 6.5, 6.6, 6.7**

### Property 2: Drafted messages contain no tone-denylist entry (PBT-RV-2)

*For any* Customer name of 1 to 100 characters, Balance, date, `shop_name` of 1 to 100 characters, proof flag and Reminder_Language, the drafted message with its inserted values removed SHALL contain no entry of the Tone_Denylist of that language, and *for every* entry of the Tone_Denylist, neither Message_Template SHALL contain it.

**Validates: Requirements 3.12, 6.1**

### Property 3: Share_Link round trip (PBT-RV-3)

*For any* message text of 1 to 1,000 characters (including Urdu script, emoji, `&`, `=`, `#`, `+`, `%` and newlines) and *for any* valid Normalised_Phone or no phone, decoding the `text` query parameter of the Share_Link SHALL return the original text exactly, and the path of the Share_Link SHALL contain only the Normalised_Phone digits, or no digits when there is no phone.

**Validates: Requirements 5.11, 5.12, 5.22**

### Property 4: Phone normalisation is idempotent, bounded and digit-set independent (PBT-RV-4)

*For any* string, applying `normalise_phone` to its own valid result SHALL return the same result; *for any* valid result, it SHALL contain 8 to 15 ASCII digits and not start with `0`; and *for any* input, replacing its ASCII digits with the corresponding Arabic-Indic digits SHALL give the same result. *For any* input that returns `None`, the settings endpoint SHALL answer `INVALID_PHONE` and change nothing.

**Validates: Requirements 1.4, 1.5**

### Property 5: Candidate listing is exactly the owing, reachable customers, in order (PBT-RV-5)

*For any* set of 0 to 20 Customers, 0 to 50 Entries and Reminder_Settings, `GET /reminders/candidates` SHALL return exactly the non-deleted Customers whose Balance is greater than zero and whose Do_Not_Remind is false, ordered by `days_overdue` descending, then name ascending, then identifier ascending, with each `balance_paisa` equal to an independent sum of confirmed, non-deleted Udhaar minus Jama, `has_phone` true exactly when a phone is stored, and `total` equal to the number of such Customers.

**Validates: Requirements 2.2, 2.3, 2.4, 2.5**

### Property 6: Reminder state machine safety (PBT-RV-6)

*For any* sequence of 1 to 30 draft, edit, discard, approve, set-do-not-remind and Balance-changing requests, a Share_Link SHALL exist exactly for Reminders in status `approved`; every approved Reminder SHALL have been approved by one explicit approve request for that Reminder; no Reminder in status `approved` SHALL belong to a Customer who was Do_Not_Remind at approval time; an approved Reminder's text, snapshot and Share_Link SHALL never change afterwards; every Customer SHALL have at most one `draft`; the Reminder requests SHALL create, edit or delete zero Entries; and every Customer's Balance SHALL equal the sum of its confirmed Udhaar minus confirmed Jama.

**Validates: Requirements 1.8, 3.18, 5.6, 5.7, 5.10, 5.13, 5.16, 7.3**

### Property 7: Oldest unpaid entry and proof presence match the ledger (PBT-RV-7)

*For any* set of confirmed Udhaar and Jama Entries (with sources that are `manual`, `page:<id>:row<n>` for existing and missing rows and images, or malformed), the Oldest_Unpaid_Entry selected by the Reminder_Service SHALL have an `entry_date` equal to the `oldest_unpaid_date` of the Ledger_Engine, and a Proof_Crop SHALL be present exactly when that Entry's Source has the `page:` form and the Page_Row and Page_Image exist.

**Validates: Requirements 2.6, 4.1, 4.2, 4.3**

### Property 8: Proof_Filename is always safe (PBT-RV-8)

*For any* Customer name of 0 to 200 Unicode characters (including Urdu script, emoji, `/`, `\`, `..`, quotation marks, NUL and other control characters and whitespace-only strings) and *for any* customer_id, the Proof_Filename SHALL be non-empty, at most 64 characters, match `^reminder-[a-z0-9]+(-[a-z0-9]+)*-proof\.png$`, end with `-proof.png`, and contain no path separator, quotation mark or control character; and a name with no ASCII letters or digits SHALL yield a file name derived from the customer_id, or from the text `customer`.

**Validates: Requirements 4.13, 4.14**

### Property 9: Query_Formatter and Fallback_Parser round trip (PBT-QV-1)

*For any* Intent whose kind is not `unknown` (and whose `customer_name`, when present, is a non-empty Name_Key), parsing the Query_Formatter output in each of `roman_urdu`, `urdu` and `english` SHALL return an Intent equal to the original; and *for any* such output, adding a trailing `?`, `؟` or `.`, leading, trailing or repeated whitespace, upper case, or replacing a vocabulary word with a listed spelling variant (`udhar`, `bakaya`, `kitni`, `he`) SHALL not change the parsed Intent.

**Validates: Requirements 8.1, 8.2, 8.3, 8.4, 8.5, 8.10**

### Property 10: Fallback_Parser is total and never invents a name (PBT-QV-2)

*For any* string of 0 to 1,000 characters (including control characters and the empty string), the Fallback_Parser SHALL return an Intent without raising, SHALL return a `customer_name` only for kind `customer_balance`, and any returned `customer_name` SHALL be a contiguous substring of the Name_Key-normalised input.

**Validates: Requirements 8.6, 8.7, 8.8, 8.9**

### Property 11: Queries are read-only and answer from ledger balances (PBT-QV-3)

*For any* ledger and *any* sequence of 1 to 20 Queries, every Customer's Balance, every Entry, every Reminder and every Reminder_Settings row SHALL be identical before and after the sequence, and each `balance_paisa` in an answer SHALL equal an independent sum of confirmed Udhaar minus confirmed Jama for that Customer.

**Validates: Requirements 9.7, 9.9, 9.17, 9.18**

### Property 12: Any Gemini outcome gives a safe answer (PBT-QV-4)

*For any* outcome of the fake Gemini_Extractor (a valid Intent, an Intent with an invented name, a wrong-shape value, each ReadError kind, a timeout), `POST /queries` SHALL return HTTP 200; the accepted `customer_name` SHALL be a contiguous substring of the normalised Transcript; and `parser_used` SHALL be `fallback` whenever the Gemini output was unusable or an error occurred; and the extractor SHALL be called at most once per request.

**Validates: Requirements 8.14, 8.15, 8.16, 8.18, 9.22, 9.23**

### Property 13: Match status decides whether figures are returned (PBT-QV-5)

*For any* set of 0 to 20 Customers, 0 to 3 Aliases per Customer and *any* written name, a `customer_balance` answer with Match_Status `exact` SHALL carry the figures of exactly one Customer, equal to the response of `GET /balances/{customer_id}`, and with Match_Status `probable`, `ambiguous` or `none` SHALL carry no figures; `candidates` SHALL hold 0 to 5 entries, best first; and no Customer SHALL be created.

**Validates: Requirements 9.6, 9.7, 9.8, 9.9**

### Property 14: Display_Date formatting round trip (PBT-RV-9)

*For any* valid calendar date from year 1000 to 9999 and *for each* Reminder_Language, `parse_display_date(format_display_date(d, language), language)` SHALL equal `d`; the text SHALL have a day without a leading zero, a four-digit year and only ASCII digits; the month name SHALL come from the fixed table of that language; and the result SHALL not change when the process locale changes.

**Validates: Requirements 6.6, 6.13**

---

## Error Handling

Errors use the existing shape `{error_code, message, message_ur?}` through `page_error(...)`. New codes are added to `ErrorCode` and `CATALOG` in `services/messages.py` with English and Urdu texts (the Urdu texts are DRAFT, pending review by Shehar Bano, like the rest of the catalog). A test fails if any code defined by this spec lacks a non-empty Urdu text (Req 11.18). Codes that already exist (`CUSTOMER_NOT_FOUND`, `VALIDATION_ERROR`, `INVALID_PAGINATION`, `INTERNAL_ERROR`) are reused.

| Code | HTTP | When | English message | Urdu message (DRAFT) |
|---|---|---|---|---|
| `INVALID_PHONE` | 422 | `phone` is not null and does not normalise | The phone number is not valid | فون نمبر درست نہیں ہے |
| `CUSTOMER_DO_NOT_REMIND` | 409 | draft or approve for a Do_Not_Remind Customer | This customer is marked do not remind | اس گاہک کو یاد دہانی نہ بھیجنے کا نشان لگا ہوا ہے |
| `NO_BALANCE_DUE` | 409 | draft when Balance ≤ 0 | This customer has nothing due | اس گاہک کے ذمے کوئی رقم باقی نہیں ہے |
| `DRAFT_ALREADY_OPEN` | 409 | draft when an Open_Draft exists (body has `reminder_id`) | A draft for this customer is already open | اس گاہک کا مسودہ پہلے سے کھلا ہوا ہے |
| `INVALID_LANGUAGE` | 422 | `language` / `answer_language` not allowed | The language is not supported | زبان درست نہیں ہے |
| `INVALID_REQUEST` | 422 | draft body fields invalid or missing | The request is not valid | درخواست درست نہیں ہے |
| `INVALID_STATUS` | 422 | `GET /reminders?status=` not a Reminder_Status | Status must be draft, approved or discarded | حالت draft، approved یا discarded میں سے ہونی چاہیے |
| `REMINDER_NOT_FOUND` | 404 | unknown `reminder_id` | Reminder not found | یاد دہانی نہیں ملی |
| `REMINDER_NOT_DRAFT` | 409 | patch, discard or approve on a non-draft | Only a draft can be changed | صرف مسودے میں تبدیلی ہو سکتی ہے |
| `REMINDER_STALE` | 409 | approve when Balance or oldest date changed (body has `balance_paisa`) | The balance changed after this draft was made. Discard it and make a new draft | یہ مسودہ بننے کے بعد حساب بدل گیا ہے۔ اسے رد کر کے نیا مسودہ بنائیں |
| `MESSAGE_TEXT_INVALID` | 422 | edit text empty, over 1,000 characters, not a string, or not UTF-8 encodable | The message must be 1 to 1,000 characters | پیغام 1 سے 1,000 حروف کا ہونا چاہیے |
| `PROOF_NOT_AVAILABLE` | 404 | proof endpoint when source, row, page or image is missing or unreadable | No proof image is available for this reminder | اس یاد دہانی کے لیے ثبوت کی تصویر موجود نہیں ہے |
| `QUERY_TEXT_INVALID` | 422 | `text` missing, not a string, empty or over 500 characters after strip | The question must be 1 to 500 characters | سوال 1 سے 500 حروف کا ہونا چاہیے |
| `UNSUPPORTED_MEDIA_TYPE` | 415 | audio content type anywhere, or non-JSON `POST /queries` | Send the question as JSON text, not audio | سوال متن کی صورت میں بھیجیں، آڈیو نہیں |
| `CUSTOMER_NOT_FOUND` | 404 | unknown or deleted Customer (settings, draft, approve, query `customer_id`) | existing text | existing text |
| `VALIDATION_ERROR` | 422 | `do_not_remind` missing or not boolean; a `*_paisa` body field that is a float, string or boolean | existing text | existing text |
| `INVALID_PAGINATION` | 422 | bad `limit` or `offset` | existing text | existing text |
| `INTERNAL_ERROR` | 500 | audit or database write fails, template missing | Internal server error (settings: "The settings were not saved") | existing text |

Failure handling rules:

- **Atomicity.** Every write path is one transaction: change, discards and Audit_Records commit together. Any `SQLAlchemyError` triggers `db.rollback()`; the error is re-raised as `app_error(500, "INTERNAL_ERROR", ...) from None` after logging only the exception class name. The SQLAlchemy message (which can include bound parameters such as names or phones) never reaches a log line or a response (Req 7.5, 7.7, 7.11).
- **Gemini failures are not errors for the shopkeeper.** Any exception from the extractor, a timeout, or unusable output leads to the Fallback_Parser and HTTP 200 (Req 8.16, 9.22, 9.23). Nothing is retried. Only a class name may be logged.
- **Concurrent drafts and approvals.** The partial unique index and the conditional `UPDATE ... WHERE status = 'draft'` turn races into `DRAFT_ALREADY_OPEN` and `REMINDER_NOT_DRAFT` instead of duplicate rows.
- **Unreadable proof.** A stored image that cannot be decoded gives `PROOF_NOT_AVAILABLE`. The endpoint never falls back to another Entry's crop.
- **Audio.** `MediaTypeGuardMiddleware` answers 415 before any body byte is read. Nothing is stored or forwarded.
- **No stack traces.** The existing `unhandled_exception_handler` returns the generic `INTERNAL_ERROR` body. The reminder and query code adds no logging of values.
- **Template problems.** A missing template or an empty name raises `TemplateError`, which becomes `INTERNAL_ERROR` before anything is inserted, so no partial Reminder exists (Req 6.11).

---

## Testing Strategy

PBT applies to the pure logic and the generated-ledger behaviour (see Correctness Properties). HTTP details, headers, migration, CORS, Gemini transport and static rules use example and smoke tests. The two approaches are complementary: properties find the odd inputs, examples pin the exact contract.

### Delivery rule

Every test named here is **required**. The tasks phase SHALL NOT mark any test sub-task with `*`, and the task executor SHALL implement all of them. A feature task is done only when its tests are written and pass (Req 11.23).

### How to run

From the repository root, with the backend virtualenv:

```bash
backend/.venv/bin/python -m pytest backend -q
```

The tests are offline and deterministic. They write images only under pytest `tmp_path` (the `app_settings` fixture already points `PAGE_IMAGE_DIR` there).

### Tooling and conventions

- `pytest` and `hypothesis` (already pinned in `requirements.txt`). No homemade property testing.
- The `ghost-khata` Hypothesis profile in `tests/conftest.py` sets `max_examples=500` and `deadline=None`; it satisfies the "at least 100 examples" rule. Tests do not hard-code `max_examples`.
- Each property is **one** `@given` test with a comment tag: **Feature: reminders-and-voice, Property N: <title>** (and the requirement ID such as PBT-RV-1).
- DB-backed properties use `tests/helpers/env.make_env()` (fresh in-memory engine per example) and a TestClient with `get_db` overridden. Pure properties need no database.
- The autouse `network_guard` fixture and `scrub_environment` (which removes `GEMINI_API_KEY`) already apply to every test. `_SCRUBBED_ENV` gains the four new variable names and `CORS_ALLOW_ORIGINS` is set at the top of `conftest.py`.

### New test helpers

| File | Content |
|---|---|
| `tests/helpers/extractors.py` | `FakeExtractor(outcome, release=None)` returns an `Intent`, any object, or raises the given exception; it counts calls and records the transcript it received; an optional `threading.Event` lets a timeout test block without sleeping. `FakeExtractorProvider(extractor_or_none)` records how many times it was asked. |
| `tests/helpers/ledger.py` | `build_ledger(session, spec)` creates Customers, Aliases, Entries (confirmed, proposed, deleted) and Reminder_Settings from a Hypothesis-drawn spec, plus `independent_balance(entries)` (the oracle: confirmed, non-deleted Udhaar minus Jama). |
| `tests/helpers/pages.py` | `make_page_with_row(session, store, fmt)` stores a PNG, JPEG or WebP and a confirmed Page_Row so an Entry can have source `page:<id>:row<n>`. |
| `tests/strategies_reminders.py` | `customer_names()`, `shop_names()`, `iso_dates()`, `paisa()`, `phones()` (valid and invalid, mixed digit sets), `message_texts()` (Urdu, emoji, URL-reserved characters, newlines), `intents()`, `noisy_variants(text)`, `ledger_specs()`, `reminder_ops()` (a sequence of operations), `extractor_outcomes()`. |
| `tests/conftest.py` (edit) | `reminder_client` fixture: `app_client` plus overrides for `deps.get_today` (fixed date) and `deps.get_extractor_provider` (a `FakeExtractorProvider`, `None` by default). |

### One test per correctness property

| Property | File | Notes |
|---|---|---|
| 1 PBT-RV-1 | `tests/test_pbt_rv_01_rupee_and_message.py` | pure; calls `build_message` for both languages; checks the Display_Date and its round trip |
| 2 PBT-RV-2 | `tests/test_pbt_rv_02_tone.py` | removes `RenderedMessage.inserted` values before `denylist_hits`; also asserts both templates are denylist-free |
| 3 PBT-RV-3 | `tests/test_pbt_rv_03_share_link.py` | `urlsplit` + `parse_qs`; asserts path digits |
| 4 PBT-RV-4 | `tests/test_pbt_rv_04_phone.py` | pure, plus one API assertion for the `INVALID_PHONE` branch |
| 5 PBT-RV-5 | `tests/test_pbt_rv_05_candidates.py` | DB-backed, independent oracle |
| 6 PBT-RV-6 | `tests/test_pbt_rv_06_state_machine.py` | DB-backed, ops include set-do-not-remind and add/delete entry; asserts after every step |
| 7 PBT-RV-7 | `tests/test_pbt_rv_07_oldest_and_proof.py` | DB-backed, includes malformed sources |
| 8 PBT-RV-8 | `tests/test_pbt_rv_08_proof_filename.py` | pure |
| 9 PBT-QV-1 | `tests/test_pbt_qv_01_roundtrip.py` | pure; name alphabet: Latin and Urdu letters, digits, spaces (see Query_Formatter) |
| 10 PBT-QV-2 | `tests/test_pbt_qv_02_parser_total.py` | pure; arbitrary text including control characters |
| 11 PBT-QV-3 | `tests/test_pbt_qv_03_read_only.py` | DB-backed; snapshots all tables before and after |
| 12 PBT-QV-4 | `tests/test_pbt_qv_04_gemini_outcomes.py` | DB-backed; `FakeExtractor` outcomes |
| 13 PBT-QV-5 | `tests/test_pbt_qv_05_match_status.py` | DB-backed; compares to `GET /balances/{id}` |
| 14 PBT-RV-9 | `tests/test_pbt_rv_09_display_date.py` | pure; `dates(min_value=date(1000,1,1), max_value=date(9999,12,31))`, both languages, locale switched with `locale.setlocale` where available |

### Integration scenarios (Req 11.17), each its own test

`tests/test_reminders_integration.py` and `tests/test_queries_integration.py`:

- (a) "Ahmed ka kitna baqi hai?" with no provider (Gemini unavailable): `parser_used == "fallback"`, the Customer's Balance in the answer.
- (b) The same question through a `FakeExtractor` returning the matching Intent: `parser_used == "gemini"`.
- (c) Page-sourced debt: draft, edit, approve returns `approved`, a `wa.me` Share_Link and a non-null `proof_url`.
- (d) Manual-only debt: the draft has `proof_available == false`, `proof_url == null`, and no proof sentence.
- (e) A Do_Not_Remind Customer: draft gives `CUSTOMER_DO_NOT_REMIND`. A draft made earlier and then followed by setting Do_Not_Remind is discarded (status `discarded`, audit actor `system`), so approving it gives `REMINDER_NOT_DRAFT`. The approve check for `CUSTOMER_DO_NOT_REMIND` is exercised directly by inserting a `draft` row for a flagged Customer. No Reminder ends in `approved`.
- (f) Stale Balance: after drafting, confirm another Udhaar; approve returns `REMINDER_STALE` with the new `balance_paisa`; the Reminder is still `draft` with no link.
- (g) `Content-Type: audio/webm` on `POST /queries`: HTTP 415, `UNSUPPORTED_MEDIA_TYPE`, no stored data.

### Required example, smoke and static tests

- **Proof image test** (Req 11.19, `tests/test_proof_endpoint.py`): parametrised over PNG, JPEG and WebP stored pages. Asserts status 200, `Content-Type: image/png`, `Cache-Control: private, no-store`, body starts with `89 50 4E 47 0D 0A 1A 0A` and decodes with Pillow, inline `Content-Disposition` containing `filename="<Proof_Filename>"`, and with `download=true` an `attachment` header containing both `filename="..."` and `filename*=UTF-8''`, with identical bytes in both calls. Also: `PROOF_NOT_AVAILABLE` for manual source, missing row, missing image and undecodable image; proof unchanged after a later Entry changes the current oldest debt; file name unchanged after a Customer rename.
- **Share-object test** (Req 11.21, `tests/test_share_object.py`): draft and discarded Reminders have null `share_link` and `share_text` and proof fields set exactly when a Proof_Crop exists; after approve, `share_text` equals the approved text, the decoded link equals `share_text`, `proof_url == /reminders/{id}/proof`, `proof_filename` equals the Reminder's, `proof_content_type == "image/png"`, and the approve response equals a later `GET`; without a Proof_Crop all three proof fields are null.
- **CORS test** (Req 11.22, `tests/test_cors_proof.py`): a request with an allowed `Origin` gets `Access-Control-Allow-Origin` for it and `Content-Disposition` in `Access-Control-Expose-Headers`.
- **Template tests** (`tests/test_message_templates.py`): both templates have each placeholder once; block order is greeting, fact, optional proof, ask, closing, optional sign-off; the four variants (V1 to V4) toggle exactly the optional lines; each template is at most 500 characters; examples `Rs. 1,250`, `Rs. 1,250.50`, `Rs. 0.05`; isolates wrap a Latin name in Urdu text and an Urdu name in Roman text, and wrap the amount and Display_Date in Urdu text; Display_Date examples `3 October 2026`, `3 اکتوبر 2026`, `15 January 2026`, no ISO date appears in the message text; the rendered worked examples in this document are reproduced byte for byte (so the document and the code cannot drift).
- **Settings tests** (`tests/test_reminder_settings.py`): defaults, PUT then GET, `null` clears, absent `phone` keeps it, invalid phone and non-boolean flag leave data and Audit_Records unchanged, no-op update writes nothing, one audit per change, rollback when the audit write fails (monkeypatched `write_audit`), merge carries the flag and discards the target's drafts.
- **Draft, edit, approve examples** (`tests/test_reminder_flow.py`): error precedence tables for draft (22, 2, 3, 4, 5, 6) and approve (404, NOT_DRAFT, CUSTOMER_NOT_FOUND, DNR, STALE), whitespace handling of `shop_name`, exact storage of edited text, audit counts, discard, list filters and ordering.
- **Query tests**: grammar table test over every phrase listed in Req 8.1 to 8.3 (including `Ahmed ka kitna baqi hai?`, `udhar`, `bakaya`, Urdu-script phrases); `GeminiExtractor` unit tests with a fake client (only transcript and instruction are sent, JSON schema requested, exactly one call, shape and type rules, key redaction, model resolution `GEMINI_QUERY_MODEL` then `resolve_model`); language choice; each answer kind including zero balance, advance, `unknown` with exactly three examples, and payment statements giving `unknown`; `customer_id` shortcut and `CUSTOMER_NOT_FOUND`; 1,000-Customer timing test with a generous bound and no Gemini call; middleware 415 for audio and for non-JSON `POST /queries`.
- **Static checks** (`tests/test_reminders_static_checks.py`, Req 11.18): an AST scan of `app/reminders/` and `app/queries/` fails on any import of `httpx`, `requests`, `urllib.request`, `http.client`, `aiohttp`, `socket` or `google` (the only allowed bridge is `queries/gemini_extractor.py` importing from `ghost_reader`); a scan of all route paths fails if any path contains `approve-all`, `bulk`, `send` or accepts an audio upload; a test that every new `ErrorCode` has a non-empty Urdu text; `.env.example` lists `DEFAULT_COUNTRY_CODE`, `QUERY_USE_GEMINI`, `QUERY_GEMINI_TIMEOUT_SECONDS`, `GEMINI_QUERY_MODEL`, `CORS_ALLOW_ORIGINS` with no values; no new test or source file contains a key-like value.
- **Log hygiene** (`tests/test_reminders_logging.py`): with `caplog` at DEBUG, run draft, approve, settings and query flows (including a forced database error) with distinctive names, phone and transcript; no record contains any of them.
- **Migration test** (`tests/test_migrations.py`, edit): upgrade from `5f9913f07bfa` with seeded rows keeps them; new tables exist; no metadata drift at head; downgrade removes only the new tables.
- **Regression**: the whole existing suite still passes after the `balance.py` refactor, the `main.py` edits and the `ErrorCode` additions (Req 7.9). `test_message_catalog.py` is extended to cover the new codes.

### What is not covered by automated tests

- Real Gemini behaviour for spoken questions (needs a key and the network). A short manual check with five spoken questions is done before release.
- Real WhatsApp behaviour: whether a given phone's WhatsApp accepts the shared text with the image. This is a browser and app feature outside the backend.
- The visual correctness of right-to-left rendering on a phone. The bidi isolates are checked as characters; the on-screen result is part of the review checklist for Shehar Bano.
