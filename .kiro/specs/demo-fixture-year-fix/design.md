# Demo Fixture Year Fix Bugfix Design

## Overview

The offline demo replays `frontend/src/demo/fixtures/demo-fixture.json`, a recording of real Backend responses for the sample page `page3_english` (heading "Sept 2026"). The committed fixture has two year defects:

- The demo page has `"year": null`. Its six day/month dates ("01/09" to "21/09") did not resolve, so every line shows the date as unclear, `missing_fields` is `["date", "customer"]` and "Confirm all" offers 0 lines even after a customer is linked.
- The "earlier history" page was uploaded with `today.year - 1` (2025). Every entry, `oldest_unpaid_date`, the monthly summary and the reminder text sit in September 2025, which gives 436 days (Hamza) and 428 days (Imran) overdue against `reference_date` 2026-11-11.

The fix has three parts:

1. Make the Fixture_Recorder (`frontend/scripts/record-demo-fixture.py`) upload the earlier-history page with `DEMO_PAGE_YEAR` instead of `today.year - 1`. The demo page upload already sends `DEMO_PAGE_YEAR` (added in commit `eb28c28`), but the fixture was never re-recorded after that change.
2. Add a `--live-only` option so the re-record stops with a clear message, and writes nothing, when the live Gemini read fails. Without the option the recorder keeps its fallback: it tries the sample states in order, writes the first with lantern content labelled `sample_data` / "sample data", and stops, writing nothing, when none has lantern content (3.11).
3. Re-record the fixture with a live Gemini read, then update only the demo tests that hard-code the old 2025 values or the 436/428 overdue days. Where possible, the updated tests read the expected values from the fixture instead of repeating them.

No fixture value is typed by hand. `source` stays `live_gemini` because every value comes from a live Backend response.

## Glossary

- **Bug_Condition (C)**: A recorded fixture (or a recorder run producing one) where the demo page year is missing, a day/month date stays unresolved, or a history entry, balance, summary or reminder uses a year other than `DEMO_PAGE_YEAR` (2026).
- **Property (P)**: The demo page year is 2026, resolved dates are ISO dates in 2026 with the Backend's own confidence, history dates are in 2026, and days overdue equal the whole days from `oldest_unpaid_date` to `reference_date` (under 365).
- **Preservation**: Behaviour that must not change: lantern content from the read itself, fixture validation, the contract check, FIFO balances in integer paisa, `reference_date`-based overdue days, the unresolved-link flow, duplicate warnings, edit validation, no network calls, Urdu/English UI, and the recorder's default fallback (try the sample states, write the first with lantern content labelled `sample_data`, stop and write nothing when none has lantern content).
- **Fixture_Recorder**: `frontend/scripts/record-demo-fixture.py`. It drives the real Backend in a temp sandbox and writes the fixture and its assets.
- **`record(sandbox, photo, today)`**: The recorder function (around lines 430 to 624) that uploads the demo page, uploads and confirms the earlier-history page, records reminders and deliberate errors, and returns the fixture parts.
- **`DEMO_PAGE_YEAR`**: Constant 2026 at line 71 of the recorder, the year the shopkeeper would type for a page headed "Sept 2026".
- **`history_year`**: Local variable at line 441 of the recorder, currently `today.year - 1`.
- **`record_fixture(args)`**: The recorder entry point (around lines 750 to 823) that runs the live read, tries the sample states on `LiveReadFailed` (unless `--live-only`; it stops if none has lantern content), checks the result and writes it.
- **Demo_Store / demoTransport / demoFifo**: The frontend modules in `frontend/src/demo/` that serve the fixture offline, recompute balances FIFO and measure days overdue from `reference_date`.
- **Lantern content**: At least one row whose customer link is `unresolved`, taken from the read itself (Requirement 20.18, as amended with the user's approval). A field with confidence `low` or an unclear field gets the Lantern_Glow when present but is not required. Checked by `lantern_gaps` in the recorder and by `validateFixture.ts`.
- **Earlier history**: A second upload of the same photo with `allow_duplicate`, whose rows the recorder links and confirms to create the confirmed entries the demo starts with.

## Bug Details

### Bug Condition

The bug shows up whenever the demo loads the committed fixture. It has two sources. The fixture was recorded at commit `136e044`, before the recorder sent a page year for the demo page, so the reader got `year = None` and could not turn "01/09" into a date. The recorder still uploads the earlier-history page with `today.year - 1`, so a run in 2026 records history in 2025, one year before the page heading.

**Formal Specification:**
```
FUNCTION isBugCondition(fixture)
  INPUT: fixture of type DemoFixture (demo-fixture.json)
  OUTPUT: boolean

  RETURN fixture.page.year != DEMO_PAGE_YEAR
         OR EXISTS row IN fixture.rows WHERE
              row.fields.date.raw_text matches "DD/MM"
              AND row.fields.date.current IS NULL
              AND row.fields.date.raw_text is a real day/month
         OR EXISTS e IN fixture.entries WHERE year(e.entry_date) != DEMO_PAGE_YEAR
         OR EXISTS b IN fixture.balances WHERE b.oldest_unpaid_date IS NOT NULL
              AND year(b.oldest_unpaid_date) != DEMO_PAGE_YEAR
         OR fixture.summary.year != DEMO_PAGE_YEAR
         OR year(fixture.reminder_draft.oldest_unpaid_date) != DEMO_PAGE_YEAR
END FUNCTION

FUNCTION isRecorderBugCondition(today)
  INPUT: today of type date (the recording day)
  OUTPUT: boolean

  // The year sent with the earlier-history upload
  RETURN historyUploadYear(today) != DEMO_PAGE_YEAR      // currently today.year - 1
END FUNCTION
```

`isRecorderBugCondition` is true for every `today` whose year is not 2027, so in practice it is true for every run in 2026.

### Examples

- Line 1 ("01/09 Hamza rice 5kg 1450 udhaar"): expected `fields.date.current = "2026-09-01"` with the Backend's confidence and `missing_fields = ["customer"]`. Actual: `current = null`, `confidence = "low"`, `unclear = true`, `missing_fields = ["date", "customer"]`.
- Linking Hamza on line 1 without editing the date: expected `eligible_for_confirm_all = true`, and "Confirm all" confirms the line. Actual: the line is skipped with `ROW_INCOMPLETE`, and "Confirm all" offers 0 lines for the page.
- Hamza's balance on the Customers screen: expected `oldest_unpaid_date = "2026-09-01"`, days overdue equal to the days from 2026-09-01 to `reference_date` (88 if the fixture is re-recorded on 2026-11-28). Actual: `"2025-09-01"`, 436 days.
- Hamza's reminder text: expected "سب سے پرانا حساب 1 ستمبر 2026 کا ہے". Actual: "1 ستمبر 2025".
- Monthly summary: expected `summary.year = 2026, month = 9`. Actual: `year = 2025`.
- Edge case: a handwritten date the live read cannot resolve even with the year (for example a smudged day). Expected: it stays unclear with `current = null`. This is correct behaviour and is not a bug.
- Edge case: a recorder run before 2026-09-01. The history dates would be after `reference_date`, so days overdue would be 0. A run on or after 2027-09-01 would give 365 days or more. The re-record must happen between 2026-09-01 and 2027-08-31, and in practice soon after the fix.

## Expected Behavior

### Preservation Requirements

**Unchanged Behaviors:**
- The fixture still holds lantern content taken from the read itself: at least one unresolved customer link (3.1). A `low` or unclear field is shown with the Lantern_Glow when present but is not required. If the new read has no unresolved link, `lantern_gaps` makes the recorder stop. It does not invent one.
- `validateFixture.ts` and the recorder's `check_fixture` still pass: integer paisa, no secrets, ISO `recorded_on` / `recorded_at` / `reference_date`, honest provenance, a crop for every row, the fictional-names photo and only the placeholder phone `920000000` (3.2).
- `npm run check:contract` still finds every response object matches the real Backend models (3.3).
- Balances stay the sum of confirmed entries in integer paisa, FIFO, with Hamza 45000, Imran 128000 and Ayesha 0 paisa (3.4).
- Days overdue still come from `reference_date`, not the device clock, and are 0 for a date after it (3.5).
- Unresolved demo lines still skip "Confirm all" with `CUSTOMER_UNRESOLVED` and show the exact-match suggestion (3.6).
- A linked demo line that matches a confirmed history entry from another page still shows `duplicate_of_entry_ids` and still confirms. `DUPLICATE_ENTRY` stays reserved for the same source page and row (3.7).
- Date edits still accept only real ISO dates, refuse other text with `INVALID_DATE_FORMAT`, and mark the field `high`, not unclear, edited (3.8).
- Demo tests that do not depend on the recorded years or overdue days pass unchanged (3.9). This includes `tests/component/demoMode.test.tsx`, `tests/property/demoStore.property.test.ts`, `tests/property/demoTransport.property.test.ts` and `src/demo/validateFixture.test.ts`.
- The demo makes no network call, keeps Urdu (RTL) and English UI text, and keeps the language and direction of the recorded reminder draft (3.10).
- The recorder without `--live-only` keeps its current behaviour (3.11): on `LiveReadFailed` it tries the recorded sample states. Under the unresolved-link rule the first sample state (`test_data/day1_results.json`) has lantern content, so the recorder writes a fixture labelled `sample_data` / "sample data" to `--out` (observed in `test_failed_live_read_without_live_only_falls_back_to_labelled_sample_data`). It never labels it as live, and stops with `RecorderError`, writing nothing, when no sample state has lantern content. The re-record for this fix uses `--live-only`, so this fallback cannot replace the live fixture.
- The demo page upload keeps sending `DEMO_PAGE_YEAR`, without `allow_duplicate`, before any customer exists.

**Scope:**
Only the recorded years and the values derived from them change: page `year`, resolved row dates and their `missing_fields` / eligibility, history `entry_date`, `oldest_unpaid_date`, `days_overdue`, `summary.year`, the reminder date text and its share link, and the recorded `ROW_INCOMPLETE` body. The following are not affected:
- Backend code (`backend/app/**`, `ghost_reader/**`). The Backend already handles a page year correctly.
- Demo_Store, demoTransport and demoFifo source code. `validateFixture.ts` changes only in its lantern-content check (`contentProblems` requires an unresolved link and no longer a `low` or unclear field), matching the amended Requirement 20.18.
- Tests and Mock_Backend data that use their own dates (for example `src/api/schemas.test.ts`, `tests/unit/endpoints.test.ts`, `tests/component/reviewPage.test.tsx`).
- The recorder's other steps: customer creation, linking, per-row confirm, reminder settings, reminder draft/approve, deliberate error calls, asset capture and the honesty checks.

## Hypothesized Root Cause

1. **Stale fixture (confirmed)**: The fixture was committed in `136e044` (2026-11-11) when the recorder still uploaded the demo page with no year ("1. The demo page: no year, so nothing is guessed."). Commit `eb28c28` changed the upload to `DEMO_PAGE_YEAR` but did not re-record. The fixture shows `page.year = null`, `model_used = "gemini-3.8-flash"`, and every date cell with `raw_text` "DD/MM", `current = null`, `confidence = "low"`, `unclear = true`. The Backend passes `page.year` to `gateway.read(image, schema, year)` (`backend/app/services/page_service.py` line 333), which reaches `parse_date_text(text, default_year)` in `ghost_reader/src/ghost_reader/cells.py`. With `default_year = None`, a day/month date cannot resolve.

2. **History year rule (confirmed)**: `record()` sets `history_year = today.year - 1` at line 441 of the recorder and uploads the history page with it at line 454. The docstring (lines 436 to 437) describes "last year's year". This puts every confirmed entry one year before the page heading. Because the earlier history reuses the same photo, its dates should share the heading's year.

3. **Fallback silently replaces a live fixture (design gap for 2.8)**: When the live read fails with a code in `LIVE_FAILURE_CODES`, `record_fixture` tries the sample states and, if one has lantern content, writes a `sample_data` fixture over the live one (lines 787 to 823). Under the amended lantern rule the first sample state has an unresolved link, so a failed live read without `--live-only` would replace the live fixture with a `sample_data` one. For this fix the fixture must stay `live_gemini`, so the re-record needs a way to stop instead.

4. **Lantern content came only from the dates (observed)**: In the old recording every non-date field is `high` and not unclear. The only `low` and unclear fields were the unresolved dates. With dates resolved, the live re-reads of `page3_english` and `page4_messy_mixed` had no `low` or unclear field, and the old `lantern_gaps` stopped the run. Both reads did have an unresolved customer link. The user approved amending Requirement 20.18: a live read whose only review item is an unresolved customer link is accepted, and `low` / unclear fields are shown when present but not required. A later re-record from a real handwritten photo is planned to restore an unclear field for the lantern. If a read has no unresolved link, the run still stops. Values are never edited by hand.

## Correctness Properties

Property 1: Bug Condition - Demo page and history recorded in 2026

_For any_ fixture produced by the fixed Fixture_Recorder from a successful live read (isBugCondition held for the old fixture), the fixture SHALL have `page.year = 2026`. Every row whose handwritten date the read resolved SHALL have an ISO `fields.date.current` in 2026 with exactly the Backend's confidence, and `missing_fields` containing only the fields really missing. Every confirmed entry's `entry_date`, every non-null `oldest_unpaid_date`, `summary.year` and the reminder's `oldest_unpaid_date` SHALL be in 2026. Each `days_overdue` SHALL equal `daysOverdue(oldest_unpaid_date, reference_date)` and be under 365. _For any_ `today`, the earlier-history upload SHALL send year `DEMO_PAGE_YEAR`. _For any_ subset of demo rows linked to their exact-match customer, "Confirm all" SHALL confirm exactly the linked rows whose date, amount and type are clear and `high`. If the live read fails and `--live-only` is given, the recorder SHALL stop with a non-zero exit and write no fixture.

**Validates: Requirements 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8**

Property 2: Preservation - Demo ledger rules and recorder honesty unchanged

_For any_ input where the bug condition does NOT hold (store actions, edits, links, reminder flows, fixture checks and recorder runs not involving the recorded years), the fixed code and re-recorded fixture SHALL produce the same results as before. This covers lantern content from the read, fixture validation and the contract check, balances as the integer-paisa FIFO sum of entries (Hamza 45000, Imran 128000, Ayesha 0), overdue days from `reference_date` (0 for later dates), `CUSTOMER_UNRESOLVED` skips, duplicate warnings without refusal, ISO-only date edits marked `high` and edited, no network calls, Urdu/English text, and the recorder's default fallback when `--live-only` is not given: it tries the sample states in order, writes the first with lantern content labelled `sample_data` / "sample data", and stops with `RecorderError`, writing nothing, when none has lantern content.

**Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.8, 3.9, 3.10, 3.11**

## Fix Implementation

### Changes Required

Assuming our root cause analysis is correct:

**File**: `frontend/scripts/record-demo-fixture.py`

**Function**: `record`

**Specific Changes**:
1. **History year**: Replace `history_year = today.year - 1` (line 441) with the page year, `history_year = DEMO_PAGE_YEAR`, or pass `DEMO_PAGE_YEAR` straight to the history `upload` call (line 454). `today` is still used for `reference_date`.
   - Update the `record` docstring (lines 436 to 437): the history page is the same photo uploaded with `allow_duplicate` and the demo page year.
   - Update the module docstring (around lines 34 to 37) to say both uploads use `DEMO_PAGE_YEAR`.
   - Update the step 2 comment to note that history shares dates with the demo lines, so linked demo lines may show possible duplicates.

**Function**: `build_parser`, `record_fixture`

2. **`--live-only` option**: Add `--live-only` (store_true, help: "stop instead of using sample data when the live read fails; nothing is written"). In `record_fixture`, after the live loop, if `result is None` and `failure is not None` and `args.live_only`, raise `RecorderError` naming `failure.code` and stating that nothing was written. This check must come before `load_sample_states()`.
   - Make `--live-only` and `--sample-only` mutually exclusive: an argparse mutually exclusive group, or a `RecorderError` when both are given.
   - Leave the existing behaviour when `--live-only` is absent.

**File**: `frontend/src/demo/fixtures/demo-fixture.json` and `frontend/src/demo/assets/*`

3. **Re-record (generated, not edited)**: From the repository root, with `GEMINI_API_KEY` set in the environment (never in the repo):
   ```
   backend/.venv/bin/python frontend/scripts/record-demo-fixture.py --yes-fictional --live-only
   ```
   - Accept the output only if the summary says `live_gemini` and the checks pass. If the run stops with lantern content (an unresolved link) missing, re-record live from `test_data/page4_messy_mixed.png` with page year 2026 and source `live_gemini`. If the run stops with a live failure, re-run later. Do not edit values. If it keeps failing, stop and report to the user.
   - After writing, run `--dry-check` and confirm `page.year = 2026`, history dates in 2026, balances Hamza 45000 / Imran 128000 / Ayesha 0. If the amounts differ, the new read differs from the old one. Treat that as a finding to report, not something to patch.

**Files**: `frontend/src/demo/demoFifo.test.ts`, `frontend/src/demo/demoStore.test.ts`, `frontend/src/demo/demoTransport.test.ts`

4. **Update year-dependent demo tests** (only assertions tied to the old 2025 values or 436/428):
   - `demoFifo.test.ts`: replace `daysOverdue("2025-09-01", "2026-11-11") === 436` with a fixture-derived check. For each balance with an `oldest_unpaid_date`, `daysOverdue(b.oldest_unpaid_date, fx.reference_date) === b.days_overdue`, the date is in 2026 and the value is under 365. Keep an arithmetic example on 2026 dates and the "after reference date gives 0" case. Leave the synthetic `entry()` dates (2025-01-01 etc.) unchanged because they do not come from the fixture.
   - `demoStore.test.ts`: change the `makeComplete` default date to a 2026 date after the history (for example `"2026-10-02"`) and the matching `entry_date` and `selectSummary(…, 2026, 10)` assertions. Take Hamza's expected `oldest_unpaid_date` from `fx.balances`. In the duplicate test, use the recorded Hamza udhaar entry's `entry_date` instead of `"2025-09-01"`. In the Imran draft test, take `oldest_unpaid_date` and `days_overdue` from Imran's record in `fx.balances`. In the confirm-all test, use 2026 dates for the patches. Add a test for 2.3: link (without a date edit) a row whose recorded date is resolved and `high` with amount and type `high`. Its `eligible_for_confirm_all` becomes true and "Confirm all" confirms it.
   - `demoTransport.test.ts`: query `summary.getSummary({ year: fx.summary.year, month: fx.summary.month })` and expect year 2026. Change the patch date `"2025-09-01"` to `"2026-09-01"`. The `ROW_INCOMPLETE` assertions already read `missing_fields` from the fixture. Add `expect(recordedMissing).toEqual(["customer"])` when line 1's date resolved.

**Files**: `backend/tests/test_record_demo_fixture.py`, `frontend/tests/recordDemoFixture.test.ts`

5. **Recorder tests**:
   - Backend: assert that the history page created by `record()` has `year == recorder.DEMO_PAGE_YEAR` and that every entry in `parts["entries"]` has `entry_date` starting with "2026", for several `today` values (2026-10-01, 2027-03-15, 2030-01-01). Assert that the demo page has `year == DEMO_PAGE_YEAR` and that its day/month dates resolve to 2026 ISO dates with the fake reader's confidence. Add `--live-only` tests: with `run_live` monkeypatched to raise `LiveReadFailed`, `record_fixture` raises `RecorderError`, does not call `run_sample` and writes nothing at `--out`. Without the flag, the recorder tries every sample state and, since none has lantern content, raises `RecorderError` and writes nothing (3.11). Add a Hypothesis property for `lantern_gaps` (preservation).
   - Frontend: extend the `--help` test to expect `--live-only` in stdout.

## Testing Strategy

### Validation Approach

First, show the bug on the unfixed recorder and the committed fixture with tests that fail. Then apply the recorder change, re-record live, update the year-dependent demo tests, and run the full suites. Verification commands, from `frontend/`: `npx vitest run` and `npm run check:contract`. From `backend/`: `.venv/bin/python -m pytest tests/test_record_demo_fixture.py`.

### Exploratory Bug Condition Checking

**Goal**: Show counterexamples on the UNFIXED recorder and fixture, and confirm or refute the root cause.

**Test Plan**: Write the new fixture-year assertions and the recorder history-year test first. Run them against the committed fixture and the current recorder and observe the failures.

**Test Cases**:
1. **Page year test**: Assert `fx.page.year === 2026` (fails: `null`).
2. **Resolved date test**: Assert line 1 has `fields.date.current === "2026-09-01"` and `missing_fields` `["customer"]` (fails: `null`, `["date", "customer"]`).
3. **Confirm-all after link test**: Link Hamza on line 1 without editing the date, then run "Confirm all" (fails: skipped with `ROW_INCOMPLETE`, 0 confirmed).
4. **History year test (backend)**: Run `record()` with the fake reader and `TODAY = 2026-10-01` and assert the history page `year == 2026` (fails: 2025).
5. **Overdue days test**: Assert every `fx.balances[*].days_overdue < 365` (fails: 436 and 428).
6. **Live-only test (backend)**: `record_fixture` with `--live-only` and a failing live read raises (fails: the flag does not exist).

**Expected Counterexamples**:
- `page.year = null`, dates `null` / `low` / unclear, `missing_fields` `["date", "customer"]`, history `year = 2025`, `days_overdue` 436 and 428.
- If the backend history-year test still fails after the one-line change, the year is set somewhere else (for example `upload` or the Backend), and the root cause must be re-examined.

### Fix Checking

**Goal**: For every input where the bug condition holds, the fixed recorder and re-recorded fixture give the expected behavior.

**Pseudocode:**
```
FOR ALL today IN sample_dates DO
  parts := record_fixed(sandbox_with_fake_reader, photo, today)
  ASSERT historyPage(parts).year = DEMO_PAGE_YEAR
  ASSERT FOR ALL e IN parts.entries: year(e.entry_date) = DEMO_PAGE_YEAR
END FOR

fixture := rerecorded demo-fixture.json
ASSERT fixture.page.year = 2026
FOR ALL row IN fixture.rows WHERE row.fields.date.current IS NOT NULL DO
  ASSERT isIsoDate(row.fields.date.current) AND year(row.fields.date.current) = 2026
END FOR
FOR ALL b IN fixture.balances WHERE b.oldest_unpaid_date IS NOT NULL DO
  ASSERT year(b.oldest_unpaid_date) = 2026
  ASSERT b.days_overdue = daysOverdue(b.oldest_unpaid_date, fixture.reference_date) < 365
END FOR
FOR ALL subset S OF demo rows DO
  store := link each row in S to its exact-match customer
  ASSERT confirmAll(store).confirmed = { r IN S | date, amount, type clear AND high }
END FOR
```

### Preservation Checking

**Goal**: For every input where the bug condition does not hold, the fixed code gives the same result as the original.

**Pseudocode:**
```
FOR ALL input WHERE NOT isBugCondition(input) DO
  ASSERT original(input) = fixed(input)
END FOR
```

**Testing Approach**: Property-based testing is recommended for preservation checking because:
- It generates many test cases automatically across the input domain
- It catches edge cases that manual unit tests might miss
- It provides strong guarantees that behavior is unchanged for all non-buggy inputs

**Test Plan**: Run the existing property suites on the UNFIXED fixture first and record that they pass. Then run them unchanged on the re-recorded fixture. Write the new recorder preservation tests against the unfixed recorder first (they should pass), then keep them after the fix.

**Test Cases**:
1. **Store invariants**: `tests/property/demoStore.property.test.ts` (balances equal the FIFO sum of entries, integer paisa, `days_overdue >= 0`) passes unchanged on the new fixture.
2. **Transport shapes**: `tests/property/demoTransport.property.test.ts` (every response parses against the schemas, no network call) passes unchanged.
3. **Lantern content and validation**: `src/demo/validateFixture.test.ts` (an unresolved link present, a fixture without `low` or unclear fields accepted, a fixture without an unresolved link rejected, other bad fixtures rejected) passes, and `npm run check:contract` passes.
4. **Demo UI flow**: `tests/component/demoMode.test.tsx` (edit, link, confirm, approve with 0 fetch calls and unchanged localStorage) passes unchanged.
5. **Recorder fallback**: Without `--live-only`, a failing live read still makes the recorder try the sample states in order. The first (`test_data/day1_results.json`) has an unresolved link, so it writes a fixture labelled `sample_data` / "sample data" to the temp `--out` and leaves the real fixture untouched (3.11).
6. **`lantern_gaps`**: A Hypothesis property: for any generated rows, `lantern_gaps` reports exactly the missing unresolved link and nothing else (`low` and unclear fields never cause a gap).

### Unit Tests

- Recorder: the history upload year is `DEMO_PAGE_YEAR` for several `today` values. The demo page year is `DEMO_PAGE_YEAR`. `--live-only` stops on `LiveReadFailed` and writes nothing. `--live-only` with `--sample-only` is refused. `--help` lists `--live-only`.
- Demo store and transport: the page year is 2026. Line 1's `missing_fields` is `["customer"]` when its date resolved. The single-row confirm returns the re-recorded `ROW_INCOMPLETE` body. The summary query uses `fx.summary` year and month. The Imran draft takes its date and days from `fx.balances`.
- demoFifo: recorded `days_overdue` equals `daysOverdue(oldest_unpaid_date, reference_date)` and is under 365. A date after the reference date gives 0.

### Property-Based Tests

- fast-check (frontend): for any subset of demo rows linked to their exact-match customer, "Confirm all" confirms exactly the linked rows whose date, amount and type are clear and `high`, and skips the rest with `CUSTOMER_UNRESOLVED` or `ROW_INCOMPLETE` from the recorded `missing_fields`.
- fast-check (frontend): for any sequence of store actions on the re-recorded fixture, balances stay the integer-paisa FIFO sum and days overdue stay within `[0, 365)` for 2026 entries (existing suite plus the upper bound for recorded entries).
- Hypothesis (backend): `lantern_gaps` reports exactly the missing lantern kinds for generated rows (preservation of the stop-instead-of-invent rule).

### Integration Tests

- Full re-record run with `--live-only` against the live Gemini API (manual, needs `GEMINI_API_KEY`), followed by `--dry-check`, `npx vitest run` and `npm run check:contract` from `frontend/`.
- Backend recorder flow with the fake reader (`test_live_shaped_history_page_gives_confirmed_entries`): history rows confirmed, entries in 2026, later steps (errors, reminders) still recorded.
- Demo UI flow (`demoMode.test.tsx`): enter the demo, link and confirm a line, draft and approve Hamza's reminder offline. The reminder text shows the 2026 date from the fixture.
