# Implementation Plan: reminders-and-voice

## Overview

Build reminders-and-voice bottom-up in Python (FastAPI, SQLAlchemy 2.x, pytest, Hypothesis). The order is: config, env examples, error codes and the shared `fifo_summary` balance refactor; models and the Alembic migration; the pure helpers (phone, Rupee_Text, Display_Date, slug, bidi, templates, denylist, builder, share) with their property tests; test helpers, the repository, proof resolution, CORS and the PNG proof endpoint; the settings service and router with the merge hook; the candidate list; the reminder service and router (draft, edit, discard, approve, get, list); the media-type guard middleware; the query side (grammar, Fallback_Parser, formatter, Gemini extractor, acceptance, runner, language, answer wording, answer builder, service, router) with its property tests; the integration scenarios; the Message_Catalog and static-check tests; the ledger-core glossary and README updates; and a final full-suite checkpoint. Each task builds on the previous ones and ends with its code wired in; nothing is left orphaned.

Test commands (never watch mode, never `/tmp`), always from the repository root:

- Whole backend suite: `backend/.venv/bin/python -m pytest backend -q`
- Targeted run: `backend/.venv/bin/python -m pytest backend/tests/<file> -q`
- No test touches the network or a real `GEMINI_API_KEY`: the Gemini side is a `FakeExtractor` or a fake client, and the autouse socket guard in `backend/tests/conftest.py` fails any connection.

## Tasks

- [x] 1. Config, env examples, error codes and the shared FIFO summary
  - [x] 1.1 Add the four Settings fields and the two dependency seams
    - In `backend/app/config.py` add to the frozen `Settings` dataclass, at the end and with defaults so `tests/helpers/builders.make_settings` keeps working: `default_country_code` (`DEFAULT_COUNTRY_CODE`, default `"92"`, digits only, 1 to 3 digits, not starting with `0`, otherwise log one warning naming the variable only and use `92`), `query_use_gemini` (`QUERY_USE_GEMINI`, default true, `false`/`0`/`no`/`off` turn it off, same parser as `PAGE_REVIEW_RECOVER_ON_STARTUP`), `query_gemini_timeout_seconds` (`QUERY_GEMINI_TIMEOUT_SECONDS`, default `5.0`, finite and > 0, otherwise default), `gemini_query_model` (`GEMINI_QUERY_MODEL`, blank means `None`)
    - In `backend/app/dependencies.py` add `get_today()` (returns `date.today()`, the same clock as `/balances`), the `ExtractorProvider` type alias, and `get_extractor_provider(settings)` returning a callable that yields `None` when `query_use_gemini` is false or `GEMINI_API_KEY` is unset or blank, and otherwise lazily imports and builds `GeminiExtractor` (the key is read from `os.environ` there and never stored on Settings; the Gemini-enabled branch is tested in task 9.14 once the extractor exists)
    - Write `backend/tests/test_config_reminders.py`: defaults, each invalid value falls back to its default, the warning text names the variable and not the value, `make_settings()` still works, `get_today()` returns today, the provider yields `None` for Gemini off, key unset and key blank
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_config_reminders.py backend/tests/test_config.py -q`
    - _Requirements: 8.11, 8.17, 8.21, 8.22, 1.4, 7.12_

  - [x] 1.2 Add env example names, scrub the new variables in tests and set the CORS origin for tests
    - `backend/.env.example` and the root `.env.example`: add `DEFAULT_COUNTRY_CODE`, `QUERY_USE_GEMINI`, `QUERY_GEMINI_TIMEOUT_SECONDS`, `GEMINI_QUERY_MODEL` and `CORS_ALLOW_ORIGINS` as names with empty values and one-line comments, no secret values
    - `backend/tests/conftest.py`: add the four new variable names to `_SCRUBBED_ENV` and set `os.environ["CORS_ALLOW_ORIGINS"] = "http://localhost:3000"` at the top next to `DATABASE_URL`, before any app module is imported
    - Extend `backend/tests/test_repo_files.py`: the five names are listed in both `.env.example` files with no value after `=`, and no line looks like a key
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_repo_files.py backend/tests/test_offline_guard.py -q`
    - _Requirements: 7.12, 4.16, 11.3_

  - [x] 1.3 Add the new error codes with their texts and the pass-through body keys
    - In `backend/app/services/messages.py` add to `ErrorCode` and `CATALOG` every new code of the design's Error Handling table, each with its English text and its draft Urdu text copied from that table: `INVALID_PHONE`, `CUSTOMER_DO_NOT_REMIND`, `NO_BALANCE_DUE`, `DRAFT_ALREADY_OPEN`, `INVALID_LANGUAGE`, `INVALID_REQUEST`, `INVALID_STATUS`, `REMINDER_NOT_FOUND`, `REMINDER_NOT_DRAFT`, `REMINDER_STALE`, `MESSAGE_TEXT_INVALID`, `PROOF_NOT_AVAILABLE`, `QUERY_TEXT_INVALID`, `UNSUPPORTED_MEDIA_TYPE`; reuse the existing `CUSTOMER_NOT_FOUND`, `VALIDATION_ERROR`, `INVALID_PAGINATION`, `INTERNAL_ERROR`; keep the comment that Urdu texts are a draft pending native review by Shehar Bano
    - In `backend/app/main.py` add `reminder_id` and `balance_paisa` to `_PASS_THROUGH_KEYS` (existing endpoints never set them, so their bodies are unchanged)
    - Run the existing `backend/tests/test_message_catalog.py`, `backend/tests/test_error_responses.py` and `backend/tests/test_errors_extension.py`; they must still pass unchanged (the spec-specific catalog test is task 11.1)
    - _Requirements: 6.10, 7.9, 7.11, 3.6, 5.8_

  - [x] 1.4 Refactor `balance.py` onto a pure `fifo_summary` and add `bulk_balance_views`
    - FIRST run `backend/.venv/bin/python -m pytest backend -q` and note the pass count as the "before" count
    - In `backend/app/services/balance.py` add the frozen `FifoSummary(balance_paisa, oldest_unpaid)`, the pure `fifo_summary(entries)` (same sort key as today: entry date ascending, amount descending, notes ascending with nulls last, source ascending), `record_from_summary(...)`, the frozen `BalanceView(customer, summary, record)` and `bulk_balance_views(db, today)` (one query for non-deleted Customers, one for their confirmed non-deleted Entries)
    - Rewrite `compute_balance_and_overdue` to call `fifo_summary` and `record_from_summary`; signature and results stay identical
    - Write `backend/tests/test_balance_fifo_summary.py`: `fifo_summary` equals `compute_balance_and_overdue` field by field on fixed ledgers (no entries, only Jama, fully paid, partly paid, ties on date), `oldest_unpaid` is `None` when the balance is zero or negative, `bulk_balance_views` equals per-customer `compute_balance_and_overdue` for 30 customers and uses a constant number of queries (count with an SQLAlchemy event listener)
    - Run the full backend suite again; every existing test (`test_balances.py`, `test_pbt_balances.py`, `test_pbt_fifo_order.py`, `test_pbt_balance_sum.py`, `test_pbt_pr_11_balances.py`) must still pass and the count must be "before" plus the new tests
    - _Requirements: 2.2, 4.1, 7.3, 7.9, 9.17, 9.24_

- [x] 2. Models and migration
  - [x] 2.1 Add the ReminderSettings and Reminder ORM models
    - Create `backend/app/models/reminder_settings.py` and `backend/app/models/reminder.py` exactly as in the design's Data Models section (BigInteger paisa, no float column, the `ck_reminder_share_iff_approved`, `ck_reminder_proof_consistent`, status, language, balance and days-overdue checks, the phone check, the partial unique index `uq_reminder_open_draft` with both `sqlite_where` and `postgresql_where`, the two other indexes) and import both in `backend/app/models/__init__.py`
    - Write `backend/tests/test_reminder_models.py`: defaults, each CHECK rejects a violating row (share link on a draft, approved without a link, proof filename without `proof_available`, zero balance, bad phone, bad status or language), a second `draft` for one Customer fails but a second `approved` or `discarded` does not, the Reminder row holds no phone column
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_reminder_models.py -q`; note that the migration drift test passes again only after task 2.2
    - _Requirements: 3.6, 3.10, 5.10, 7.1, 7.10_

  - [x] 2.2 Write the Alembic migration and extend the migration tests
    - Create `backend/alembic/versions/<rev>_reminders_and_voice.py` by hand with `down_revision = "5f9913f07bfa"`: `upgrade()` calls `op.create_table` for `reminder_settings` and `reminders` and `op.create_index` (including the partial unique index with `sqlite_where` and `postgresql_where`); `downgrade()` drops only the two tables; no existing table is touched
    - Extend `backend/tests/test_migrations.py`: upgrade from `5f9913f07bfa` with seeded rows in `customers`, `entries` and `pages` leaves those rows unchanged and adds the two tables, `compare_metadata` reports no drift at head, downgrade removes only the new tables
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_migrations.py backend/tests/test_reminder_models.py -q`
    - _Requirements: 7.10_

- [x] 3. Pure helpers with their property tests
  - [x] 3.1 Create the reminders package, the shared type and the pure Hypothesis strategies
    - Create `backend/app/reminders/__init__.py` defining `ReminderLanguage = Literal["urdu", "roman_urdu"]`
    - Create `backend/tests/strategies_reminders.py` with the pure strategies: `customer_names()` (1 to 100 characters: Latin, Urdu script, emoji, quotes, path separators), `shop_names()`, `iso_dates()`, `paisa()` (0 to 99,999,999,999), `phones()` (valid and invalid, ASCII and Arabic-Indic digits, separators), `message_texts()` (1 to 1,000 characters: Urdu, emoji, `&`, `=`, `#`, `+`, `%`, newlines, no lone surrogates); later tasks append their own strategies in their own waves
    - Add `backend/tests/test_strategies_reminders.py`: each strategy respects its documented bounds
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_strategies_reminders.py -q`
    - _Requirements: 11.5, 11.7, 11.8_

  - [x] 3.2 Implement `reminders/phone.py` (`normalise_phone`)
    - Create `backend/app/reminders/phone.py` with the seven-step algorithm of the design (ASCII digits via `name_matcher.normalise_digits`, remove whitespace, `-`, `(`, `)`, one leading `+`, reject non-digits, strip `00`, replace a single leading `0` with the default country code, accept 8 to 15 digits not starting with `0`, otherwise `None`)
    - Write `backend/tests/test_phone.py`: `0300 1234567` gives `923001234567`, `+92 300 1234567`, `0092-300-1234567`, `(0300) 123 4567`, Arabic-Indic and Extended Arabic-Indic digits, a `+` in the middle gives `None`, letters give `None`, 7 and 16 digits give `None`, empty string gives `None`, custom country code
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_phone.py -q`
    - _Requirements: 1.4, 1.5_

  - [x] 3.3 Write property test for phone normalisation
    - **Property 4: Phone normalisation is idempotent, bounded and digit-set independent (PBT-RV-4)**
    - Create `backend/tests/test_pbt_rv_04_phone.py` (pure part): for any string, `normalise_phone` of a valid result returns the same result; a valid result has 8 to 15 ASCII digits and does not start with `0`; replacing ASCII digits with Arabic-Indic digits in the input gives the same result
    - Tag: `# Feature: reminders-and-voice, Property 4: Phone normalisation is idempotent, bounded and digit-set independent` (PBT-RV-4); the API assertion for the `INVALID_PHONE` branch is added in task 5.5
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_pbt_rv_04_phone.py -q`
    - **Validates: Requirements 1.4, 1.5, 11.8**

  - [x] 3.4 Implement `reminders/rupee_text.py`
    - Create `backend/app/reminders/rupee_text.py` with `format_rupees` (integer `divmod`, comma grouping by integer format spec, no float, `Decimal` or `round`; negative input raises `ValueError`) and `parse_rupees` (strict regex, raises `ValueError` otherwise)
    - Write `backend/tests/test_rupee_text.py`: `125000` gives `Rs. 1,250`, `125050` gives `Rs. 1,250.50`, `5` gives `Rs. 0.05`, `0` gives `Rs. 0`, `99999999999` round trips, negative raises, malformed text raises, a source scan shows no `float(`, `Decimal` or `round(` in the module
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_rupee_text.py -q`
    - _Requirements: 6.4, 6.5, 7.1_

  - [x] 3.5 Implement `reminders/display_date.py`
    - Create `backend/app/reminders/display_date.py` with `MONTHS_EN`, `MONTHS_UR`, `format_display_date(d, language)` (integer day without padding, four-digit year, ASCII digits, no `strftime`, no `locale`) and `parse_display_date(text, language)` (raises `ValueError` otherwise)
    - Write `backend/tests/test_display_date.py`: `2026-10-03` gives `3 October 2026` and `3 اکتوبر 2026`, `2026-01-15` gives `15 January 2026` and `15 جنوری 2026`, all twelve Urdu month names match the requirement text in order, year 1000 is written `1000`, no ISO date or Urdu numeral appears
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_display_date.py -q`
    - _Requirements: 6.6, 6.13, 3.8_

  - [x] 3.6 Write property test for Display_Date formatting
    - **Property 14: Display_Date formatting round trip (PBT-RV-9)**
    - Create `backend/tests/test_pbt_rv_09_display_date.py`: for any date from 1000-01-01 to 9999-12-31 and each language, `parse_display_date(format_display_date(d, language), language) == d`; the day has no leading zero, the year has four digits, only ASCII digits appear, the month name is in the fixed table, and the result is unchanged when `locale.setlocale` switches to another available locale (skip the locale switch only if no other locale is installed)
    - Tag: `# Feature: reminders-and-voice, Property 14: Display_Date formatting round trip` (PBT-RV-9)
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_pbt_rv_09_display_date.py -q`
    - **Validates: Requirements 6.6, 6.13, 11.24**

  - [x] 3.7 Implement `reminders/slug.py` (Customer_Slug, Proof_Filename, Content-Disposition)
    - Create `backend/app/reminders/slug.py` with `customer_slug`, `proof_filename` and `content_disposition` exactly as in the design (NFKD, ASCII only, `[^a-z0-9]+` to `-`, trim, at most 40 characters, fall back to the slug of the customer_id and then to `customer`)
    - Write `backend/tests/test_slug.py`: `Ahmed Ali` gives `reminder-ahmed-ali-proof.png`, an Urdu-script name falls back to the customer_id slug, an emoji-only name with an empty id gives `reminder-customer-proof.png`, a 200-character name gives at most 64 characters, `inline` form and `attachment` form (with `filename*=UTF-8''...`) strings
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_slug.py -q`
    - _Requirements: 4.5, 4.12, 4.13, 4.14_

  - [x] 3.8 Write property test for Proof_Filename safety
    - **Property 8: Proof_Filename is always safe (PBT-RV-8)**
    - Create `backend/tests/test_pbt_rv_08_proof_filename.py`: for any name of 0 to 200 Unicode characters (Urdu, emoji, `/`, `\`, `..`, quotes, NUL and control characters, whitespace-only) and any customer_id, the file name is non-empty, at most 64 characters, matches `^reminder-[a-z0-9]+(-[a-z0-9]+)*-proof\.png$`, ends with `-proof.png`, has no path separator, quotation mark or control character; a name with no ASCII letters or digits yields a name derived from the customer_id or from `customer`
    - Tag: `# Feature: reminders-and-voice, Property 8: Proof_Filename is always safe` (PBT-RV-8)
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_pbt_rv_08_proof_filename.py -q`
    - **Validates: Requirements 4.13, 4.14, 11.20**

  - [x] 3.9 Implement `reminders/bidi.py`
    - Create `backend/app/reminders/bidi.py` with `FSI`, `PDI`, `has_direction(text, rtl=...)` (bidi class R/AL or L via `unicodedata.bidirectional`), `isolate_if_opposite(value, language)` and `isolate_always(value)`; the wrapped value is never changed
    - Write `backend/tests/test_bidi.py`: a Latin name in `urdu` is wrapped, an Urdu name in `roman_urdu` is wrapped, an Urdu name in `urdu` and a Latin name in `roman_urdu` are not wrapped, digits-only values are not wrapped by `isolate_if_opposite`, `isolate_always` always wraps, stripping the isolates gives back the original value
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_bidi.py -q`
    - _Requirements: 6.7, 6.8, 6.14_

  - [x] 3.10 Implement `reminders/message_templates.py` (all wording, approved)
    - Create `backend/app/reminders/message_templates.py` holding every approved sentence of the `urdu` and `roman_urdu` templates (greeting, fact, optional proof note, ask, closing, optional sign-off) as separate parts with named placeholders `{customer_name}`, `{amount}`, `{display_date}`, `{shop_name}`; an import-time assertion that each template is at most 500 characters before values are inserted; a `TemplateError` class; templates exist for exactly the two languages
    - Write `backend/tests/test_message_templates.py` (structure part): each placeholder appears once in the right part, the block order is greeting, fact, optional proof, ask, closing, optional sign-off, each template is at most 500 characters, only `urdu` and `roman_urdu` exist, no ISO date pattern in any template
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_message_templates.py -q`
    - _Requirements: 3.11, 3.12, 6.1, 6.12_

  - [x] 3.11 Implement `reminders/tone_denylist.py`
    - Create `backend/app/reminders/tone_denylist.py` with `TONE_DENYLIST` (all entries of categories A to F in the design, per language) and `denylist_hits(text, language)` (compares `name_key` of both sides and whole-token phrase match, so `fir` does not hit `first`)
    - Write `backend/tests/test_tone_denylist.py`: every entry is detected in a sentence containing it (case and diacritics varied), `first` and `Firoz` do not hit `fir`, neither Message_Template contains any entry of its language, each category has at least one entry in both languages
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_tone_denylist.py -q`
    - _Requirements: 3.12, 6.1_

  - [x] 3.12 Implement `reminders/message_builder.py` (`build_message`)
    - Create `backend/app/reminders/message_builder.py` with the frozen `RenderedMessage(text, inserted)` and `build_message(...)`: blocks joined by a blank line, the order greeting, fact, optional proof sentence, ask, closing, optional shop line (the order lives here, not in the wording module); name and shop name inserted unchanged and wrapped with `isolate_if_opposite`; the amount from `format_rupees` and the date from `format_display_date(date.fromisoformat(...))`, both wrapped with `isolate_always` in `urdu`; `TemplateError` for a missing template or an empty name or shop name, so no partial message is ever returned; `inserted` lists every inserted value as it appears in the text
    - Extend `backend/tests/test_message_templates.py` (rendering part): the four variants V1 to V4 toggle exactly the optional lines, the two rendered worked examples of the design are reproduced byte for byte in both languages (with isolates), no ISO date appears in the text, the amount is `Rs. 1,250` and the date `3 October 2026` or `3 اکتوبر 2026`, a Latin name in Urdu text and an Urdu name in Roman text are wrapped and unchanged, the phone number, notes and page id never appear, an empty name raises `TemplateError`, a 100-character name and shop name are not truncated
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_message_templates.py -q`
    - _Requirements: 3.7, 3.8, 3.9, 3.11, 3.13, 3.14, 3.15, 6.2, 6.7, 6.8, 6.9, 6.11, 6.12, 6.14_

  - [x] 3.13 Write property test for the drafted message content
    - **Property 1: Drafted messages carry the exact amount, date and name (PBT-RV-1)**
    - Create `backend/tests/test_pbt_rv_01_rupee_and_message.py`: for any `amount_paisa` from 0 to 99,999,999,999, `parse_rupees(format_rupees(x)) == x`; for any positive Balance, ISO date, name of 1 to 100 characters and language, `build_message` text contains `format_rupees(balance)`, the Display_Date and the name character for character, every digit of the amount and date is ASCII, and `parse_display_date` of the Display_Date returns the same date
    - Tag: `# Feature: reminders-and-voice, Property 1: Drafted messages carry the exact amount, date and name` (PBT-RV-1)
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_pbt_rv_01_rupee_and_message.py -q`
    - **Validates: Requirements 3.7, 3.8, 3.9, 3.15, 6.4, 6.5, 6.6, 6.7, 11.5**

  - [x] 3.14 Write property test for the tone denylist
    - **Property 2: Drafted messages contain no tone-denylist entry (PBT-RV-2)**
    - Create `backend/tests/test_pbt_rv_02_tone.py`: for any name, Balance, date, `shop_name`, proof flag and language, the message with every `RenderedMessage.inserted` value removed has no `denylist_hits`; and every Tone_Denylist entry is absent from both Message_Templates (clarification C4: inserted names such as "Police Khan" are ignored)
    - Tag: `# Feature: reminders-and-voice, Property 2: Drafted messages contain no tone-denylist entry` (PBT-RV-2)
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_pbt_rv_02_tone.py -q`
    - **Validates: Requirements 3.12, 6.1, 11.6**

  - [x] 3.15 Implement `reminders/share.py` (Share_Link and Share_Object)
    - Create `backend/app/reminders/share.py` with `build_share_link(text, phone)` (`https://wa.me/<phone or empty>?text=` + `quote(text, safe="")`) and `build_share_object(reminder)` (share link and text only when `approved`; proof fields non-null exactly when `proof_filename` is set; `proof_url` is `/reminders/{id}/proof`; `proof_content_type` is `image/png`)
    - Write `backend/tests/test_share.py`: link with and without a phone, newline becomes `%0A`, `&` `+` `#` `=` `%` are escaped, Urdu letters become UTF-8 percent bytes, draft and discarded Reminders have null link and text, approved ones carry both, proof fields follow `proof_filename`
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_share.py -q`
    - _Requirements: 5.10, 5.11, 5.12, 5.20, 5.21, 5.22_

  - [x] 3.16 Write property test for the Share_Link round trip
    - **Property 3: Share_Link round trip (PBT-RV-3)**
    - Create `backend/tests/test_pbt_rv_03_share_link.py`: for any message text of 1 to 1,000 characters (Urdu, emoji, `&`, `=`, `#`, `+`, `%`, newlines) and any valid Normalised_Phone or no phone, `parse_qs(urlsplit(link).query)["text"][0]` equals the text exactly and the link path contains only the phone digits, or no digits without a phone
    - Tag: `# Feature: reminders-and-voice, Property 3: Share_Link round trip` (PBT-RV-3)
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_pbt_rv_03_share_link.py -q`
    - **Validates: Requirements 5.11, 5.12, 5.22, 11.7**

- [x] 4. Checkpoint - pure helpers, models and balance refactor
  - Run `backend/.venv/bin/python -m pytest backend -q` and make sure it is green. Report the pass count. Ask the user if questions arise.

- [x] 5. Test helpers, repository, proof, CORS and the PNG endpoint
  - [x] 5.1 Add the DB-backed test helpers and the `reminder_client` fixture
    - Create `backend/tests/helpers/ledger.py` (`build_ledger(session, spec)` creating Customers, Aliases, Entries that are confirmed, proposed or deleted, and Reminder_Settings from a drawn spec, and `independent_balance(entries)`: confirmed non-deleted Udhaar minus Jama) and `backend/tests/helpers/pages.py` (`make_page_with_row(session, store, fmt)` storing a PNG, JPEG or WebP and a confirmed Page_Row so an Entry can have source `page:<id>:row<n>`)
    - Append `ledger_specs()` to `backend/tests/strategies_reminders.py`
    - In `backend/tests/conftest.py` add the `reminder_client` fixture: `app_client` plus overrides for `deps.get_today` (fixed date) and `deps.get_extractor_provider` (a provider returning `None` by default; the `FakeExtractorProvider` arrives in task 11.2)
    - Add `backend/tests/test_reminder_helpers.py`: `independent_balance` agrees with `compute_balance_and_overdue` on fixed ledgers, `make_page_with_row` works for the three formats and its images stay under the per-test temporary directory, `reminder_client` serves `GET /customers` and uses the fixed date
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_reminder_helpers.py -q`
    - _Requirements: 11.2, 11.3, 11.4_

  - [x] 5.2 Implement `reminders/repository.py` (`ReminderRepository`)
    - Create `backend/app/reminders/repository.py` with every method of the design table: `get_settings`, `upsert_settings`, `settings_by_customer`, `get`, `open_draft_for`, `open_drafts_for`, `open_draft_ids`, `last_approved_at` (grouped `max(approved_at)`), `list` (filters `status` and `customer_id`, order `created_at DESC, id DESC`, returns items and total), `approve_if_draft` (conditional `UPDATE ... WHERE id = ? AND status = 'draft'`, returns `rowcount == 1`)
    - Write `backend/tests/test_reminder_repository.py`: each method on seeded rows, `list` filters and ordering with equal timestamps, `approve_if_draft` returns false for a second call and for a non-draft, `open_draft_ids` and `last_approved_at` use one query for many customers
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_reminder_repository.py -q`
    - _Requirements: 2.7, 2.8, 3.6, 3.21, 5.5, 5.6_

  - [x] 5.3 Implement `reminders/proof.py` (proof resolution and PNG rendering)
    - Create `backend/app/reminders/proof.py` with `parse_page_source`, the frozen `ProofRef(page, row)`, `resolve_proof(db, store, source)` (`None` unless the source has the form `page:<page_id>:row<n>`, the Page_Row and Page exist and the image exists in the ImageStore) and `render_proof_png(store, ref)` (uses `render_crop`, asserts the PNG signature); `ImageNotFoundError`, `UnidentifiedImageError` and `OSError` are handled by the caller as unavailable
    - Write `backend/tests/test_proof.py`: `manual`, malformed sources (`page:x`, `page:id:row0`, `photo:page3:row7`), a missing row, a missing page and a missing image give `None`; an existing row gives a `ProofRef`; PNG, JPEG and WebP pages all render PNG bytes starting with `89 50 4E 47 0D 0A 1A 0A`
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_proof.py -q`
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.6, 4.11_

  - [x] 5.4 Add CORS configuration to `main.py`
    - In `backend/app/main.py` add `CORSMiddleware` last (so it is outermost and 413 and 415 responses carry CORS headers): origins from `CORS_ALLOW_ORIGINS` (comma separated, trimmed, default `http://localhost:3000`, empty value allows no origin), methods GET, POST, PUT, PATCH, DELETE, OPTIONS, `allow_headers=["Content-Type"]`, `expose_headers=["Content-Disposition", "Content-Type"]`
    - Write `backend/tests/test_cors.py`: an allowed `Origin` on `GET /customers` gets `Access-Control-Allow-Origin` for that origin and `Content-Disposition` in `Access-Control-Expose-Headers`, a preflight `OPTIONS` succeeds, a disallowed origin gets no allow header, an empty `CORS_ALLOW_ORIGINS` allows nothing, a 413 from the body-size middleware still carries the CORS header
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_cors.py backend/tests/test_app_wiring.py -q`
    - _Requirements: 4.16, 7.9_

  - [x] 5.5 Add the proof endpoint `GET /reminders/{reminder_id}/proof`
    - Create `backend/app/routers/reminders.py` with the proof endpoint and register the router in `backend/app/main.py`: resolves the proof from the Reminder's stored `proof_source` (not the current ledger), returns `image/png` with `Cache-Control: private, no-store`, `X-Content-Type-Options: nosniff` and `Content-Disposition` from `content_disposition` (`inline` by default, `attachment` with `?download=true`); `REMINDER_NOT_FOUND` (404) and `PROOF_NOT_AVAILABLE` (404, including an undecodable stored image, never another Entry's crop); no logging of values
    - Write `backend/tests/test_proof_endpoint.py` (Req 11.19), parametrised over stored PNG, JPEG and WebP pages: status 200, `Content-Type: image/png`, `Cache-Control: private, no-store`, body starts with the 8-byte PNG signature and decodes with Pillow, inline `Content-Disposition` containing `filename="<Proof_Filename>"`, with `download=true` an `attachment` header containing both `filename="..."` and `filename*=UTF-8''`, identical bytes in both calls; `PROOF_NOT_AVAILABLE` for a manual source, a missing row, a missing image and an undecodable image; `REMINDER_NOT_FOUND` with no image bytes; the image is unchanged after a later Entry changes the current oldest debt; the file name is unchanged after the Customer is renamed (Reminder rows inserted through the ORM)
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_proof_endpoint.py -q`
    - _Requirements: 4.4, 4.5, 4.6, 4.7, 4.8, 4.9, 4.10, 4.11, 4.12, 4.15, 4.17, 11.19_

  - [x] 5.6 Write the CORS test for the proof endpoint
    - Create `backend/tests/test_cors_proof.py` (Req 11.22): a `GET /reminders/{id}/proof` request with an allowed `Origin` receives `Access-Control-Allow-Origin` for that origin and `Content-Disposition` in `Access-Control-Expose-Headers`; the same holds with `?download=true`; the response body is readable bytes (a Blob in the browser)
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_cors_proof.py -q`
    - _Requirements: 4.16, 11.22_

- [x] 6. Reminder settings, schemas, validation and merge hook
  - [x] 6.1 Implement `reminders/snapshots.py`
    - Create `backend/app/reminders/snapshots.py` with `settings_snapshot` (`customer_id`, `do_not_remind`, `phone`) and `reminder_snapshot` (the field list of the design; leaves out `share_link` because it contains the phone)
    - Write `backend/tests/test_reminder_snapshots.py`: exact key sets, no `share_link` key, no phone in the reminder snapshot, the settings snapshot is the only place a phone appears, JSON-serialisable values
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_reminder_snapshots.py -q`
    - _Requirements: 1.9, 1.14, 3.16_

  - [x] 6.2 Implement `schemas/reminder.py` (lenient requests, responses, `reminder_read`)
    - Create `backend/app/schemas/reminder.py` with the lenient request models `ReminderSettingsBody`, `DraftBody`, `EditBody` (fields typed `Any`, presence via `model_fields_set`, `extra="allow"`) and the response models `ReminderSettingsRead` (with `has_phone`), `ShareObject`, `ReminderRead` (with `direction`, `share`, `delivery`) and `CandidateRead`, plus the single builder `reminder_read(reminder, customer_name)` used by every endpoint so the approve response and a later `GET` are identical
    - Write `backend/tests/test_reminder_schemas.py`: absent versus `null` versus present fields are distinguishable, a non-object body is not accepted by the models, `direction` is `rtl` for `urdu` and `ltr` for `roman_urdu`, `delivery` is `manual_share` only when approved, `share.share_link` equals the top-level `share_link`, money fields are `int`
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_reminder_schemas.py -q`
    - _Requirements: 3.19, 5.17, 5.20, 5.22, 6.3, 7.1_

  - [x] 6.3 Implement `reminders/validation.py` (ordered request validation)
    - Create `backend/app/reminders/validation.py` with `reject_bad_money_fields(body)` (any extra key ending in `_paisa` holding a float, string or boolean gives `VALIDATION_ERROR`; an integer is ignored), the draft-body check (`INVALID_REQUEST` for missing `customer_id`, bad `shop_name` after trim, non-boolean `include_proof_note`), `validate_language`, `validate_message_text` (string, non-empty after `strip()`, at most 1,000 code points, UTF-8 encodable, else `MESSAGE_TEXT_INVALID`) and the `status` filter check (`INVALID_STATUS`)
    - Write `backend/tests/test_reminder_validation.py`: each rule with accepted and rejected examples, a float `balance_paisa` gives `VALIDATION_ERROR`, a lone surrogate in message text is rejected, a 1,000-character text is accepted and 1,001 is rejected, `shop_name` is trimmed and 100 characters is accepted
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_reminder_validation.py -q`
    - _Requirements: 3.1, 3.2, 3.22, 3.24, 5.2, 7.2_

  - [x] 6.4 Implement `reminders/settings_service.py`
    - Create `backend/app/reminders/settings_service.py` with `get_settings_view`, `update_settings` (order: Customer exists, `do_not_remind` is a JSON boolean, `phone` absent keeps / `null` clears / string normalises or `INVALID_PHONE`; equal snapshots return without writing; otherwise one transaction with the upsert, the discard of every Open_Draft when `do_not_remind` goes false to true (one `reminder.discard` Audit_Record each, actor `system`) and one `reminder_settings.update` Audit_Record, actor `shopkeeper`; any `SQLAlchemyError` rolls back and becomes `INTERNAL_ERROR` stating the settings were not saved, with no SQLAlchemy text in logs or response) and `carry_do_not_remind(db, source_id, target_id)` (no commit; applies the same change path with actor `system`, including discarding the target's Open_Drafts)
    - Write `backend/tests/test_settings_service.py`: defaults for a Customer without a row, store and clear a phone, absent keeps it, invalid phone and non-boolean flag leave rows, drafts and Audit_Records unchanged, a no-op update writes nothing, exactly one audit per change, open drafts are discarded with `system` audits, rollback when `write_audit` is monkeypatched to fail (settings and drafts as before), `carry_do_not_remind` sets the target flag and discards its drafts and does nothing when the source flag is false
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_settings_service.py -q`
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 1.9, 1.10, 1.11, 1.12, 1.13, 1.14, 7.4, 7.5, 7.6_

  - [x] 6.5 Add `routers/reminder_settings.py` and register it
    - Create `backend/app/routers/reminder_settings.py` with `PUT` and `GET /customers/{customer_id}/reminder-settings` (200 `ReminderSettingsRead`, 404 `CUSTOMER_NOT_FOUND`, 422 `VALIDATION_ERROR` and `INVALID_PHONE`, 500 `INTERNAL_ERROR`) and register it in `backend/app/main.py`
    - Write `backend/tests/test_reminder_settings.py` (API level): defaults, PUT then GET, `null` clears, absent `phone` keeps it, invalid phone and non-boolean flag return 422 and change nothing, soft-deleted and unknown Customers return 404, a no-op PUT writes no Audit_Record, error bodies carry `message_ur` where the catalog has one
    - Extend `backend/tests/test_pbt_rv_04_phone.py` with the API assertion: for any input for which `normalise_phone` returns `None`, `PUT` answers 422 `INVALID_PHONE` and the stored settings and Audit_Records are unchanged
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_reminder_settings.py backend/tests/test_pbt_rv_04_phone.py -q`
    - _Requirements: 1.1, 1.2, 1.3, 1.5, 1.7, 1.11, 6.10, 11.8_

  - [x] 6.6 Wire the merge hook into `routers/customers.py`
    - In `backend/app/routers/customers.py` call `carry_do_not_remind(db, source_id, target_id)` inside the existing merge transaction, before its `commit`; merge request and response shapes do not change
    - Write `backend/tests/test_merge_do_not_remind.py`: merging a flagged source into an unflagged target flags the target and discards the target's Open_Drafts with a `system` audit; an unflagged source changes nothing; an already flagged target stays flagged; a failure in the hook rolls the whole merge back; the existing customer merge tests still pass
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_merge_do_not_remind.py backend/tests/test_customers.py -q`
    - _Requirements: 1.12, 1.13, 7.9_

- [x] 7. Reminder candidates
  - [x] 7.1 Implement `reminders/candidate_service.py`
    - Create `backend/app/reminders/candidate_service.py`: `bulk_balance_views(db, today)`, keep balance > 0, join settings in one query and drop `do_not_remind`, sort by `(-days_overdue, customer_name, customer_id)`, `total` before slicing, and compute `proof_available` (via `resolve_proof` on `fifo_summary.oldest_unpaid.source`), `has_phone`, `last_approved_at` and `open_draft_id` for the page slice only; nothing is cached
    - Write `backend/tests/test_candidate_service.py`: exclusions (zero or negative balance, deleted, do-not-remind), the three-level ordering with ties, `proof_available` true only for a resolvable page source, `last_approved_at` and `open_draft_id` values, a balance change shows in the next call, pagination slices with the right `total`, an empty ledger gives no items and `total` 0
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_candidate_service.py -q`
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8, 2.9, 2.11, 2.12_

  - [x] 7.2 Add `GET /reminders/candidates`
    - In `backend/app/routers/reminders.py` add the candidates endpoint using `get_pagination` and `Paginated[CandidateRead]`; it MUST be defined before any `/reminders/{reminder_id}` route so the fixed path wins; `INVALID_PAGINATION` for a bad `limit` or `offset`
    - Write `backend/tests/test_candidates_api.py`: response shape, the pagination errors return 422 `INVALID_PAGINATION` with no items, an empty ledger returns `items` `[]` and `total` 0, `/reminders/candidates` is not captured by the `{reminder_id}` route, a 1,000-Customer ledger lists within 500 ms (generous bound, no Gemini call)
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_candidates_api.py -q`
    - _Requirements: 2.1, 2.9, 2.10, 2.12, 9.24_

  - [x] 7.3 Write property test for the candidate listing
    - **Property 5: Candidate listing is exactly the owing, reachable customers, in order (PBT-RV-5)**
    - Create `backend/tests/test_pbt_rv_05_candidates.py` (DB-backed, fresh engine per example through `make_env()`): for 0 to 20 Customers, 0 to 50 Entries and Reminder_Settings, `GET /reminders/candidates` returns exactly the non-deleted Customers with Balance > 0 and Do_Not_Remind false, ordered by `days_overdue` descending, name ascending, identifier ascending, each `balance_paisa` equals the independent sum, `has_phone` is true exactly when a phone is stored, and `total` equals the number of such Customers
    - Tag: `# Feature: reminders-and-voice, Property 5: Candidate listing is exactly the owing, reachable customers, in order` (PBT-RV-5)
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_pbt_rv_05_candidates.py -q`
    - **Validates: Requirements 2.2, 2.3, 2.4, 2.5, 11.9**

- [x] 8. Checkpoint - settings, proof and candidates
  - Run `backend/.venv/bin/python -m pytest backend -q` and make sure it is green. Report the pass count. Ask the user if questions arise.

- [x] 9. Reminder service and router
  - [x] 9.1 Implement `reminder_service.draft`
    - Create `backend/app/reminders/reminder_service.py` with `draft(db, store, today, body)`: money-field check, then validation errors in the order 22, 2, 3, 4, 5, 6 (`INVALID_REQUEST`, `INVALID_LANGUAGE`, `CUSTOMER_NOT_FOUND`, `CUSTOMER_DO_NOT_REMIND`, `NO_BALANCE_DUE`, `DRAFT_ALREADY_OPEN` with `reminder_id`); then `fifo_summary`, `resolve_proof` on the oldest unpaid source, `proof_filename` when a proof exists, `build_message` (the proof sentence only when `include_proof_note` is true and a proof exists), insert with the pinned `oldest_unpaid_entry_id` and `proof_source`, one `reminder.draft` Audit_Record in the same transaction; an `IntegrityError` from the partial unique index becomes `DRAFT_ALREADY_OPEN`; any `SQLAlchemyError` rolls back and becomes `INTERNAL_ERROR` without SQLAlchemy text; no Entry, Customer, Alias or Page_Row is changed and no language model is called
    - Write `backend/tests/test_reminder_flow.py` (draft part): the full precedence table (22, 2, 3, 4, 5, 6) with requests that fail several checks, `shop_name` trimming, V1 to V4 message variants, snapshot values equal the ledger values, `proof_available` and `proof_filename` with and without a Proof_Crop, exactly one `reminder.draft` audit with actor `shopkeeper`, rollback when `write_audit` fails leaves no Reminder, no Entry changes
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_reminder_flow.py -q`
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.10, 3.13, 3.14, 3.16, 3.17, 3.18, 3.22, 3.23, 4.1, 4.2, 4.3, 4.14, 7.2, 7.4, 7.5_

  - [x] 9.2 Implement `reminder_service.edit` and `reminder_service.discard`
    - In `backend/app/reminders/reminder_service.py` add `edit` (order: `REMINDER_NOT_FOUND`, `REMINDER_NOT_DRAFT`, `MESSAGE_TEXT_INVALID`; stores the text exactly as supplied with no trimming; an identical text writes nothing and no Audit_Record; otherwise one `reminder.edit` audit with before and after message text) and `discard` (404, 409, status `discarded`, one `reminder.discard` audit with actor `shopkeeper`, `share_link` stays null)
    - Extend `backend/tests/test_reminder_flow.py`: the edit order, exact storage (leading and trailing whitespace and newlines kept), an unchanged text writes nothing, one audit per change, edit and discard of an approved or discarded Reminder give `REMINDER_NOT_DRAFT` with no audit, a missing id gives `REMINDER_NOT_FOUND`
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_reminder_flow.py -q`
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.6, 5.18, 7.4_

  - [x] 9.3 Implement `reminder_service.approve`
    - In `backend/app/reminders/reminder_service.py` add `approve(db, today, reminder_id)`: error order `REMINDER_NOT_FOUND`, `REMINDER_NOT_DRAFT`, `CUSTOMER_NOT_FOUND`, `CUSTOMER_DO_NOT_REMIND`, `REMINDER_STALE` (the current `fifo_summary` balance or oldest date differs from the stored snapshot; the error carries the current `balance_paisa`); then in one transaction: build the link from the stored `message_text` and the Customer's current phone, `approve_if_draft` (zero rows means `REMINDER_NOT_DRAFT`), one `reminder.approve` audit, commit; the response carries `delivery: "manual_share"`; no endpoint, job or scheduler approves anything, and no bulk approve exists
    - Extend `backend/tests/test_reminder_flow.py` (approve part): the full precedence table, a stale balance returns `REMINDER_STALE` with the current `balance_paisa` and leaves the draft untouched with no audit, `ISO 8601 UTC` `approved_at`, the link uses the phone only if present at that moment, an approved Reminder's text, snapshot and link do not change after a later balance change, a second approve gives `REMINDER_NOT_DRAFT`, rollback when `write_audit` fails leaves the draft, a simulated lost race (`approve_if_draft` returns false) gives `REMINDER_NOT_DRAFT`
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_reminder_flow.py -q`
    - _Requirements: 5.5, 5.7, 5.8, 5.9, 5.10, 5.11, 5.12, 5.13, 5.14, 5.15, 5.16, 5.17, 5.19, 7.4, 7.5_

  - [x] 9.4 Implement `reminder_service.get` and `reminder_service.list_reminders`
    - In `backend/app/reminders/reminder_service.py` add `get` (404 `REMINDER_NOT_FOUND`) and `list_reminders(db, status, customer_id, pagination)` (filters validated: unknown `status` gives `INVALID_STATUS`; order `created_at DESC, id DESC`; returns `Paginated[ReminderRead]` built with `reminder_read`)
    - Extend `backend/tests/test_reminder_flow.py` (read part): list ordering with equal timestamps, `status` and `customer_id` filters, `INVALID_STATUS`, pagination bounds and `total`, `get` returns the Customer name and the Share_Object, a renamed Customer does not change the stored `proof_filename`
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_reminder_flow.py -q`
    - _Requirements: 3.19, 3.20, 3.21, 3.24, 4.15_

  - [x] 9.5 Add the routes `POST /reminders/drafts`, `GET /reminders` and `GET /reminders/{reminder_id}`
    - In `backend/app/routers/reminders.py` add the three routes (201 for drafts) using `get_today`, the ImageStore dependency and `reminder_read`; order the routes so `/reminders/candidates` and `/reminders/drafts` come before `/reminders/{reminder_id}`
    - Write `backend/tests/test_reminders_api.py` (draft and read part): 201 with the full `ReminderRead` body, `share_link` null for a draft, `direction`, the 422/404/409 codes with `reminder_id` in `DRAFT_ALREADY_OPEN`, `message_ur` present for catalog codes, list filters and pagination errors, `GET /reminders/drafts` is not captured by the id route
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_reminders_api.py -q`
    - _Requirements: 3.1, 3.6, 3.19, 3.20, 3.21, 3.24, 6.3, 6.10_

  - [x] 9.6 Add the routes `PATCH /reminders/{reminder_id}`, `POST .../discard` and `POST .../approve`
    - In `backend/app/routers/reminders.py` add the three routes returning `ReminderRead` (approve includes `delivery`)
    - Extend `backend/tests/test_reminders_api.py` (write part): PATCH stores the text exactly, discard returns `share_link` null, approve returns the link and `delivery: "manual_share"`, all error codes and statuses of the design endpoint table (including `REMINDER_STALE` with `balance_paisa` in the body), the app exposes no route containing `approve-all`, `bulk` or `send`
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_reminders_api.py -q`
    - _Requirements: 5.1, 5.4, 5.5, 5.6, 5.8, 5.13, 5.14, 5.17, 5.18, 5.19_

  - [x] 9.7 Write the share-object test
    - Create `backend/tests/test_share_object.py` (Req 11.21): for a `draft` or `discarded` Reminder `share.share_link` and `share.share_text` are null and the proof fields are non-null exactly when a Proof_Crop exists; after approval `share.share_text` equals the approved text, the text decoded from `share.share_link` equals `share.share_text`, `share.proof_url` equals `/reminders/{reminder_id}/proof`, `share.proof_filename` equals the Reminder's `proof_filename`, `share.proof_content_type` equals `image/png`, and the approve response and a later `GET /reminders/{reminder_id}` return identical Share_Objects; without a Proof_Crop all three proof fields are null
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_share_object.py -q`
    - _Requirements: 3.19, 5.20, 5.21, 5.22, 11.21_

  - [x] 9.8 Write property test for the oldest unpaid entry and proof presence
    - **Property 7: Oldest unpaid entry and proof presence match the ledger (PBT-RV-7)**
    - Create `backend/tests/test_pbt_rv_07_oldest_and_proof.py` (DB-backed): for sets of confirmed Udhaar and Jama Entries with sources `manual`, `page:<id>:row<n>` for existing and missing rows and images, and malformed sources, the Oldest_Unpaid_Entry chosen at drafting has an `entry_date` equal to the `oldest_unpaid_date` of the Ledger_Engine, and a Proof_Crop is present exactly when that Entry's source has the `page:` form and the Page_Row and Page_Image exist
    - Tag: `# Feature: reminders-and-voice, Property 7: Oldest unpaid entry and proof presence match the ledger` (PBT-RV-7)
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_pbt_rv_07_oldest_and_proof.py -q`
    - **Validates: Requirements 2.6, 4.1, 4.2, 4.3, 11.11**

  - [x] 9.9 Write property test for the reminder state machine
    - **Property 6: Reminder state machine safety (PBT-RV-6)**
    - Create `backend/tests/test_pbt_rv_06_state_machine.py` (DB-backed) with a `reminder_ops()` strategy in the module: for sequences of 1 to 30 draft, edit, discard, approve, set-do-not-remind and balance-changing (add or delete an Entry) requests, assert after every step: a Share_Link exists exactly for `approved` Reminders; every approved Reminder was approved by one explicit approve request for it; no approved Reminder belongs to a Customer who was Do_Not_Remind at approval time; an approved Reminder's text, snapshot and link never change afterwards; every Customer has at most one `draft`; the Reminder requests create, edit or delete zero Entries; each Customer's Balance equals the independent sum
    - Tag: `# Feature: reminders-and-voice, Property 6: Reminder state machine safety` (PBT-RV-6)
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_pbt_rv_06_state_machine.py -q`
    - **Validates: Requirements 1.8, 3.18, 5.6, 5.7, 5.10, 5.13, 5.16, 7.3, 11.10**

- [x] 10. Media-type guard
  - [x] 10.1 Implement `MediaTypeGuardMiddleware` and register it
    - In `backend/app/middleware.py` add the pure ASGI `MediaTypeGuardMiddleware`: a `Content-Type` starting with `audio/` (case-insensitive) on any path, and any `POST /queries` whose media type (before `;`, trimmed, lower-cased) is not `application/json` or that has no `Content-Type`, are answered with 415 `UNSUPPORTED_MEDIA_TYPE` (body from the Message_Catalog with `message` and `message_ur`); it never calls `receive()`, so no body byte is read, stored or forwarded
    - Register it in `backend/app/main.py` before `CORSMiddleware` (CORS stays outermost)
    - Extend `backend/tests/test_middleware.py`: a small ASGI test app proves `receive` is never called and the downstream app is never reached for audio; `audio/webm`, `AUDIO/Ogg; codecs=opus` and `audio/mpeg` on `POST /reminders/drafts` return 415 on the real app; JSON, multipart uploads to `/pages` and other content types pass; the 415 response carries the CORS header for an allowed origin; the non-JSON `POST /queries` case is covered in task 11.15
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_middleware.py -q`
    - _Requirements: 9.3, 10.3, 10.4_

- [x] 11. Query side: grammar, parser, formatter, extractor
  - [x] 11.1 Implement `queries/intent.py` and `queries/grammar.py`
    - Create `backend/app/queries/__init__.py`, `intent.py` (`IntentKind`, `Family`, frozen `Intent(kind, customer_name)` with `Intent.balance(name)` applying `name_key` and rejecting an empty result with `ValueError`) and `grammar.py` (vocabulary classes `UDHAAR`, `BAQI`, `KITNA`, `HAI` compared after `name_key`, the pattern table of the design with `(kind, family, prefix, suffix, has_name)`)
    - Write `backend/tests/test_query_grammar.py`: class members match the requirement list (`udhar`, `udhaar`, `ادھار`, `اُدھار` after folding, `bakaya`, `بقایا`, `kitni`, `کتنی`, `he`, `hy`, `ہے`), every phrase of Req 8.1 to 8.3 has a table entry, `Intent.balance("  ")` raises, `customer_name` is stored as a fixed-point Name_Key
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_query_grammar.py -q`
    - _Requirements: 8.1, 8.2, 8.3, 8.5, 8.7_

  - [x] 11.2 Add the fake extractor helpers and the query strategies
    - Create `backend/tests/helpers/extractors.py`: `FakeExtractor(outcome, release=None)` (returns an `Intent`, any object, or raises the given exception; counts calls; records the transcript; an optional `threading.Event` lets a timeout test block without sleeping) and `FakeExtractorProvider(extractor_or_none)` (records how many times it was asked)
    - Append `intents()`, `noisy_variants(text)` (trailing `?`, `؟`, `.`, extra whitespace, upper case, listed spelling variants) and `extractor_outcomes()` (valid Intent, invented name, wrong shape, each ReadError kind `busy`, `rate_limit`, `timeout`, `authentication`, `network`, `model_unavailable`, `invalid_response`, and a timeout) to `backend/tests/strategies_reminders.py`
    - Update the `reminder_client` fixture in `backend/tests/conftest.py` to use `FakeExtractorProvider` (default `None`)
    - Add `backend/tests/test_extractor_helpers.py`: call counting, transcript recording, exception raising, release event, provider counting, strategy bounds
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_extractor_helpers.py -q`
    - _Requirements: 11.2, 11.12, 11.15_

  - [x] 11.3 Implement `queries/fallback_parser.py`
    - Create `backend/app/queries/fallback_parser.py` with `ParseResult(intent, family)` and `FallbackParser.parse` / `extract` following the design algorithm: `name_key` tokens, class canonicalisation, no-name patterns first, name patterns ordered by length then table order, the name taken from the original key tokens (a contiguous part of the normalised Transcript), empty name gives `unknown`, any exception gives `unknown`; pure, no I/O, no environment access
    - Write `backend/tests/test_fallback_parser.py`: every phrase of Req 8.1 to 8.3 (including `Ahmed ka kitna baqi hai?`, `udhar`, `bakaya`, Urdu-script phrases), noise variants (trailing `?`, `؟`, `.`, repeated whitespace, upper case), spelling classes, a name that contains `ka`, `hai` or `owe` is returned whole, an empty name gives `unknown`, `Ali ne 500 diye` gives `unknown`, 100,000-character input and an input with control characters and unpaired surrogates return without raising, a 10,000-character input finishes within 200 ms, the module reads no environment variable and makes no network call
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_fallback_parser.py -q`
    - _Requirements: 8.1, 8.2, 8.3, 8.4, 8.5, 8.6, 8.7, 8.8, 8.9, 9.18_

  - [x] 11.4 Write property test for the Fallback_Parser
    - **Property 10: Fallback_Parser is total and never invents a name (PBT-QV-2)**
    - Create `backend/tests/test_pbt_qv_02_parser_total.py` (pure): for any string of 0 to 1,000 characters (including control characters and the empty string) the parser returns an Intent without raising, returns a `customer_name` only for `customer_balance`, and any returned `customer_name` is a contiguous substring of the Name_Key-normalised input
    - Tag: `# Feature: reminders-and-voice, Property 10: Fallback_Parser is total and never invents a name` (PBT-QV-2)
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_pbt_qv_02_parser_total.py -q`
    - **Validates: Requirements 8.6, 8.7, 8.8, 8.9, 11.13**

  - [x] 11.5 Implement `queries/query_formatter.py`
    - Create `backend/app/queries/query_formatter.py` with `format_intent(intent, language)` using the design's table of canonical questions in `roman_urdu`, `urdu` and `english`; `ValueError` for kind `unknown`
    - Write `backend/tests/test_query_formatter.py`: the nine canonical outputs for a fixed name, `unknown` raises, a name containing `ka`, `hai` or `owe` round trips through the parser, the round trip holds for each language and each non-unknown kind on fixed examples
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_query_formatter.py -q`
    - _Requirements: 8.10_

  - [x] 11.6 Write property test for the formatter and parser round trip
    - **Property 9: Query_Formatter and Fallback_Parser round trip (PBT-QV-1)**
    - Create `backend/tests/test_pbt_qv_01_roundtrip.py` (pure): for any Intent whose kind is not `unknown` (names drawn from Latin and Urdu letters, digits and spaces, then `name_key`), parsing the formatter output in each of the three languages returns an Intent equal to the original; adding a trailing `?`, `؟` or `.`, extra whitespace, upper case, or replacing a vocabulary word with a listed spelling variant (`udhar`, `bakaya`, `kitni`, `he`) does not change the parsed Intent
    - Tag: `# Feature: reminders-and-voice, Property 9: Query_Formatter and Fallback_Parser round trip` (PBT-QV-1)
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_pbt_qv_01_roundtrip.py -q`
    - **Validates: Requirements 8.1, 8.2, 8.3, 8.4, 8.5, 8.10, 11.12**

  - [x] 11.7 Implement `queries/acceptance.py`
    - Create `backend/app/queries/acceptance.py` with `accept_extracted(obj, transcript_key)`: returns `None` unless `obj` is an `Intent` with a valid kind, a string `customer_name` only for `customer_balance` (non-empty after `name_key`), and for `customer_balance` a normalised name found in the transcript key on token boundaries; the accepted Intent carries the normalised name
    - Write `backend/tests/test_acceptance.py`: valid Intents accepted, an invented name rejected, a name that is only a substring inside another word rejected, a name for `total_outstanding` rejected, a missing or empty name for `customer_balance` rejected, a non-Intent object (dict, string, `None`) rejected, an extra field rejected
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_acceptance.py -q`
    - _Requirements: 8.13, 8.14, 8.15_

  - [x] 11.8 Implement `queries/extractor_runner.py`
    - Create `backend/app/queries/extractor_runner.py` with `run_with_timeout(fn, timeout_s)`: a one-worker `ThreadPoolExecutor`, `future.result(timeout=...)`, shutdown with `wait=False`, raises `TimeoutError`
    - Write `backend/tests/test_extractor_runner.py`: a fast function returns its value, an exception propagates, a function blocked on a `threading.Event` raises `TimeoutError` after the timeout without sleeping in the test, the executor is shut down in both cases
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_extractor_runner.py -q`
    - _Requirements: 8.11, 8.16, 9.22_

  - [x] 11.9 Implement `queries/gemini_extractor.py`
    - Create `backend/app/queries/gemini_extractor.py` with `UnusableIntent` and `GeminiExtractor(api_key, model, timeout_s, client_factory=None)`: sends `contents=[INSTRUCTION, transcript]` and nothing else (fixed English instruction, treats the question as data, answers `unknown` for payments or new debts), `response_mime_type="application/json"`, a two-field `response_schema`, `temperature=0`, HTTP timeout from `timeout_s`; reuses `ghost_reader.readers.gemini._default_client_factory`, `classify_error`, `redact` and `resolve_model` and raises `ReadError` with the key redacted; parses the JSON strictly (a dict with exactly `kind` and `customer_name`, valid kind, non-empty name only for `customer_balance`, `None` otherwise) and raises `UnusableIntent` otherwise; exactly one call, no retry; the model is `GEMINI_QUERY_MODEL` then `resolve_model(None, os.environ)`
    - Write `backend/tests/test_gemini_extractor.py` with a fake client: only the transcript and the fixed instruction are sent (no customer list, balance, entry or image), the JSON schema is requested, exactly one client call, each shape and type rule, every failure kind maps to a `ReadError` kind and no API key appears in the message, model resolution order
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_gemini_extractor.py -q`
    - _Requirements: 8.11, 8.12, 8.13, 8.14, 8.18, 8.21, 8.22, 10.1, 10.2_

  - [x] 11.10 Implement `queries/language.py`
    - Create `backend/app/queries/language.py` with `choose_answer_language(transcript, family)` counting Arabic-script letters (U+0600 to U+06FF, U+0750 to U+077F, U+FB50 to U+FDFF, U+FE70 to U+FEFF) and Latin letters (`A-Za-z`, U+00C0 to U+024F): `urdu` when Arabic-script letters outnumber Latin letters, `roman_urdu` when not and the family is `roman_urdu`, otherwise `english`
    - Write `backend/tests/test_query_language.py`: Urdu-script question gives `urdu`, `Ahmed ka kitna baqi hai` gives `roman_urdu`, `how much does Ahmed owe` gives `english`, an equal count gives the non-Urdu result, an unknown question in Latin letters gives `english`
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_query_language.py -q`
    - _Requirements: 9.5_

  - [x] 11.11 Implement `queries/answer_text.py` (all answer wording, approved)
    - Create `backend/app/queries/answer_text.py` holding every approved answer sentence of the design's table in `urdu`, `roman_urdu` and `english` (customer owes, nothing due, paid in advance, choose a customer, no such customer, total, oldest debts list, nothing overdue, not understood with exactly three examples) with placeholders `{name}`, `{amount}`, `{date}`, `{count}`, `{days}`; amounts via `format_rupees` (`abs()` for advances); customer names wrapped with `isolate_if_opposite`
    - Write `backend/tests/test_answer_text.py`: every situation exists in all three languages, placeholders match across languages, the not-understood text has exactly three example questions in each language, an advance is written with a positive Rupee_Text, the message for a zero balance says nothing is due
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_answer_text.py -q`
    - _Requirements: 9.7, 9.8, 9.9, 9.13, 9.14, 9.15, 9.25_

  - [x] 11.12 Implement `schemas/query.py`
    - Create `backend/app/schemas/query.py` with the lenient `QueryRequest` (fields typed `Any`, `extra="allow"`) and the response models `IntentRead`, `TopOverdueItem` and `QueryAnswer` (reusing `MatchCandidate` from the name matcher; money fields are `int`; `message_ur` optional; `direction`)
    - Write `backend/tests/test_query_schemas.py`: absent fields are distinguishable from `null`, `QueryAnswer` serialises with all documented keys, money values stay integers
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_query_schemas.py -q`
    - _Requirements: 9.1, 9.16, 9.20_

  - [x] 11.13 Implement `queries/answer_builder.py`
    - Create `backend/app/queries/answer_builder.py` with `build_answer(...)` for the five intent cases of the design: `customer_balance` with a `customer_id` (exact, no matching), without one (`CustomerDirectory.load` + `match`: `exact` gives figures, `probable`, `ambiguous` and `none` give candidates only, 0 to 5 best first, nothing created), `total_outstanding` (sum of positive balances and customer count), `top_overdue` (positive balances sorted by `(-days_overdue, -balance_paisa, customer_name, customer_id)`, first 5), `unknown` (no figures); every answer has `intent`, `parser_used`, `match_status` (null unless `customer_balance`), `answer_language`, `answer_text`, `direction` and `message_ur` when the language is not `urdu`; figures come from the balance computation only; no write
    - Write `backend/tests/test_answer_builder.py`: each case with fixed ledgers, `is_advance` and the advance text, zero balance, `customer_id` ignored for other intents, `exact` figures equal `compute_balance_and_overdue`, empty ledger values (0 and empty list), the top-5 cap and ordering ties
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_answer_builder.py -q`
    - _Requirements: 9.6, 9.7, 9.8, 9.9, 9.10, 9.12, 9.13, 9.14, 9.15, 9.16, 9.17, 9.20, 9.25_

  - [x] 11.14 Implement `queries/query_service.py`
    - Create `backend/app/queries/query_service.py` with `answer_query(db, body, provider, settings, today)`: validate in order `text` (string, 1 to 500 code points after `strip`, else `QUERY_TEXT_INVALID`), `answer_language` (`INVALID_LANGUAGE`), `customer_id` (existing non-deleted Customer, else `CUSTOMER_NOT_FOUND`); run the Fallback_Parser; call the provider at most once; when an extractor exists run it through `run_with_timeout` inside `try/except Exception` and pass the result through `accept_extracted`; accepted kind other than `unknown` gives `gemini`; accepted `unknown` uses the fallback Intent with `fallback` when the fallback recognised something, otherwise `unknown` with `gemini` (clarification C5); any failure, timeout or unusable output gives `fallback`; no write, no retry, no logging of the transcript, names or answers (class name only)
    - Write `backend/tests/test_query_service.py`: the validation order, a provider returning `None` uses the fallback with no extractor call, a valid Gemini Intent gives `gemini`, an invented name gives `fallback`, every ReadError kind and a timeout (event-blocked fake) give `fallback` with HTTP-200-style results, Gemini `unknown` plus a recognised fallback gives `fallback`, both `unknown` gives `gemini`, at most one provider call and one extract call per request, the Gemini-enabled branch of `get_extractor_provider` returns a `GeminiExtractor` when `GEMINI_API_KEY` is set (set with `monkeypatch`, no call made) and `None` when `QUERY_USE_GEMINI=false`, a 1,000-Customer ledger answers within 500 ms with no Gemini call
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_query_service.py -q`
    - _Requirements: 8.11, 8.14, 8.15, 8.16, 8.17, 8.18, 8.19, 8.20, 9.1, 9.2, 9.4, 9.11, 9.18, 9.19, 9.21, 9.22, 9.23, 9.24_

  - [x] 11.15 Add `routers/queries.py` and register it
    - Create `backend/app/routers/queries.py` with `POST /queries` (200 `QueryAnswer`; 415, 422 `QUERY_TEXT_INVALID` and `INVALID_LANGUAGE`, 404 `CUSTOMER_NOT_FOUND`) using `get_today`, `get_extractor_provider` and the settings dependency, and register it in `backend/app/main.py`
    - Write `backend/tests/test_queries_api.py`: success body keys, `QUERY_TEXT_INVALID` for missing, empty, whitespace-only and 501-character text, `INVALID_LANGUAGE`, `CUSTOMER_NOT_FOUND` for unknown and deleted ids, `customer_id` resolves a `probable` result with a second request, a non-JSON content type (`text/plain`, no content type) and `audio/webm` give 415 `UNSUPPORTED_MEDIA_TYPE` before the body is read, `message_ur` on English and Roman Urdu answers, no stored data changes
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_queries_api.py -q`
    - _Requirements: 9.1, 9.2, 9.3, 9.4, 9.10, 9.11, 9.16, 10.3, 10.4_

  - [x] 11.16 Write property test that queries are read-only
    - **Property 11: Queries are read-only and answer from ledger balances (PBT-QV-3)**
    - Create `backend/tests/test_pbt_qv_03_read_only.py` (DB-backed): for any ledger and any sequence of 1 to 20 Queries, a snapshot of every Customer, Alias, Entry, Reminder, Reminder_Settings and Audit_Record row is identical before and after, and each `balance_paisa` in an answer equals the independent sum of confirmed Udhaar minus Jama
    - Tag: `# Feature: reminders-and-voice, Property 11: Queries are read-only and answer from ledger balances` (PBT-QV-3)
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_pbt_qv_03_read_only.py -q`
    - **Validates: Requirements 9.7, 9.9, 9.17, 9.18, 11.14**

  - [x] 11.17 Write property test for Gemini outcomes
    - **Property 12: Any Gemini outcome gives a safe answer (PBT-QV-4)**
    - Create `backend/tests/test_pbt_qv_04_gemini_outcomes.py` (DB-backed, `FakeExtractor`): for any outcome (valid Intent, invented name, wrong shape, each ReadError kind, timeout) `POST /queries` returns HTTP 200; the accepted `customer_name` is a contiguous substring of the normalised Transcript; `parser_used` is `fallback` whenever the output was unusable or an error occurred; the extractor is called at most once per request
    - Tag: `# Feature: reminders-and-voice, Property 12: Any Gemini outcome gives a safe answer` (PBT-QV-4)
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_pbt_qv_04_gemini_outcomes.py -q`
    - **Validates: Requirements 8.14, 8.15, 8.16, 8.18, 9.22, 9.23, 11.15**

  - [x] 11.18 Write property test for match status and figures
    - **Property 13: Match status decides whether figures are returned (PBT-QV-5)**
    - Create `backend/tests/test_pbt_qv_05_match_status.py` (DB-backed): for 0 to 20 Customers, 0 to 3 Aliases each and any written name, a `customer_balance` answer with Match_Status `exact` carries the figures of exactly one Customer equal to the response of `GET /balances/{customer_id}`; `probable`, `ambiguous` and `none` carry no figures; `candidates` holds 0 to 5 entries, best first; no Customer is created
    - Tag: `# Feature: reminders-and-voice, Property 13: Match status decides whether figures are returned` (PBT-QV-5)
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_pbt_qv_05_match_status.py -q`
    - **Validates: Requirements 9.6, 9.7, 9.8, 9.9, 11.16**

- [x] 12. Checkpoint - reminders and queries
  - Run `backend/.venv/bin/python -m pytest backend -q` and make sure it is green. Report the pass count. Ask the user if questions arise.

- [x] 13. Integration scenarios and log hygiene
  - [x] 13.1 Write the reminder integration tests (scenarios c, d, e, f)
    - Create `backend/tests/test_reminders_integration.py`, one test per scenario through `reminder_client`: (c) a page-sourced debt: draft, edit, approve returns an `approved` Reminder with a `wa.me` Share_Link and a non-null `proof_url`, and the proof endpoint serves the PNG; (d) a manual-only debt: the draft has `proof_available == false`, `proof_url == null` and no proof sentence; (e) a Do_Not_Remind Customer: draft gives `CUSTOMER_DO_NOT_REMIND`, a draft followed by setting Do_Not_Remind is discarded with a `system` audit and approving it gives `REMINDER_NOT_DRAFT`, a directly inserted `draft` row for a flagged Customer gives `CUSTOMER_DO_NOT_REMIND` on approve, and no Reminder ends in `approved`; (f) a stale balance: after drafting, confirm another Udhaar, approve returns `REMINDER_STALE` with the new `balance_paisa`, and the Reminder is still `draft` with no link
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_reminders_integration.py -q`
    - _Requirements: 3.1, 3.4, 4.2, 4.3, 5.5, 5.7, 5.8, 11.17_

  - [x] 13.2 Write the query integration tests (scenarios a, b, g)
    - Create `backend/tests/test_queries_integration.py`, one test per scenario: (a) "Ahmed ka kitna baqi hai?" with no extractor (Gemini unavailable) is answered by the Fallback_Parser with `parser_used == "fallback"` and the Customer's Balance; (b) the same question through a `FakeExtractor` returning the matching Intent gives `parser_used == "gemini"` and the same figures; (g) `Content-Type: audio/webm` on `POST /queries` returns HTTP 415 `UNSUPPORTED_MEDIA_TYPE`, and a snapshot of all tables is unchanged
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_queries_integration.py -q`
    - _Requirements: 8.16, 8.17, 8.20, 9.3, 9.7, 11.17_

  - [x] 13.3 Write the log hygiene test
    - Create `backend/tests/test_reminders_logging.py`: with `caplog` at DEBUG, run the settings, draft, edit, approve, discard and query flows (including a forced `SQLAlchemyError` from `write_audit` and a failing extractor) with distinctive Customer names, phone and transcript; no log record contains any of those values, the amount text, a message text, or any SQLAlchemy parameter text
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_reminders_logging.py -q`
    - _Requirements: 7.7, 9.19, 10.8_

- [x] 14. Catalog, static checks, ledger-core glossary and README
  - [x] 14.1 Write the Message_Catalog test for the codes of this spec
    - Extend `backend/tests/test_message_catalog.py` (Req 11.18): every error code defined by this spec (the 14 new codes of task 1.3) has a non-empty `ur` text containing a character in U+0600..U+06FF; the English and Urdu texts match the design's Error Handling table; `REMINDER_STALE` and `DRAFT_ALREADY_OPEN` render with their extra body keys; the catalog keys still equal the `ErrorCode` members
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_message_catalog.py -q`
    - _Requirements: 6.10, 11.18_

  - [x] 14.2 Write the import-guard and static-check tests
    - Create `backend/tests/test_reminders_static_checks.py` (Req 11.18): an AST scan of `backend/app/reminders/` and `backend/app/queries/` fails on any import of `httpx`, `requests`, `urllib.request`, `http.client`, `aiohttp`, `socket` or `google` (the only allowed bridge is `queries/gemini_extractor.py` importing from `ghost_reader`); a scan of all app route paths fails if a path contains `approve-all`, `bulk` or `send` or any route accepts an audio upload; `.env.example` (root and backend) lists `DEFAULT_COUNTRY_CODE`, `QUERY_USE_GEMINI`, `QUERY_GEMINI_TIMEOUT_SECONDS`, `GEMINI_QUERY_MODEL` and `CORS_ALLOW_ORIGINS` with no values; no new source or test file contains a key-like value; the new modules contain no `float(` on money, no analytics or tracking names
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_reminders_static_checks.py -q`
    - _Requirements: 5.13, 5.14, 5.15, 7.8, 7.12, 10.2, 10.3, 10.5, 10.6, 11.18_

  - [x] 14.3 Add the new audit action types to the ledger-core glossary
    - In `.kiro/specs/ledger-core/requirements.md` add `reminder_settings.update`, `reminder.draft`, `reminder.edit`, `reminder.approve`, `reminder.discard` to the Glossary table of Audit_Record action types, with record types `reminder_settings` and `reminder`, the actors `shopkeeper` and `system`, and one line saying the reminders-and-voice spec writes them; text only, no checkbox state changes in any ledger-core file
    - Run `validate_spec_format` on `.kiro/specs/ledger-core/requirements.md` and fix any error
    - Verify with grep that the five action types appear in the glossary
    - _Requirements: 7.13_

  - [x] 14.4 Update the README and `.env.example` comments
    - `README.md`: replace the "no CORS configured yet" note with a short section on `CORS_ALLOW_ORIGINS` (default `http://localhost:3000`, set the Vercel origin in the Render dashboard, empty means no cross-origin request) and a short section on the new variables `DEFAULT_COUNTRY_CODE`, `QUERY_USE_GEMINI`, `QUERY_GEMINI_TIMEOUT_SECONDS`, `GEMINI_QUERY_MODEL` and on the share flow (the backend never sends a message; `navigator.share` on mobile, `wa.me` fallback on desktop); keep `.env.example` files to names only with short comments
    - Run `backend/.venv/bin/python -m pytest backend/tests/test_repo_files.py backend/tests/test_reminders_static_checks.py -q`
    - _Requirements: 4.16, 7.12, 5.23_

- [x] 15. Final checkpoint - entire backend suite
  - Run `backend/.venv/bin/python -m pytest backend -q` from the repository root and make sure it is green with no skipped or deselected test from this spec. Confirm that the existing ledger-core, page-review and ghost-reader backend tests (`test_balances.py`, `test_entries.py`, `test_customers.py`, `test_pbt_balances.py`, `test_pbt_fifo_order.py`, `test_pbt_pr_*.py`, `test_pages_*.py`, `test_review_*.py`, `test_reader_gateway.py`, `test_migrations.py`) still pass unchanged, and compare the pass count with the "before" count noted in task 1.4. If `ghost_reader/.venv` exists, also run `ghost_reader/.venv/bin/python -m pytest ghost_reader -q` and report its count. Ask the user if questions arise.

## Notes

- Every test sub-task in this plan is REQUIRED. No task or sub-task is marked optional with `*`: every unit test, integration test and property-based test (PBT-RV-1 to PBT-RV-9, PBT-QV-1 to PBT-QV-5), and the import-guard, Message_Catalog, CORS, share-object, filename and migration tests, must be written and passing before its parent task is done (Delivery_Rule).
- Python tests run with the backend virtualenv from the repository root: `backend/.venv/bin/python -m pytest backend -q` for the whole suite and `backend/.venv/bin/python -m pytest backend/tests/<file> -q` for a targeted run. Temp files go to `backend/.pytest_tmp` through `--basetemp`; never write to `/tmp`.
- Tests are offline: a `FakeExtractor` or fake client stands in for Gemini, the autouse socket guard fails any connection, and `GEMINI_API_KEY` is unset in every test.
- Property tests use Hypothesis with the existing `ghost-khata` profile (500 examples, no deadline) and carry the tag `# Feature: reminders-and-voice, Property N: <title>` plus the `PBT-RV-k` or `PBT-QV-k` id. Property numbers 1 to 8 are PBT-RV-1 to PBT-RV-8, 9 to 13 are PBT-QV-1 to PBT-QV-5, and 14 is PBT-RV-9.
- PBT-RV-4 is finished in two tasks: the pure part in 3.3 and the `INVALID_PHONE` API assertion in 6.5.
- All new `ErrorCode` members and their English and draft Urdu texts are added in task 1.3 so that no later task breaks the existing catalog tests; task 14.1 adds the spec-specific test. Urdu texts remain a draft until Shehar Bano (native speaker) reviews them.
- `routers/reminders.py` is edited by tasks 5.5, 7.2, 9.5 and 9.6 in different waves; `/reminders/candidates` and `/reminders/drafts` must stay before `/reminders/{reminder_id}`.
- `backend/app/main.py` is edited by tasks 1.3, 5.4, 5.5, 6.5, 10.1 and 11.15, each in its own wave; `CORSMiddleware` is added last so it stays outermost.
- Approve never sends anything: the backend returns a Share_Link and a Share_Object, and the share happens in the browser on a user gesture (frontend out of scope).
- Not in this plan: frontend work, real Gemini checks, real WhatsApp delivery checks and the on-screen right-to-left review (these are manual items in the design).

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "1.2", "1.3", "1.4", "2.1", "3.1"] },
    { "id": 1, "tasks": ["2.2", "3.2", "3.4", "3.5", "3.7", "3.9", "3.10", "5.1", "5.2", "5.4", "6.1", "11.1", "11.8"] },
    { "id": 2, "tasks": ["3.3", "3.6", "3.8", "3.11", "3.12", "3.15", "5.3", "11.2", "11.3", "11.7", "11.9", "11.10", "11.11", "11.12"] },
    { "id": 3, "tasks": ["3.13", "3.14", "3.16", "5.5", "6.2", "6.3", "11.4", "11.5", "11.13"] },
    { "id": 4, "tasks": ["5.6", "6.4", "7.1", "9.1", "11.6", "11.14"] },
    { "id": 5, "tasks": ["6.5", "7.2", "9.2"] },
    { "id": 6, "tasks": ["6.6", "7.3", "9.3", "10.1"] },
    { "id": 7, "tasks": ["9.4", "11.15"] },
    { "id": 8, "tasks": ["9.5", "11.16", "11.17", "11.18", "13.2"] },
    { "id": 9, "tasks": ["9.6"] },
    { "id": 10, "tasks": ["9.7", "9.8", "9.9", "13.1", "13.3"] },
    { "id": 11, "tasks": ["14.1", "14.2", "14.3", "14.4"] }
  ]
}
```
