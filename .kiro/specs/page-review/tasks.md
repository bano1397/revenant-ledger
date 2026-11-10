# Implementation Plan: page-review

## Overview

Build page-review bottom-up in Python. The order is: the small `ghost_reader` change (new `busy` and `model_unavailable` kinds), backend scaffolding, the ledger-core service extraction, models and migration, the pure cores with their property tests, the image store and Reader_Gateway, the corrections logger, the pages API, the review API, import and audit reports, and finally wiring, end-to-end checks and deployment notes. Each task builds on the previous ones and ends with its code wired in; nothing is left orphaned.

Test commands (never watch mode, never `/tmp`):

- Backend, from `backend/`: `.venv/bin/python -m pytest -q` (temp files go to `backend/.pytest_tmp` through `--basetemp`).
- ghost_reader, from `ghost_reader/`: `.venv/bin/python -m pytest -q`.
- No test touches the network or a real `GEMINI_API_KEY`: every reader is a `FakeReader` (one per model name), the Sleeper is a zero-sleep recorder, and an autouse guard fails any socket connection.

## Tasks

- [x] 1. ghost_reader: classify HTTP 503 as `busy` and 404 as `model_unavailable`
  - [x] 1.1 Change `classify_error` and document the two new kinds
    - In `ghost_reader/src/ghost_reader/readers/gemini.py`, add `status == 503 -> "busy"` and `status == 404 -> "model_unavailable"` after the existing 408/504, 429 and 401/403 checks; keep every other mapping (timeouts by name, the 400 API-key rule, everything else `network`) unchanged
    - Update the `classify_error` docstring to list six classifier kinds
    - Update the `ReadError` kind documentation and `Literal` in `errors.py` to include `busy` and `model_unavailable`
    - Add the two error types to the list in `ghost_reader/POWER/POWER.md`
    - Make sure `message` and `details` of the raised `ReadError` for both kinds hold no API key and that the reader still makes exactly one client call (no retry inside the package)
    - Run from `ghost_reader/` with `ghost_reader/.venv`
    - _Requirements: 8.1, 8.2, 8.3, 8.4_

  - [x] 1.2 Export the helpers the backend needs from the package root
    - In `ghost_reader/src/ghost_reader/__init__.py` export `prepare_image`, `parse_date_text`, `normalise_digits`, `ReadError`, `ImageError`, `ConfigError`, `PageReader`, `RawPage`, `RawRow`, `RawCell` and `ArithmeticFlag`, keeping `GeminiReader` lazy so `google.genai` stays out of import time
    - Add `ghost_reader/tests/test_package_exports.py`: every name in `__all__` resolves, and importing the package does not import `google.genai`
    - _Requirements: 2.2, 3.8, 4.1, 8.7, 9.18_

  - [x] 1.3 Update the existing ghost_reader tests for the two new kinds
    - `tests/test_gemini_reader.py`: add `StatusError(503) -> busy` and `StatusError(404) -> model_unavailable` to both parametrisations, with exactly one client call
    - `tests/test_gemini_sanity.py::test_classify_error`: two new asserts
    - `tests/test_gemini_properties.py`: the allowed-kind sets at the two assertions gain `busy` and `model_unavailable`
    - `tests/test_mcp.py`: the parametrised kinds gain the two, asserting the MCP `read_page` tool returns the error types `busy` and `model_unavailable` with no key in the text (this confirms the MCP server maps them with no code change)
    - `tests/test_pipeline_status_failures.py`: the kind list gains the two
    - _Requirements: 8.1, 8.2, 8.3, 8.4, 8.5, 8.6_

  - [x] 1.4 Write property test for the Gemini status classifier
    - **Property 28: Gemini status classification**
    - New file `ghost_reader/tests/test_classify_error_properties.py`: for any integer HTTP status or `None`, `classify_error` returns one of `timeout`, `rate_limit`, `authentication`, `network`, `busy`, `model_unavailable`; 503 gives `busy`, 404 gives `model_unavailable`; 408 and 504 give `timeout`, 429 gives `rate_limit`, 401 and 403 give `authentication`
    - Tag: `# Feature: page-review, Property 28: Gemini status classification`
    - **Validates: Requirements 8.1, 8.2, 8.3, 8.6**

  - [x] 1.5 Update the ghost-reader spec documents minimally
    - `.kiro/specs/ghost-reader/requirements.md` criterion 3.10: the failure kind list becomes timeout, rate limit, authentication, network, busy, model unavailable (`invalid_response` and `too_many_rows` stay as kinds raised elsewhere)
    - `.kiro/specs/ghost-reader/design.md`: the Failures section / classifier table and the `ReadError.kind` Literal gain the two kinds
    - `.kiro/specs/ghost-reader/tasks.md`: add a note under the Gemini reader group (task 10) pointing to this change, without changing existing checkbox states
    - Run `validate_spec_format` on each edited spec file
    - _Requirements: 8.1, 8.2, 8.3_

- [x] 2. Checkpoint - ghost_reader done
  - Run the full ghost_reader suite (`ghost_reader/.venv/bin/python -m pytest -q` from `ghost_reader/`) and make sure it is green. Report the pass count in the reply. Ask the user if questions arise.

- [x] 3. Backend scaffolding
  - [x] 3.1 Add the three pinned dependencies and install them into `backend/.venv`
    - `backend/requirements.txt`: append `-e ../ghost_reader`, `python-multipart==0.0.33`, `Pillow==12.3.0`
    - `backend/pyproject.toml`: add `dependencies = ["ghost-reader==0.1.0", "python-multipart==0.0.33", "Pillow==12.3.0"]` as documentation of the same pins (check the `ghost_reader` version string in its `pyproject.toml` first)
    - From `backend/`, run `.venv/bin/python -m pip install -r requirements.txt`; confirm `import ghost_reader`, `import PIL`, `import multipart` work and the pinned `fastapi`, `starlette` and `pydantic` did not change
    - _Requirements: 9.18, 10.1_

  - [x] 3.2 Configure pytest and add the offline guard and environment scrubbing
    - `backend/pyproject.toml`: `addopts = "--tb=short -q --basetemp=.pytest_tmp"`
    - `backend/tests/conftest.py`: add an autouse fixture that replaces `socket.socket.connect` and `socket.create_connection` with a function raising an error that names host and port; add an autouse fixture that deletes `GEMINI_API_KEY`, `GHOST_READER_MODEL`, `GHOST_READER_FALLBACK_MODEL`, `PAGE_IMAGE_DIR`, `CORRECTIONS_DIR`, `READER_BUSY_RETRIES`, `READER_BUSY_BACKOFF_SECONDS`, `READER_TIMEOUT_SECONDS` and sets `PAGE_REVIEW_RECOVER_ON_STARTUP=false`; leave the existing `db` and `client` fixtures and the Hypothesis profile unchanged
    - Add `tests/test_offline_guard.py`: a connection attempt fails the test with the host and port in the message; `GEMINI_API_KEY` is unset inside a test even when set in the parent environment
    - _Requirements: 10.1, 10.2, 10.3, 10.5, 9.4_

  - [x] 3.3 Add `.gitignore` entries and `.env.example` variable names
    - `.gitignore`: add `backend/corrections/`, `backend/page_images/`, `.pytest_tmp/` (keep `.kiro/` un-ignored)
    - `backend/.env.example` and the root `.env.example`: add `PAGE_IMAGE_DIR`, `CORRECTIONS_DIR`, `GHOST_READER_FALLBACK_MODEL`, `READER_BUSY_RETRIES`, `READER_BUSY_BACKOFF_SECONDS`, `READER_TIMEOUT_SECONDS`, `PAGE_REVIEW_RECOVER_ON_STARTUP` as names with empty values and short comments, no secret values
    - Add `backend/tests/test_repo_files.py`: the three ignore paths are present, every variable name is listed in both `.env.example` files, no value after `=` for these names, and no line looks like a key
    - _Requirements: 7.13, 9.5, 2.3, 9.4_

  - [x] 3.4 Implement `app/config.py` (Settings and constants)
    - Frozen `Settings` dataclass and non-cached `get_settings()` reading `PAGE_IMAGE_DIR`, `CORRECTIONS_DIR`, `GHOST_READER_FALLBACK_MODEL` (stripped, `None` when blank), `READER_BUSY_RETRIES` (default 2, clamped 0..2), `READER_BUSY_BACKOFF_SECONDS` (`"2,6"` to `(2.0, 6.0)`, last value repeats), `READER_TIMEOUT_SECONDS` (60.0), `PAGE_REVIEW_RECOVER_ON_STARTUP` (true); invalid numbers fall back to defaults and log one warning that names the variable, never the value
    - Constants: `MAX_IMAGE_BYTES`, `MAX_IMPORT_FILES`, `MAX_IMPORT_BYTES`, `MATCH_MIN_SCORE`, `MATCH_AMBIGUITY_MARGIN`, `MATCH_MAX_CANDIDATES`, `GAP_THRESHOLD_DAYS`, `STALE_READING_MINUTES`, `CROP_PADDING_FRACTION`, `CROP_MIN_PIXELS`, `CROP_MAX_LONG_SIDE`, `MAX_AMOUNT_PAISA`, `RETRY_AFTER_SECONDS`, `BODY_SLACK_BYTES`
    - Write `tests/test_config.py`: defaults, blank and whitespace fallback model becomes `None`, retries clamp, backoff parsing, invalid value falls back and the warning does not contain the value, `MAX_IMAGE_BYTES` equals `ghost_reader.images.MAX_IMAGE_BYTES`
    - _Requirements: 8.9, 8.20, 8.21, 8.29, 8.30, 5.2, 9.5, 2.3_

  - [x] 3.5 Extend `app/errors.py` and the `main.py` error handler (backward compatible)
    - `app_error(status, code, message, *, extra=None, headers=None)`: `extra` merges into `detail`, `headers` goes to `HTTPException`; existing call sites unchanged
    - `main.py`: `_error_body(code, message, extra=None)` copies only `message_ur`, `page_id`, `retry_after_seconds`, `missing_fields` from `detail` when present; the validation handler adds `message_ur` only for paths starting with `/pages`, `/imports`, `/customer-matches` when the code is in the catalog (wire the catalog lookup lazily so this task does not depend on 3.7); forward `exc.headers`; existing ledger-core bodies stay byte-identical
    - Write `tests/test_errors_extension.py` for the new parameters, header forwarding and body keys, and re-run the full existing backend suite to show every ledger-core test still passes unchanged
    - _Requirements: 9.8, 9.9, 9.10, 9.13_

  - [x] 3.6 Implement `app/middleware.py` (BodySizeLimitMiddleware)
    - Pure ASGI middleware that answers 413 with the standard JSON error body (`IMAGE_TOO_LARGE` for `/pages`, `IMPORT_TOO_LARGE` for `/imports`) when `Content-Length` exceeds the limit plus `BODY_SLACK_BYTES`, before the body is parsed; requests without a usable `Content-Length` pass through (the endpoint enforces exact limits); other paths untouched
    - Write `tests/test_middleware.py` with a small ASGI test app: oversize `Content-Length` rejected without reading the body, exact-limit request passes, malformed and missing `Content-Length` pass through, non-upload paths unaffected
    - _Requirements: 1.9, 5.5, 9.8_

  - [x] 3.7 Implement `app/services/messages.py` (Message_Catalog)
    - `ErrorCode` StrEnum with every code of the design's Message_Catalog table (error, notice, skip-reason and stored codes), `Message(en, ur)`, `CATALOG` with ALL English and Urdu texts copied from the design table (including the exact `READER_BUSY` strings), `page_error(status, code, *, page_id, retry_after_seconds, missing_fields, headers, extra, **format_values)` that fills `{placeholders}` identically in both languages, and `notice(code)`
    - Add a comment next to `CATALOG`: Urdu texts are a draft pending native review by Shehar Bano (not in the user-facing text)
    - _Requirements: 8.12, 8.14, 8.18, 8.33, 9.8, 9.9_

  - [x] 3.8 Write the Message_Catalog test
    - `tests/test_message_catalog.py`: `CATALOG` keys equal `ErrorCode` members; `en` and `ur` non-empty after stripping; each `ur` contains a character in U+0600..U+06FF; placeholder names in `en` equal those in `ur`; `READER_BUSY` equals `Reader is busy, try again in a minute` and `ریڈر مصروف ہے، ایک منٹ بعد دوبارہ کوشش کریں`; `page_error` output carries `message`, `message_ur`, optional keys and headers
    - _Requirements: 8.12, 8.18, 8.33, 10.30_

  - [x] 3.9 Build the shared test helpers
    - `tests/helpers/` (package): `FakeReaderFactory` (callable `factory(model)` returning a `FakeReader` named after the model, built from a script `{model: [RawPage | exception, ...]}`, records `calls`, an unscripted extra call raises `AssertionError`), `RecordingSleeper` (no-op, appends each wait to `waits`), image builders `png_bytes`, `jpeg_bytes` (with EXIF orientation) from Pillow with a seed so digests differ, page builders `raw_row` and `raw_page`, `make_env()` context manager building a fresh in-memory engine and session per Hypothesis example, a frozen `Settings` builder pointing at `tmp_path` directories
    - Shared base strategies live in `tests/strategies.py`; later property tests define their own generators in their own module or in `tests/strategies_<area>.py` so parallel tasks never edit the same file
    - Add `tests/test_helpers.py`: unscripted call fails, waits recorded, builders produce decodable distinct images
    - _Requirements: 8.31, 10.2, 10.4, 10.5_

- [x] 4. Refactor ledger-core into services (no behaviour change)
  - [x] 4.1 Extract `services/entry_service.py` and rewire `routers/entries.py`
    - FIRST run the full existing backend suite (`.venv/bin/python -m pytest -q` from `backend/`) and write the pass count down as the "before" count
    - Create `create_entry_record(db, *, customer, amount_paisa, entry_type, entry_date, source, notes, confidence_amount, confidence_type, confidence_date, initial_status)` (up to and including `write_audit`, no commit), `confirm_entry_record(db, entry)` (already-confirmed check, duplicate check for photo-sourced entries, status change, flush, `entry.confirm` audit, `IntegrityError` to `app_error(409, "DUPLICATE_ENTRY", ...)`, no commit), and move `snapshot`, `validate_iso_date`, `is_photo_sourced`, `find_confirmed_duplicate` here
    - `routers/entries.py`: `create_entry` and `confirm_entry` call the service then `db.commit()`, with `db.rollback()` before re-raising `HTTPException`; `unconfirm`, `delete`, `update` import `snapshot` from the service; request and response shapes unchanged
    - Run the full suite again; the count must equal the "before" count
    - _Requirements: 9.13, 9.16, 10.22_

  - [x] 4.2 Extract `services/customer_service.py` and rewire `routers/customers.py`
    - `create_customer_record(db, name, actor)` and `create_alias_record(db, customer, alias)` (raises `ALIAS_ALREADY_EXISTS` as today), no commit; `routers/customers.py` calls them and commits
    - Run the full suite; the count must equal the "before" count from 4.1
    - _Requirements: 9.13, 9.16, 10.22_

  - [x] 4.3 Write tests for the extracted services
    - `tests/test_entry_service.py` and `tests/test_customer_service.py`: service functions do not commit (a rollback removes the Entry, Customer, Alias and their audit records), `DUPLICATE_ENTRY` from `confirm_entry_record` leaves the session usable after rollback, audit records use the existing action types, `write_audit` accepts the new free-string types (`page.upload`, `page.create`, `page.read_failed`, `page_row.create`, `page_row.update`, `page_row.confirm`, `page_row.reject`, `page_row.restore`, `page_row.link_customer`, `import.create`) with record types `page`, `page_row`, `import` and actors `shopkeeper` and `system` only
    - Run the full backend suite and report the "after" count next to the "before" count (after = before + new tests, no failures)
    - _Requirements: 9.13, 9.15, 9.16, 10.22_

- [x] 5. Models and Alembic migration
  - [x] 5.1 Create the four models
    - `models/_ids.py` (`new_id`, `utcnow`), `models/import_batch.py`, `models/page.py`, `models/page_row.py` (per-field columns `<field>_ai|_current|_confidence|_unclear|_raw|_edited`, bbox floats, link status, unique `entry_id`, check constraints, indexes), `models/audit_report.py` (`AuditReportRow`, unique `page_id`, JSON `payload`); legacy `Column(...)` style on `app.database.Base`, string statuses with `CheckConstraint`; register all four in `models/__init__.py`
    - JSON columns are always reassigned, never mutated in place
    - _Requirements: 1.14, 1.15, 1.27, 5.1, 6.6, 6.7, 9.1, 9.14_

  - [x] 5.2 Write model tests
    - `tests/test_page_review_models.py`: defaults, create/read round trip of a Page with rows, constraint violations (bad status, page_number 0, year out of range, duplicate `(page_id, line_number)`, two rows with one `entry_id`, negative amount, bad confidence value), `amount_paisa_*` stored as integers, unique `audit_reports.page_id`, `image_sha256` not unique
    - _Requirements: 1.14, 9.1, 9.14_

  - [x] 5.3 Generate and hand-edit the Alembic revision
    - `alembic revision --autogenerate -m "page review tables"` from `backend/` with `down_revision = "d376991b72f7"`, then review by hand: `upgrade()` creates `import_batches`, `pages`, `page_rows`, `audit_reports` and indexes in order; `downgrade()` drops indexes and tables in reverse; no existing table altered; no PostgreSQL enum types
    - _Requirements: 9.14_

  - [x] 5.4 Write migration tests
    - `tests/test_migrations.py` on file-backed SQLite under `tmp_path` using `alembic.command` and `Config("alembic.ini")`: `upgrade head` on an empty DB creates all eight tables; upgrading a DB holding a Customer and a confirmed Entry keeps them and leaves the new tables empty; `downgrade d376991b72f7` removes only the four new tables and `upgrade head` works again; `compare_metadata` after `upgrade head` reports no model/migration differences
    - _Requirements: 9.14_

- [x] 6. Checkpoint - foundations done
  - Run the full backend suite and the ghost_reader suite. Confirm the ledger-core tests are unchanged and green. Report the backend pass count and the ghost_reader pass count, and the before/after counts from task 4. Ask the user if questions arise.

- [x] 7. Pure cores and their property tests
  - [x] 7.1 Implement `services/row_rules.py`
    - `FIELDS`, a `RowState` protocol/dataclass, `missing_fields` (order: date, customer, amount_paisa, type; `item` never missing; amount null or `<= 0` is missing), `is_complete`, `ineligible_reason` (`ROW_INCOMPLETE`, `CUSTOMER_UNRESOLVED`, `UNCLEAR_FIELD`, `LOW_CONFIDENCE`), `is_eligible`, and `validate_patch` (unknown key, null value, bool, float vs int amount, 1..999,999,999,999 range, ISO date or `ghost_reader.parse_date_text(text, default_year)`, `udhaar`/`jama`, customer 1..200 stripped, item at most 500, empty body) raising `page_error` with the specified codes
    - _Requirements: 1.18, 1.19, 3.6, 3.7, 3.8, 3.9, 3.10, 3.11, 3.12, 3.32, 9.1, 9.2_

  - [x] 7.2 Write unit tests for `row_rules`
    - `tests/test_row_rules.py`: missing-field order, zero and negative amount, link-unresolved customer, eligibility truth table, `ineligible_reason` precedence, every `validate_patch` error code (`INVALID_AMOUNT`, `FLOAT_MONEY_VALUE` for `100.5`, `INVALID_DATE_FORMAT`, `INVALID_ENTRY_TYPE`, `VALIDATION_ERROR`, `NO_FIELDS_TO_UPDATE`), Urdu-digit and Urdu-month dates normalised to ISO
    - _Requirements: 1.18, 1.19, 3.6, 3.7, 3.8, 3.9, 3.10, 3.11, 3.12, 3.32_

  - [x] 7.3 Write property test for edit validation (pure half)
    - **Property 8: Edit validation accepts normalised values and rejects the rest without changing the row**
    - `tests/test_pbt_edit_validation.py`: for any valid amount, type, ISO or Urdu date and in-limit text `validate_patch` returns normalised values; for any float, bool, string amount, 0, over-ceiling, null, impossible date, bad type, empty or over-long text it raises with the specified code
    - **Validates: Requirements 3.6, 3.7, 3.8, 3.9, 3.10, 9.2**

  - [x] 7.4 Implement `services/name_matcher.py`
    - `name_key` (steps 1 to 9 of the design: NFKC, zero-width and tatweel removal, NFD strip of U+064B..U+065F and U+0670 then NFC, letter folding, digit normalisation, casefold, punctuation to space, whitespace collapse, Roman Urdu variant groups on whole tokens, repeat until stable, bounded at 8 passes), `_lev`, `_sim`, `score` (100 only for equal keys, otherwise capped at 99, plain vs token-sorted, length-ratio pruning), `CustomerDirectory.load(db)` and `match()` (ordered status rules, at most 5 candidates, tie order by score, creation time, id; `NewCustomerSuggestion` only when status is `none` and the text is not blank), and `should_auto_link(result)` for the exact-only rule
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 4.6, 4.7, 4.8, 4.9, 4.10, 4.11, 4.12_

  - [x] 7.5 Write property test for Name_Key
    - **Property 1: Name_Key is idempotent and ignores presentation differences**
    - `tests/test_pbt_pr_01_name_key.py` (PBT-PR-1): for any string `name_key(name_key(s)) == name_key(s)`; for any name decorated with zero-width characters, tatweel, diacritics, Arabic letter variants, case changes, punctuation and extra whitespace the key is unchanged; add example tests for the five Roman Urdu variant groups, `alina` untouched, Urdu-digit conversion, and the `آ`/`ؤ` composition cases
    - **Validates: Requirements 4.1, 4.2, 4.3, 4.4**

  - [x] 7.6 Write property test for matching
    - **Property 2: Matching returns bounded, ordered candidates and links only on exact**
    - `tests/test_pbt_pr_02_matching.py` (PBT-PR-2): for any customers (some soft-deleted, some with Aliases) and any written name: at most 5 candidates, one per Customer, none deleted, integer scores 80..100 non-increasing with creation-time ties, `score` equals 100 only for equal keys, status follows the ordered rules, suggestion exactly when status is `none` and text not blank, `should_auto_link` true exactly for `exact`; example tests for a blank/unclear name, the key `"..."`, a cross-script name matching only through an Alias
    - **Validates: Requirements 4.5, 4.6, 4.7, 4.8, 4.9, 4.10, 4.11, 4.12**

  - [x] 7.7 Implement `services/cropping.py`
    - `PixelRect`, `CropResult`, `is_valid_bbox` (finite real numbers only, bool invalid, range 0..1, min <= max), `compute_crop_rect` (full-page cases, 2% padding, floor/ceil outward rounding, at least 1 pixel, grow to `min(32, extent)` around the centre and shift inside the image), `render_crop` (crop, LANCZOS scale so the longer side is exactly 1,600 when larger, convert modes PNG cannot hold to RGB, encode PNG)
    - _Requirements: 2.7, 2.8, 2.9, 2.10, 7.17, 7.18_

  - [x] 7.8 Write property test for crop geometry
    - **Property 4: Crop geometry always yields a valid rectangle that contains a valid box**
    - `tests/test_pbt_pr_03_crop.py` (PBT-PR-3): for any image size 1x1..4000x4000 and any bbox (valid, inverted, out of range, NaN, infinite, bool, full-page) the rectangle is inside the image, at least 1x1, at least `min(32, dimension)` per side, contains `[floor(x_min*W), ceil(x_max*W)]` x `[floor(y_min*H), ceil(y_max*H)]` for a valid non-full-page box, and is the whole image otherwise; rendered crops have longer side at most 1,600 (exactly 1,600 when the source was longer) and decode as PNG; example tests for a CMYK image and a 1x1 image
    - **Validates: Requirements 2.7, 2.8, 2.9, 2.10**

  - [x] 7.9 Implement the pure part of `services/audit_report.py`
    - `PageFacts`, `RowFacts`, `ReportData` and `build_reports(pages, rows, reference_date)`: totals per Page from AI values (computed total, excluded count, difference, status `match`/`mismatch`/`no_written_total`/`not_read`), Auditable_Row filter (non-rejected, valid date, positive amount, valid type, a Customer_Key), Reference_Date (given, else latest auditable date, else `None`), per-key net udhaar and anchor date, Suspicious_Gap rule (positive net, at least 60 days, a row on the reported Page), Duplicate_Line groups over the whole batch, explicit sorting everywhere; no database access in this part
    - _Requirements: 6.7, 6.8, 6.9, 6.10, 6.11, 6.12, 6.13, 6.14, 6.15, 6.16, 6.19_

  - [x] 7.10 Write property test for audit totals
    - **Property 19: Audit totals use integer paisa and the AI values as read**
    - `tests/test_pbt_pr_07_audit_totals.py` (PBT-PR-7): computed total equals the sum of non-null AI amounts, excluded count equals the null count, `difference == written - computed`, all integers, status rules including `no_written_total` and `not_read` (all values null), Current_Value edits never change totals; example test that recomputed numbers equal a stored ghost_reader `ArithmeticFlag`
    - **Validates: Requirements 6.7, 6.8, 6.9**

  - [x] 7.11 Write property test for Suspicious_Gaps
    - **Property 20: A Customer_Key is a Suspicious_Gap exactly when the rule holds**
    - `tests/test_pbt_pr_08_gaps.py` (PBT-PR-8): compare `build_reports` with an independent reference implementation (loop customers, sort rows by date, running balance) for gap membership, `gap_days`, `last_jama_date`, `outstanding_paisa`; empty list and null Reference_Date when there is no auditable row; boundary examples at 59 and 60 days
    - **Validates: Requirements 6.10, 6.11, 6.12, 6.13, 6.14**

  - [x] 7.12 Write property test for Duplicate_Lines
    - **Property 21: Duplicate lines are exact groups and independent of page order**
    - `tests/test_pbt_pr_09_duplicates.py` (PBT-PR-9): groups have two or more occurrences with identical key, amount, type, date and one on the reported Page; no matching pair is missing; occurrences ordered by page number then line number; permuting the Page order does not change the result; rejected rows never appear
    - **Validates: Requirements 6.10, 6.15, 6.16**

- [x] 8. Checkpoint - pure cores done
  - Run the full backend suite. Report the pass count. Ask the user if questions arise.

- [x] 9. Image store and Reader_Gateway
  - [x] 9.1 Implement `services/image_store.py`
    - `ImageNotFoundError`, `ImageStore` protocol (`save`, `load`, `exists`, `delete`), `image_key(page_id, fmt)`, `image_info(data) -> (format, width, height)`, `LocalImageStore` (key regex check, resolved parent must equal the root, atomic temp-then-`os.replace` save, root created on first use)
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.13_

  - [x] 9.2 Write tests for the image store
    - `tests/test_image_store.py`: save/load/exists/delete round trip, missing key raises `ImageNotFoundError`, keys with `..`, slashes, wrong extension or a client-style file name raise `ValueError`, no temp file remains after save, nothing is written outside the root, bytes are stored unchanged
    - _Requirements: 2.1, 2.4_

  - [x] 9.3 Implement `services/reader_gateway.py`
    - `ReaderFactory`, `Sleeper`, `ReadSuccess`, `ReadFailure`, `ERROR_TABLE` (kind to HTTP status, `ErrorCode`, `Retry-After`), and `ReaderGateway.read(image, schema, year)`: a new reader per attempt from `factory(None)` for the primary, `busy` retried up to `busy_retries` with waits from settings through the injected Sleeper, `model_unavailable` ends the primary loop at any attempt, one Fallback_Model attempt (no wait) only after `busy` (retries used up) or `model_unavailable` and only when the stripped fallback is non-blank and differs from the primary name, `ImageError`/`ConfigError` never retried and never fall back, the last primary error always wins, `models_tried` has one entry per model, `model_used` is `result.model or reader name`, failure has `fallback_used=False` and no model used, at most 4 attempts
    - The gateway reads only `exc.kind`; it never reads, logs or returns `message` or `details`; it logs kind, attempts and `models_tried` only
    - _Requirements: 8.7, 8.8, 8.9, 8.10, 8.12, 8.14, 8.19, 8.20, 8.21, 8.22, 8.23, 8.24, 8.25, 8.27, 8.29, 8.30, 8.32_

  - [x] 9.4 Write property test for busy retry
    - **Property 11: Only `busy` is retried, with the configured waits, and attempts are counted**
    - `tests/test_pbt_pr_06_busy_retry.py` (PBT-PR-6): for any primary outcome sequence over success and all eight kinds, `ImageError` and `ConfigError`, with no Fallback_Model: at most 3 calls, a retry only right after `busy`, waits equal the first `n` values of `[2, 6]`, a fresh reader per call, attempts counted; use `FakeReaderFactory` and `RecordingSleeper`
    - **Validates: Requirements 8.7, 8.8, 8.9, 8.10, 8.11**

  - [x] 9.5 Write property test for the fallback sequence
    - **Property 12: With a Fallback_Model, the attempt sequence is fixed by where the primary stops**
    - `tests/test_pbt_pr_14_fallback_sequence.py` (PBT-PR-14): primary `busy` x3 gives exactly primary x3 then fallback x1 with waits `[2, 6]` and none before the fallback; `busy` x(k-1) then `model_unavailable` at attempt k (k in 1..3) gives exactly k primary calls then 1 fallback call with the first k-1 waits; total attempts never exceed 4
    - **Validates: Requirements 8.8, 8.22, 8.29, 8.32**

  - [x] 9.6 Write property test for the fallback restriction
    - **Property 14: The fallback is limited to busy and model_unavailable, and the primary error wins**
    - `tests/test_pbt_pr_16_fallback_restriction.py` (PBT-PR-16): for any primary outcome of `timeout`, `rate_limit`, `authentication`, `network`, `invalid_response`, `too_many_rows`, `ImageError` or `ConfigError` the fallback is never called; for a primary `busy` or `model_unavailable` followed by any fallback failure, the returned error is the primary's last error, `fallback_used` is false, `model_used` is null and `models_tried` lists both names
    - **Validates: Requirements 8.23, 8.27**

  - [x] 9.7 Write property test for fallback gating
    - **Property 15: The fallback is configured only by a non-blank value that differs from the primary**
    - `tests/test_pbt_pr_17_fallback_gating.py` (PBT-PR-17): for any value of `GHOST_READER_FALLBACK_MODEL` (unset, empty, whitespace, padded, equal to the primary before or after stripping, or different) set through `monkeypatch` and `get_settings()`, the fallback is active exactly when the stripped value is non-empty and differs from the primary, the stripped value is the name used, and when inactive the call sequence equals the no-fallback sequence
    - **Validates: Requirements 8.20, 8.21**

  - [x] 9.8 Write example tests for the gateway
    - `tests/test_reader_gateway.py`: every row of the kind-to-error table (status, code, `Retry-After`), unknown kind maps to `READER_UNREACHABLE`, `ConfigError` to `READER_NOT_CONFIGURED`, `ImageError` codes mapped, a `ReadError` whose `message` and `details` properties raise or hold a fake secret proves the gateway never reads them, `models_tried` and `model_used` for primary success and fallback success, a blank reader model name becomes the placeholder used for comparison, fallback equal to the primary makes no second call, `READER_BUSY_RETRIES=0` and `1` settings
    - _Requirements: 8.7, 8.10, 8.12, 8.14, 8.24, 8.25, 8.27, 8.31, 9.4_

- [x] 10. Corrections logger
  - [x] 10.1 Implement `services/corrections_logger.py`
    - `CorrectionLogError`, `CorrectionInput`, `CorrectionsLogger(directory, uuid_factory, clock)` with `write(data, crop_png) -> correction_id`: create the directory, resolve the root and refuse any target whose resolved parent differs, pick a UUID base and regenerate (up to 5 tries) when either `<base>.png` or `<base>.json` exists, write the PNG first (temp file, flush, fsync, `os.link` then unlink, falling back to `os.replace` after an existence check), write the JSON last with exactly the 12 keys (`ensure_ascii=False`, UTF-8, `crop_file` = `<base>.png`), remove the PNG if the JSON write fails, always remove temp files
    - _Requirements: 7.3, 7.4, 7.5, 7.6, 7.7, 7.8, 7.9, 7.10, 7.12, 7.19, 7.20, 7.21, 7.22_

  - [x] 10.2 Write property test for the record round trip
    - **Property 5: Correction_Record JSON round trip**
    - `tests/test_pbt_pr_04_record_roundtrip.py` (PBT-PR-4): for any record (Urdu, Roman Urdu, English, quotes, newlines, integer paisa, nullable `ai_value`, `previous_value`, `model_used`, nested `page` and `row`, `bbox`, `crop_file`, `crop_url`) the parsed file equals the serialised object, Urdu appears unescaped in the file, and the key set is exactly the 12 required keys
    - **Validates: Requirements 7.3, 7.4, 7.5, 7.9**

  - [x] 10.3 Write property test for correction files
    - **Property 6: Correction files are a consistent, collision-safe, contained pair**
    - `tests/test_pbt_pr_18_correction_files.py` (PBT-PR-18): for any write sequence with injected id collisions, PNG failures and JSON failures: every JSON has a same-base PNG that decodes, `crop_file` is `<base>.png` with no leading slash and no `..` and resolves inside the directory, no file is overwritten, no temp file remains, a failed PNG leaves no JSON, a failed JSON leaves no PNG from that operation
    - **Validates: Requirements 7.6, 7.7, 7.8, 7.19, 7.21, 7.22**

  - [x] 10.4 Write unit tests for the logger
    - `tests/test_corrections_logger.py`: directory created when missing, containment refusal for a crafted base, no API key, environment value or image bytes in the JSON, `ai_value` null case, timestamp format `YYYY-MM-DDTHH:MM:SSZ`, existing files untouched after a collision
    - _Requirements: 7.8, 7.10, 7.12, 7.15, 7.22_

- [x] 11. Checkpoint - gateway and storage done
  - Run the full backend suite. Report the pass count. Ask the user if questions arise.

- [x] 12. Pages API (upload, read, get, list, image, crop)
  - [x] 12.1 Create `schemas/page_review.py`
    - `Confidence`, `PageStatus`, `RowStatus`, `LinkStatus`, `FieldState`, `RowFields`, `BBoxRead`, `CustomerLinkRead`, `MatchCandidate`, `NewCustomerSuggestion`, `MatchResult`, `PageRowRead`, `Notice`, `RowEditResponse`, `ArithmeticRead`, `PageRead`, `PageWithRows`, `Paginated`, `RowPatch` (Any-typed fields, `extra="forbid"`), `LinkCustomerBody`, `CreateCustomerBody`, `CustomerActionResponse`, `ConfirmAllRequest`, `SkippedRow`, `ConfirmAllResponse`; money fields are `int`, floats only for bbox coordinates
    - _Requirements: 1.24, 3.2, 3.28, 4.11, 9.1, 9.11_

  - [x] 12.2 Create `app/dependencies.py` (injectable seams)
    - Providers `get_settings` (re-export), `get_image_store`, `get_reader_factory` (`GeminiReader(model=model, timeout_s=settings.reader_timeout_seconds)`; no model literal), `get_sleeper` (`time.sleep`), `get_gateway`, `get_corrections_logger`, `get_session_factory`, and a pagination dependency that parses `limit`/`offset` from raw strings and raises `INVALID_PAGINATION` for anything out of range or not an integer
    - _Requirements: 8.7, 8.9, 8.30, 9.11, 9.12_

  - [x] 12.3 Add the `app_client` fixtures to `tests/conftest.py`
    - `app_client` = `TestClient(app)` with `get_db`, `get_settings`, `get_image_store`, `get_reader_factory`, `get_sleeper`, `get_corrections_logger`, `get_session_factory` overridden to temp directories, `FakeReaderFactory` and `RecordingSleeper`; expose the factory, sleeper, store and settings to tests; existing `db` and `client` fixtures unchanged
    - _Requirements: 8.31, 10.2, 10.4, 10.5_

  - [x] 12.4 Write schema unit tests
    - `tests/test_page_review_schemas.py`: no money field is a float, `RowPatch` keeps raw values (float, bool, null) for `validate_patch`, `Paginated` shape, enum literals
    - _Requirements: 9.1, 9.2_

  - [x] 12.5 Implement `services/row_view.py` (read-only row and page views)
    - `row_read_model(db, page, row, directory)` building `PageRowRead` (fields, `missing_fields`, `complete`, `eligible_for_confirm_all`, link, live match for `proposed` rows, `entry_status`, `crop_url`), `duplicate_entry_ids(db, row)` (confirmed non-deleted Entries with the same customer, amount, type and date, any source, only for complete rows); kept separate from `row_service` so `page_service` and `row_service` do not import each other
    - _Requirements: 3.2, 3.3, 3.5, 3.34_

  - [x] 12.6 Implement `services/page_service.py`
    - `parse_year`, `parse_page_number`, `inspect_upload` (`prepare_image`, `image_info`, `ImageError` code to `ErrorCode`), `store_new_page` (digest lookup and `PAGE_ALREADY_UPLOADED` with `page_id`, `store.save`, insert Page `pending_read`, `page.upload` audit, caller commits), `begin_read` (conditional claim `UPDATE ... WHERE status IN (...)`, `PAGE_NOT_FOUND`/`PAGE_ALREADY_READ`/`PAGE_READ_IN_PROGRESS`), `run_read` (load the stored image, `PAGE_IMAGE_MISSING` becomes a failure, `load_bundled_schema("khata")`, wrapped in `try/finally` that resets the Page to `pending_read` with `INTERNAL_ERROR` on unexpected exceptions), `persist_success` (cell mapping, unclear on type violations, one transaction for rows, `page_row.create`, `page.create` with `model_used`/`fallback_used`/`models_tried`, Customer matching and `auto_exact` links with `page_row.link_customer` by `system`, page fields, arithmetic columns, status), `persist_failure` (`pending_read`, `last_error_code`, `models_tried`, `read_attempts` added, `fallback_used` false, `model_used` null, `page.read_failed` audit, commit), `list_pages`, `get_page`, `page_read_model`
    - No Entry is created and no Balance changes while uploading or reading
    - _Requirements: 1.1, 1.2, 1.4, 1.5, 1.8, 1.9, 1.10, 1.11, 1.12, 1.13, 1.14, 1.15, 1.16, 1.17, 1.18, 1.19, 1.20, 1.21, 1.23, 1.24, 1.27, 2.1, 2.2, 4.9, 4.10, 8.11, 8.13, 8.15, 8.16, 8.17, 8.24, 8.25, 8.27, 8.28_

  - [x] 12.7 Implement `routers/pages.py` (pages part) and register it
    - `POST /pages` (multipart `file`, string form fields `year`, `page_number`, `allow_duplicate` validated by hand), `GET /pages`, `GET /pages/{page_id}`, `POST /pages/{page_id}/read`, `GET /pages/{page_id}/image`, `GET /pages/{page_id}/rows`, `GET /pages/{page_id}/rows/{row_id}`, `GET /pages/{page_id}/rows/{row_id}/crop`; all `def` handlers; image responses carry `Cache-Control: private, no-store` and `X-Content-Type-Options: nosniff`; reader failures commit via `persist_failure` first and then raise `page_error` with `page_id`, `retry_after_seconds` and `Retry-After` per the mapping table; register the router in `main.py`; no `StaticFiles` mount
    - _Requirements: 1.1, 1.3, 1.6, 1.7, 1.24, 1.25, 1.26, 2.5, 2.6, 2.11, 2.12, 2.13, 3.1, 3.4, 8.12, 8.14, 8.15, 8.16, 9.11, 9.17_

  - [x] 12.8 Write integration tests for upload and read
    - `tests/test_pages_upload.py`: upload success (201, rows in order, `ready_for_review`, zero-row page is `reviewed` with warnings, no Entry), `year` and `page_number` passed and stored, `INVALID_YEAR`, `INVALID_PAGE_NUMBER`, `MISSING_REQUIRED_FIELD`, `IMAGE_EMPTY`, `IMAGE_TOO_LARGE` at 10,485,761 bytes (and 10,485,760 accepted), `IMAGE_UNSUPPORTED_FORMAT`, `IMAGE_UNDECODABLE` each with no stored file, no Page and no reader call, `PAGE_ALREADY_UPLOADED` with the existing `page_id` and `allow_duplicate=true`, unclear amount/date/type rows kept with null values and `missing_fields`, `PAGE_NOT_FOUND`
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 1.9, 1.10, 1.11, 1.16, 1.17, 1.18, 1.19, 1.25_

  - [x] 12.9 Write integration tests for reader errors, busy and fallback
    - `tests/test_pages_reader_errors.py`: `READER_BUSY` after 3 busy attempts (503, `Retry-After: 60`, `retry_after_seconds` 60, exact English and Urdu text, `page_id`, waits `[2, 6]`, photo kept, Page `pending_read`, `read_attempts` 3), then a succeeding `POST /pages/{id}/read` without re-upload; busy-then-success on attempt 2 and 3 with `read_attempts`; fallback success after busy x3 and after `model_unavailable` (models called in order, `model_used`, `fallback_used`, `models_tried`); fallback failing too returns the primary's error with `models_tried` of both; every other kind in the mapping table (status, code, header); `ConfigError`; `PAGE_ALREADY_READ`; `PAGE_READ_IN_PROGRESS`; `POST /pages/{id}/read` starts again with the primary model; `page.upload`, `page.create` and `page.read_failed` audit records
    - _Requirements: 1.12, 1.23, 1.27, 8.11, 8.12, 8.13, 8.14, 8.15, 8.16, 8.17, 8.22, 8.24, 8.27, 8.28, 8.31, 10.19_

  - [x] 12.10 Write integration tests for get, list, image and crop endpoints
    - `tests/test_pages_images.py`: `GET /pages/{id}` fields and row counts, image bytes and headers, crop PNG headers, whole-page crop for the full-page fallback, crop 404s (`PAGE_NOT_FOUND`, `ROW_NOT_FOUND`, row of another page), `PAGE_IMAGE_MISSING` when the file is deleted (and no 500), stored image is the EXIF-upright image so boxes apply, no static route under the image directory
    - _Requirements: 1.24, 1.25, 2.2, 2.5, 2.6, 2.8, 2.11, 2.12, 2.13, 3.3_

  - [x] 12.11 Write property test for row creation
    - **Property 10: A ReadResult becomes rows without inventing anything**
    - `tests/test_pbt_row_creation.py`: for any `FakeReader` ReadResult (0 to 200 rows, mixed confidence, unclear cells, zero amounts, with/without arithmetic and warnings, full-page boxes) one Page_Row per ProposedRow with `line_number` 1..n, AI equals Current equals the cell value, unclear cells null with `low`, nothing defaulted, bbox/raw/warnings stored, page fields stored, status rule, `missing_fields` rule, audit records (`page.upload`, `page.create`, one `page_row.create` per row) with the specified actors, no Entry or Customer created, no Balance change, money values are JSON integers
    - **Validates: Requirements 1.13, 1.14, 1.15, 1.16, 1.17, 1.18, 1.20, 1.21, 1.23, 4.13, 5.11, 9.1, 9.15**

  - [x] 12.12 Write property test for upload validation
    - **Property 17: Invalid uploads leave no trace and valid uploads use only generated names**
    - `tests/test_pbt_upload_validation.py`: for any non-image bytes, bad `year`, bad `page_number` or oversize image `POST /pages` answers the specified 4xx code, stores no file, creates no Page and makes no reader call; for any client file name the stored file is `<uuid>.<jpg|png|webp>` and the name never appears in a path (the import half of this property is exercised in task 16)
    - **Validates: Requirements 1.3, 1.6, 1.8, 1.10, 2.1**

  - [x] 12.13 Write property test for failed reads
    - **Property 16: A failed read always leaves a recoverable Page and a mapped error**
    - `tests/test_pbt_failed_read.py`: for every Read_Error_Kind, an unknown kind, `ConfigError`, `ImageError` and an unexpected exception: status and code follow the table, body has `page_id`, `message`, `message_ur`, `Retry-After: 60` exactly for `busy`, `rate_limit`, `timeout`, `network`, Page `pending_read` with `last_error_code` and `models_tried`, image file unchanged, no rows, and a later `POST /pages/{id}/read` with a succeeding reader reads the same Page without a new upload
    - **Validates: Requirements 1.12, 8.12, 8.13, 8.14, 8.15, 8.17**

  - [x] 12.14 Write property test for fallback metadata (page surfaces)
    - **Property 13: Fallback metadata is identical on every surface**
    - `tests/test_pbt_pr_15_fallback_metadata.py` (PBT-PR-15): for any ReadResult from the Fallback_Model after the primary stayed `busy` or raised `model_unavailable`: `model_used`, `fallback_used` true and `models_tried` are equal in the `POST /pages` response, `GET /pages/{id}` and the `page.create` `snapshot_after`; primary success gives the primary name, false and a one-element list; no API key in any value (the Audit_Report and Correction_Record surfaces are added in task 16)
    - **Validates: Requirements 1.27, 8.24, 8.25, 8.26**

  - [x] 12.15 Write property test for pagination (pages half)
    - **Property 26: List endpoints return exact slices and reject bad paging**
    - `tests/test_pbt_pagination.py`: for any set of Pages and any valid `limit`/`offset` and optional `status` filter `GET /pages` returns the correct slice newest first, `total`, echoed `limit` and `offset`, and walking all offsets concatenates to the whole list; for any `limit`/`offset` that is zero, negative, above 200, `1.5`, `abc` or empty the answer is 422 `INVALID_PAGINATION` (the rows half is added in task 14)
    - **Validates: Requirements 1.26, 9.11, 9.12**

- [x] 13. Checkpoint - pages API done
  - Run the full backend suite. Report the pass count. Ask the user if questions arise.

- [x] 14. Review API (edit, confirm, reject, restore, customer link, confirm-all, matches)
  - [x] 14.1 Implement `services/row_service.py` (edit, reject, restore, customer actions)
    - Row lock with `SELECT ... FOR UPDATE`, the status state machine (409 `ROW_ALREADY_CONFIRMED` / `ROW_ALREADY_REJECTED` / `ROW_NOT_REJECTED`), `edit_row` (validate, apply changed fields only in the order date, customer, item, amount_paisa, type, confidence `high`, clear unclear, `edited`, relink and rematch on a `customer` change with the `auto_exact` rule, one `page_row.update` audit per changed field, commit, then render the crop once and write Correction_Records after commit; `CorrectionLogError`, `ImageNotFoundError` and `OSError` are caught, logged without values and returned as a `CORRECTION_LOG_FAILED` notice), `reject_row`, `restore_row`, `recompute_page_status`, `link_customer` (`link`, `save_alias` through `customer_service`, Name_Key rule for `alias_saved`), `create_customer` (`create_new` with default name from the suggestion, 201, `shopkeeper` link); link/create write no Correction_Record
    - _Requirements: 3.6, 3.7, 3.8, 3.9, 3.10, 3.11, 3.12, 3.13, 3.14, 3.15, 3.16, 3.23, 3.24, 3.25, 3.26, 4.9, 4.13, 4.16, 4.17, 4.18, 4.19, 4.20, 4.21, 4.22, 4.23, 7.1, 7.2, 7.11, 7.15, 7.16, 7.17, 7.18, 7.20_

  - [x] 14.2 Add `confirm_row` and `confirm_all` to `services/row_service.py`
    - `confirm_row`: lock, status check, `ROW_INCOMPLETE` with `missing_fields`, `CUSTOMER_NOT_FOUND` for a missing or soft-deleted Customer, `create_entry_record` with Source `page:<page_id>:row<line_number>` and `notes` equal to the item, `confirm_entry_record`, `page_row.confirm` audit, row `confirmed` with `entry_id`, page status recompute, one commit; any `HTTPException` rolls back so no Entry and no audit remains; `confirm_all`: `TOTAL_MISMATCH_UNACKNOWLEDGED` check first, then `proposed` rows in `line_number` order, ineligible rows go to `skipped` with `ineligible_reason`, eligible rows confirm in their own transactions, a failure rolls back and is listed as skipped with its code, loop continues
    - _Requirements: 3.17, 3.18, 3.19, 3.20, 3.21, 3.22, 3.27, 3.28, 3.29, 3.30, 3.31, 3.32, 3.33, 3.34, 1.22, 9.15, 9.16_

  - [x] 14.3 Add the review endpoints and `routers/matches.py`
    - In `routers/pages.py`: `PATCH /pages/{page_id}/rows/{row_id}`, `POST .../confirm`, `.../reject`, `.../restore`, `GET .../customer-matches`, `POST .../customer`, `POST /pages/{page_id}/confirm-all`; new `routers/matches.py` with `GET /customer-matches?name=` (own router so it cannot collide with `/pages/{page_id}`); register `matches` in `main.py`; wrap service calls in `try / except HTTPException: db.rollback(); raise`
    - _Requirements: 3.6, 3.17, 3.23, 3.24, 3.27, 4.14, 4.15, 4.16, 4.17_

  - [x] 14.4 Write integration tests for rows, edits, matches and customer actions
    - `tests/test_review_rows.py`: rows list and get shape (`fields.<name>.current/ai/confidence/unclear/edited`, `crop_url`, `missing_fields`, `complete`, `eligible_for_confirm_all`, link, `entry_id`, `entry_status`), PATCH success and every 422/409/404 code, same-value PATCH is a no-op (200, no audit, no correction), a `customer` edit clears the link and rematches, `GET /customer-matches` and the row-level matches endpoint for `exact`, `probable`, `ambiguous`, `none` (suggestion), unclear name, link with and without `save_alias`, `create_new` (201, default name), `alias_saved` true/false, `CUSTOMER_NOT_FOUND`, `VALIDATION_ERROR` for a bad action, `ROW_ALREADY_*` on customer actions
    - _Requirements: 3.1, 3.2, 3.4, 3.6, 3.11, 3.12, 3.13, 3.14, 3.15, 4.9, 4.10, 4.11, 4.12, 4.14, 4.15, 4.16, 4.17, 4.18, 4.19, 4.20, 4.21, 4.22, 4.23, 9.17_

  - [x] 14.5 Write integration tests for confirm, reject, restore and confirm-all
    - `tests/test_review_confirm.py`: confirm creates the Entry with the specified fields, Source string, notes and confidences and writes `entry.create`, `entry.confirm`, `page_row.confirm`; `ROW_INCOMPLETE` with `missing_fields` and no Entry; `DUPLICATE_ENTRY` created by posting a `page:<id>:row<n>` Entry through `/entries` first (row stays `proposed`, no audit); soft-deleted Customer gives `CUSTOMER_NOT_FOUND`; reject/restore and `ROW_NOT_REJECTED`; page status `reviewed`/`ready_for_review` transitions; `duplicate_of_entry_ids` listed while confirm is still allowed; a later `unconfirm` through ledger-core keeps the row `confirmed` and reports `entry_status`; confirm-all (`confirmed`/`skipped` lists and counts, skip reasons, one failing row does not stop the others, empty result is 200, `TOTAL_MISMATCH_UNACKNOWLEDGED` and acknowledgement); a row with an unclear amount, date or type is `ROW_INCOMPLETE`, not eligible and creates no Entry
    - _Requirements: 3.5, 3.17, 3.18, 3.19, 3.20, 3.21, 3.22, 3.23, 3.24, 3.25, 3.26, 3.27, 3.28, 3.29, 3.30, 3.31, 3.32, 3.34, 10.20_

  - [x] 14.6 Write property test for alias saving
    - **Property 3: Alias saving follows the Name_Key rule**
    - `tests/test_pbt_alias_rule.py`: for any Customer with Aliases, any written text and any `save_alias` flag, `alias_saved` is true and an Alias exists exactly when `save_alias` is true and the Name_Key of the text differs from that of the name and every existing Alias; with `save_alias` false no Alias is created
    - **Validates: Requirements 4.18, 4.19, 4.20**

  - [x] 14.7 Write property test for corrections on edits
    - **Property 7: Corrections follow real changes only**
    - `tests/test_pbt_pr_05_corrections.py` (PBT-PR-5): for any PATCH sequence (valid, repeated, rejected, edits to unclear fields) the number of Correction_Records and `page_row.update` audits equals the number of fields whose Current_Value really changed, each record's `ai_value` equals the field's AI_Value (null when unclear), `previous_value` is the value before that edit, and rejected or no-op requests write nothing
    - **Validates: Requirements 3.13, 3.14, 7.1, 7.2, 7.15**

  - [x] 14.8 Write property test for edit validation (API half)
    - **Property 8: Edit validation accepts normalised values and rejects the rest without changing the row**
    - `tests/test_pbt_edit_validation_api.py`: through `PATCH`, a valid value is stored normalised with confidence `high`, unclear cleared and `edited` true; any invalid value returns 422 with the specified code and leaves the row, the audit table and the corrections directory unchanged
    - **Validates: Requirements 3.6, 3.7, 3.8, 3.9, 3.10, 9.2**

  - [x] 14.9 Write property test for row transitions
    - **Property 9: Row status follows the three allowed transitions and the Page status follows the rows**
    - `tests/test_pbt_pr_13_row_transitions.py` (PBT-PR-13): for any action sequence over edit, confirm, reject, restore, link and create-new only `proposed->confirmed`, `proposed->rejected` and `rejected->proposed` change status; every other action returns 409 with the specified code and changes nothing; after every action a read Page is `reviewed` exactly when no row is `proposed`
    - **Validates: Requirements 3.16, 3.23, 3.24, 3.25, 3.26, 4.23**

  - [x] 14.10 Write property test for atomic confirm
    - **Property 23: Confirm creates exactly the Entry the row describes, or changes nothing**
    - `tests/test_pbt_confirm_atomic.py`: for any Complete_Row confirm creates one confirmed Entry with the row's Current_Values, notes, Source and confidences, stores `entry_id`, sets `confirmed` and writes the three audit records with actor `shopkeeper`; for any failing confirm (missing fields, conflicting confirmed Entry with the same Source, soft-deleted Customer, injected failure during persistence) the response has the specified code, the row stays `proposed`, and Entry and Audit_Record counts are unchanged
    - **Validates: Requirements 1.22, 3.17, 3.18, 3.19, 3.20, 3.21, 3.22, 9.15, 9.16**

  - [x] 14.11 Write property test for confirm-all
    - **Property 24: Confirm-all confirms exactly the Eligible_Rows**
    - `tests/test_pbt_pr_10_confirm_all.py` (PBT-PR-10): for any Page with mixed confidences, unclear fields, link states, missing fields and pre-existing conflicts, confirm-all confirms exactly the rows satisfying an independent Eligible_Row predicate with no conflict; every other `proposed` row is in `skipped` with a reason; a conflicting eligible row is skipped with `DUPLICATE_ENTRY` without stopping others; `confirmed` plus `skipped` list every `proposed` row once; counts match; rejected and confirmed rows untouched; empty result returns 200
    - **Validates: Requirements 3.27, 3.28, 3.29, 3.30, 3.32**

  - [x] 14.12 Write property test for balances
    - **Property 25: Balances equal confirmed entries and nothing else**
    - `tests/test_pbt_pr_11_balances.py` (PBT-PR-11): for any sequence of uploads, reads, edits, links, confirms, rejects, restores and confirm-alls every Customer's Balance equals confirmed `udhaar` minus confirmed `jama` as computed by the Ledger_Engine; `proposed` and `rejected` rows contribute nothing; reading a Page changes no Balance (imports are added in task 16)
    - **Validates: Requirements 1.21, 3.33, 9.3**

  - [x] 14.13 Write property test for pagination (rows half)
    - **Property 26: List endpoints return exact slices and reject bad paging**
    - Extend `tests/test_pbt_pagination.py` with `GET /pages/{id}/rows`: for any rows and valid paging and `status` filter the slice is correct (ordered by `line_number`), `total` is the filtered count, walking offsets concatenates to the whole list, and bad `limit`/`offset` return 422 `INVALID_PAGINATION`
    - **Validates: Requirements 3.1, 9.11, 9.12**

  - [x] 14.14 Write integration tests for the corrections log through the API
    - `tests/test_review_corrections.py`: an edit writes `<uuid>.json` and `<uuid>.png` in the temp Corrections_Dir with `crop_file`, `crop_url`, `model_used`; the Crop_Copy has the same dimensions as the crop endpoint response for the same row; a full-page-fallback row follows the 1,600 pixel rule; deleting the Page_Image leaves the Crop_Copy untouched; a missing Page_Image gives HTTP 200 with the `CORRECTION_LOG_FAILED` notice (English and Urdu), no JSON file and no temp file; a failing logger (read-only directory) gives the same notice; link/create-customer actions write no correction; filling an unclear field writes `ai_value` null
    - _Requirements: 7.1, 7.4, 7.11, 7.15, 7.16, 7.17, 7.18, 7.19, 7.20, 7.23, 10.29_

- [x] 15. Checkpoint - review API done
  - Run the full backend suite. Report the pass count. Ask the user if questions arise.

- [x] 16. Old-register import and audit reports
  - [x] 16.1 Create `schemas/imports.py`
    - `RejectedFile`, `ImportPageRead`, `ImportRead`, `GapRead`, `OccurrenceRead`, `DuplicateRead`, `TotalsRead`, `AuditReportRead`, and the regenerate response model; money fields are `int`
    - _Requirements: 5.12, 6.6, 6.7, 6.13, 6.16_

  - [x] 16.2 Implement batch creation and queries in `services/import_service.py`
    - `create_batch` (reads each file with `read(MAX_IMAGE_BYTES + 1)`, validates, de-duplicates against the database and earlier files by SHA-256, stores immediately so one image is in memory at a time, `page_number` counts stored files from 1, same optional `year`, rejected files reported with position and code, `TOO_MANY_PAGES` above 30, `IMPORT_TOO_LARGE` above 104,857,600 bytes with stored files deleted, `NO_VALID_PAGES` with `rejected_files`, `import.create` and `page.upload` audits, one commit, deletes stored keys on failure), `batch_status`, `batch_counts`, `get_import`
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7, 5.8, 5.12, 5.13, 5.17, 5.18, 5.19_

  - [x] 16.3 Add the runner, drain, recovery and resume to `services/import_service.py`
    - `ImportRunner` protocol, `ThreadImportRunner` (lock plus `_again` flag so no kick is lost, daemon thread, `join`), `InlineImportRunner`, `ManualImportRunner`, `claim_next` (oldest queued Page by batch time, `page_number`, id; conditional update), `drain` (never raises; reader failure uses `persist_failure`; unexpected exception resets the Page to `pending_read` with `INTERNAL_ERROR`; logs ids and exception class only), `maybe_finalize` (calls the audit generator when no Page is `queued` or `reading`), `resume` (requeue `pending_read` and Pages `reading` longer than `STALE_READING_MINUTES`; 202 when any were requeued, 200 when none and the batch is not processing, `IMPORT_IN_PROGRESS` when none and still processing), `recover` (`reading` import Pages to `queued`, single Pages to `pending_read` with `READ_INTERRUPTED`, tolerant of a missing schema)
    - Each Page is read with the same Reader_Gateway, Busy_Retry_Policy and fallback rules as a single upload, and rows are created exactly as in task 12 without confirming anything
    - _Requirements: 5.9, 5.10, 5.11, 5.13, 5.14, 5.15, 5.16, 5.19, 5.20, 8.19_

  - [x] 16.4 Add the database layer to `services/audit_report.py`
    - `generate_for_batch(db, batch, reference_date, clock)`: loads Pages, rows and one `CustomerDirectory` for the batch, builds the `RowFacts` (Customer_Key from the link, an `exact` live match, or `name:<Name_Key>`), calls `build_reports`, and upserts one `audit_reports` row per Page (`revision` 1 on insert, previous + 1 on replace, `generated_at` from the clock, `reference_date` as ISO text, `payload` JSON with integer money); writes only `audit_reports`; Pages not read get `not_read`
    - _Requirements: 6.1, 6.4, 6.5, 6.6, 6.17, 6.18, 6.19_

  - [x] 16.5 Extend `dependencies.py` and the test fixtures
    - Add `get_clock` and `get_import_runner` (process-wide `ThreadImportRunner`) providers; in `tests/conftest.py` add `get_clock` and `get_import_runner` overrides to `app_client` and fixtures for `InlineImportRunner`, `ManualImportRunner` and a stepping clock
    - _Requirements: 5.9, 8.31, 10.2_

  - [x] 16.6 Implement `routers/imports.py`, the audit-report endpoints, and register them
    - `POST /imports` (multipart `files`, optional `year`, 202 with `rejected_files`, `BackgroundTasks` calls `runner.kick()` after the response), `GET /imports/{import_id}`, `POST /imports/{import_id}/resume` (202/200/409), `POST /imports/{import_id}/audit-reports?reference_date=` (`INVALID_DATE_FORMAT` for a non-date, 200); in `routers/pages.py` add `GET /pages/{page_id}/audit-report` (`REPORT_NOT_AVAILABLE` 409); register the imports router in `main.py`
    - _Requirements: 5.1, 5.12, 5.14, 5.15, 5.16, 5.17, 6.2, 6.3, 6.4, 6.5, 9.17_

  - [x] 16.7 Write integration tests for imports
    - `tests/test_imports_api.py`: upload of several files with `InlineImportRunner` (202, `queued` then read pages, `page_number` order, batch `completed`), 30 versus 31 files (`TOO_MANY_PAGES`), total size via a lowered `MAX_IMPORT_BYTES` (`IMPORT_TOO_LARGE`, nothing stored), zero files (`MISSING_REQUIRED_FIELD`), mixed valid/invalid/duplicate files with `rejected_files` positions and codes, `NO_VALID_PAGES`, one corrupt file plus one `pending_read` page keep the others and `resume` completes the batch, `completed_with_errors`, `resume` 202/200/`IMPORT_IN_PROGRESS`, `IMPORT_NOT_FOUND`, `PAGE_READ_IN_PROGRESS` for a `queued` or `reading` Page, `import.create` audit, no Entry created and no row confirmed, fallback and busy rules apply to import pages without an HTTP error
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7, 5.8, 5.9, 5.10, 5.11, 5.12, 5.13, 5.14, 5.15, 5.16, 5.17, 5.18, 5.19, 5.20, 8.19, 10.21_

  - [x] 16.8 Write tests for the worker, recovery and the real thread
    - `tests/test_import_worker.py`: `recover()` turns `reading` import Pages into `queued` and single Pages into `pending_read` with `READ_INTERRUPTED`; `claim_next` is conditional (a second claim of the same Page fails); `drain` never raises and resets a Page on an unexpected exception; stale `reading` handled with a stepping clock; one test with `ThreadImportRunner` over a file-backed SQLite database in `tmp_path` kicks twice quickly, joins with a timeout and asserts every Page was read exactly once and no kick was lost
    - _Requirements: 5.9, 5.10, 5.14, 5.20_

  - [x] 16.9 Write property test for import independence
    - **Property 18: Import pages are independent and batch status follows page statuses**
    - `tests/test_pbt_import_independence.py`: for any batch of 1 to 30 images and any per-page reader outcomes, each Page ends read (`ready_for_review` or `reviewed`) or `pending_read` with `last_error_code` and its photo kept regardless of the others; pages are read in `page_number` order one at a time; batch status is `processing`, `completed` or `completed_with_errors` per the rules; counts sum to the page count; no Entry created and no row confirmed; after `resume` with a succeeding reader every `pending_read` Page is read; for mixed valid/invalid files `rejected_files` lists exactly the invalid positions and only valid files are stored and numbered from 1
    - **Validates: Requirements 5.6, 5.7, 5.8, 5.9, 5.10, 5.12, 5.13, 5.14, 8.19**

  - [x] 16.10 Write property test for report purity
    - **Property 22: Audit_Report generation is pure and deterministic**
    - `tests/test_pbt_pr_12_report_purity.py` (PBT-PR-12): for any Import_Batch, generating or regenerating reports leaves every Entry, Customer, Alias, Page, Page_Row, Row_Status and Balance unchanged, never changes a row because of a Duplicate_Line, increases each `revision` by exactly 1 per regeneration, and produces identical reports for the same Reference_Date except `generated_at` and `revision`
    - **Validates: Requirements 6.4, 6.17, 6.18, 6.19**

  - [x] 16.11 Write integration tests for audit report endpoints
    - `tests/test_audit_report_api.py`: reports generated when the batch finishes, `GET /pages/{id}/audit-report` shape (`page_id`, `page_number`, `import_id`, `revision`, `generated_at`, `reference_date`, `model_used`, `totals`, `suspicious_gaps`, `duplicate_lines`), `REPORT_NOT_AVAILABLE` for a single-upload Page, `not_read` report for a `pending_read` Page and `model_used` null, regeneration increments `revision`, `reference_date` override, invalid `reference_date` gives `INVALID_DATE_FORMAT`, gaps and duplicates use Current_Values while totals use AI values, duplicate lines across Pages listed but no row changed
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5, 6.6, 6.7, 6.8, 6.9, 6.10, 6.17_

  - [x] 16.12 Extend the fallback-metadata property test to reports and corrections
    - **Property 13: Fallback metadata is identical on every surface**
    - Extend `tests/test_pbt_pr_15_fallback_metadata.py`: `model_used` is also equal in the Audit_Report of an imported Page and in every Correction_Record JSON written for that Page, and no API key appears in any of them
    - **Validates: Requirements 1.27, 8.24, 8.25, 8.26**

  - [x] 16.13 Extend the balances property test to imports
    - **Property 25: Balances equal confirmed entries and nothing else**
    - Extend `tests/test_pbt_pr_11_balances.py` so action sequences include imports and resume; reading an import changes no Balance and creates no Entry
    - **Validates: Requirements 5.19, 3.33, 9.3**

- [x] 17. Checkpoint - import and audit done
  - Run the full backend suite. Report the pass count. Ask the user if questions arise.

- [x] 18. Final wiring, end-to-end checks and deployment notes
  - [x] 18.1 Finish `main.py` wiring
    - Add `lifespan` that, when `recover_on_startup` is true, runs `import_service.recover(session_factory)` and `runner.kick()` (wrapped so a missing schema only logs), register `BodySizeLimitMiddleware` with the single-upload and import limits, confirm all three new routers (`pages`, `imports`, `matches`) are included, and confirm no `StaticFiles` mount exists
    - _Requirements: 1.9, 2.13, 5.5, 5.9, 5.14_

  - [x] 18.2 Write tests for lifespan, middleware wiring and route inventory
    - `tests/test_app_wiring.py`: startup recovery runs when enabled and is skipped when `PAGE_REVIEW_RECOVER_ON_STARTUP=false`, an oversize `Content-Length` on `/pages` and `/imports` returns the standard 413 body, the route table contains every endpoint of the design's endpoint table and no static mount, existing ledger-core bodies are unchanged
    - _Requirements: 1.9, 2.13, 5.5, 9.13_

  - [x] 18.3 Write the end-to-end integration test
    - `tests/test_end_to_end.py`: upload a page with a `FakeReader` (including one unclear amount and one `medium` date) -> list rows -> match and link customers (auto exact, shopkeeper link with alias, create new) -> edit the unclear and medium fields -> check the correction JSON and PNG files -> confirm rows and confirm-all -> check Entries, audit records, row states and the Customer's Balance equals the confirmed rows only -> import a small batch and read its audit report
    - _Requirements: 1.1, 3.6, 3.17, 3.27, 3.33, 4.9, 4.16, 4.17, 5.1, 6.2, 7.1, 7.6, 9.3_

  - [x] 18.4 Write the error-code coverage test
    - `tests/test_error_codes_api.py`: parametrised over every `ErrorCode` that has an HTTP status, trigger it through the API and assert `error_code`, `message` and `message_ur` equal the catalog text (placeholders filled) and the optional keys (`page_id`, `retry_after_seconds`, `missing_fields`) where specified; notice codes (`CORRECTION_LOG_FAILED`) and skip reasons are asserted in their own response fields
    - _Requirements: 8.18, 9.8, 9.9, 10.19, 10.30_

  - [x] 18.5 Write property test for secrets and customer data
    - **Property 27: Secrets and customer data never leak**
    - `tests/test_pbt_secrets.py`: for any secret-like string set as `GEMINI_API_KEY` or placed in a `ReadError` message or details, it appears in no response body or header, no Audit_Record snapshot, no Correction_Record file and no captured log line; for any customer name and amount used in a flow, none appears in captured log lines (use `caplog` at DEBUG)
    - **Validates: Requirements 7.10, 8.26, 9.4, 9.7**

  - [x] 18.6 Write privacy and static checks
    - `tests/test_static_checks.py`: no `StaticFiles` or `mount(` in `backend/app`; the ghost_reader default model string (read from `ghost_reader`, never typed in the test as a literal) appears nowhere under `backend/app` and no other `gemini-` model literal does either; no `/tmp` string in `backend/app` or `backend/tests`; no hard-coded key patterns; no analytics or third-party URLs; `requirements.txt` and `pyproject.toml` contain the three pinned entries; `ghost_reader.__all__` names resolve; a migration revision for the four tables exists
    - _Requirements: 2.13, 2.14, 8.30, 9.4, 9.6, 9.18_

  - [x] 18.7 Write the deployment notes in `README.md`
    - Add a "Page review deployment" section: Render free disk is ephemeral so `PAGE_IMAGE_DIR` and `CORRECTIONS_DIR` are lost on restart (database is durable; corrections and regression tests are produced locally; a persistent disk can be mounted by setting the two variables), `WEB_CONCURRENCY=1` because the import worker is one in-process thread, Python 3.12 pinned with `PYTHON_VERSION`, the repository root as the service root so `../ghost_reader` is visible (build `cd backend && pip install -r requirements.txt && alembic upgrade head`, start `cd backend && uvicorn app.main:app --host 0.0.0.0 --port $PORT`), no authentication in single-shopkeeper mode, no CORS configured yet, the Urdu catalog texts pending native review by Shehar Bano, and the list of new environment variable names
    - _Requirements: 7.14, 7.24, 8.33, 9.5_

  - [x] 18.8 Update the ledger-core spec text for page-review
    - In `.kiro/specs/ledger-core/requirements.md` change the Glossary Source example from `photo:page3:row7` to `page:<page_id>:row<n>`; grep `.kiro/specs/ledger-core/` (requirements.md, design.md, tasks.md) for any other `photo:page` occurrence and change it to the same format; text only, no code changes and no checkbox state changes
    - Add a short note and table to the ledger-core requirements.md Glossary listing the Audit_Record action types `page.upload`, `page.create`, `page.read_failed`, `page_row.create`, `page_row.update`, `page_row.confirm`, `page_row.reject`, `page_row.restore`, `page_row.link_customer`, `import.create`, the record types `page`, `page_row`, `import`, the actors `shopkeeper` and `system`, and one line saying these are written by the page-review spec
    - Run `validate_spec_format` on each edited ledger-core file
    - Verify with grep that no `photo:page` remains in the ledger-core spec files
    - _Requirements: 1.22, 1.23, 3.19, 3.23, 3.24, 4.9_

- [x] 19. Final checkpoint - both suites green
  - Run the full backend suite (`.venv/bin/python -m pytest -q` from `backend/`) and the full ghost_reader suite (`.venv/bin/python -m pytest -q` from `ghost_reader/`). Both must be green. Report both pass counts. Ask the user if questions arise.

## Notes

- Every test sub-task in this plan is REQUIRED. No sub-task is marked optional with `*`: every property-based test, unit test and integration test must be written and passing before its parent task is done (Delivery_Rule).
- Report the pass count after each top-level task. The checkpoints (tasks 2, 6, 8, 11, 13, 15, 17, 19) are where the count is stated explicitly, with both suites at tasks 6 and 19. Task 4 reports the "before" and "after" counts of the existing backend suite.
- Backend tests run with `backend/.venv` from `backend/` (`.venv/bin/python -m pytest -q`); ghost_reader tests run with `ghost_reader/.venv` from `ghost_reader/`. Temp files go to `backend/.pytest_tmp` through `--basetemp`; never write to `/tmp`.
- Tests use `FakeReader` only (one per model name through `FakeReaderFactory`), a zero-sleep recording Sleeper, and the offline socket guard. No real network and no real `GEMINI_API_KEY`.
- Property tests use Hypothesis (existing `ghost-khata` profile) and carry the tag `# Feature: page-review, Property N: <title>` plus the `PBT-PR-k` id in the name where Requirement 10 defines one. Properties 8, 13, 25 and 26 are completed in two tasks because their later halves need endpoints built later.
- The main.py error-handler pass-through is done early (task 3.5) because every API test from task 12 needs the extra body keys; task 18 completes lifespan, middleware and inventory checks. Routers are registered in `main.py` by the task that creates them.
- `services/row_view.py` (task 12.5) holds the read-only row views so `page_service` and `row_service` do not import each other.
- Urdu texts in the Message_Catalog are a draft until Shehar Bano (native speaker) reviews them before release.
- The ledger-core spec text updates (Source example `page:<page_id>:row<n>`, new audit action types table) are task 18.8.
- Not in this plan: frontend work, CORS, and authentication.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "1.2"] },
    { "id": 1, "tasks": ["1.3", "1.4", "1.5"] },
    { "id": 2, "tasks": ["3.1", "3.3"] },
    { "id": 3, "tasks": ["3.2"] },
    { "id": 4, "tasks": ["3.4", "3.5", "3.6"] },
    { "id": 5, "tasks": ["3.7", "3.9"] },
    { "id": 6, "tasks": ["3.8"] },
    { "id": 7, "tasks": ["4.1"] },
    { "id": 8, "tasks": ["4.2"] },
    { "id": 9, "tasks": ["4.3"] },
    { "id": 10, "tasks": ["5.1"] },
    { "id": 11, "tasks": ["5.2", "5.3"] },
    { "id": 12, "tasks": ["5.4"] },
    { "id": 13, "tasks": ["7.1", "7.4", "7.7", "7.9"] },
    { "id": 14, "tasks": ["7.2", "7.3", "7.5", "7.6", "7.8", "7.10", "7.11", "7.12"] },
    { "id": 15, "tasks": ["9.1", "9.3", "10.1"] },
    { "id": 16, "tasks": ["9.2", "9.4", "9.5", "9.6", "9.7", "9.8", "10.2", "10.3", "10.4"] },
    { "id": 17, "tasks": ["12.1", "12.2"] },
    { "id": 18, "tasks": ["12.3", "12.4", "12.5"] },
    { "id": 19, "tasks": ["12.6"] },
    { "id": 20, "tasks": ["12.7"] },
    { "id": 21, "tasks": ["12.8", "12.9", "12.10", "12.11", "12.12", "12.13", "12.14", "12.15"] },
    { "id": 22, "tasks": ["14.1"] },
    { "id": 23, "tasks": ["14.2"] },
    { "id": 24, "tasks": ["14.3"] },
    { "id": 25, "tasks": ["14.4", "14.5", "14.6", "14.7", "14.8", "14.9", "14.10", "14.11", "14.12", "14.13", "14.14"] },
    { "id": 26, "tasks": ["16.1"] },
    { "id": 27, "tasks": ["16.2", "16.4"] },
    { "id": 28, "tasks": ["16.3"] },
    { "id": 29, "tasks": ["16.5"] },
    { "id": 30, "tasks": ["16.6"] },
    { "id": 31, "tasks": ["16.7", "16.8", "16.9", "16.10", "16.11", "16.12", "16.13"] },
    { "id": 32, "tasks": ["18.1"] },
    { "id": 33, "tasks": ["18.2", "18.3", "18.4", "18.5", "18.6", "18.7"] },
    { "id": 34, "tasks": ["18.8"] }
  ]
}
```
