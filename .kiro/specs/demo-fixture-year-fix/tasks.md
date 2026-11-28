# Implementation Plan

- [x] 1. Write bug condition exploration tests
  - **Property 1: Bug Condition** - Demo page and history recorded in 2026
  - **CRITICAL**: These tests MUST FAIL on the unfixed recorder and the committed fixture. Failure confirms the bug exists
  - **DO NOT attempt to fix the test or the code when it fails**
  - **NOTE**: These tests encode the expected behavior. They validate the fix when they pass after task 3
  - **GOAL**: Surface counterexamples that show the bug exists
  - **Scoped PBT Approach**: The bug is deterministic, so scope the properties to the concrete failing cases: the committed `demo-fixture.json` and the recorder's history upload for a small set of `today` values
  - Bug condition from design: `isBugCondition(fixture)` is true when `fixture.page.year != DEMO_PAGE_YEAR`, or a row's day/month `date.raw_text` has `current = null`, or any `entry_date`, non-null `oldest_unpaid_date`, `summary.year` or `reminder_draft.oldest_unpaid_date` is not in 2026. `isRecorderBugCondition(today)` is true when the history upload year is not `DEMO_PAGE_YEAR` (currently `today.year - 1`)
  - Backend, in `backend/tests/test_record_demo_fixture.py`: a Hypothesis property over `today` drawn from dates such as 2026-10-01, 2027-03-15 and 2030-01-01. Run `record()` with the fake reader and assert the history page `year == recorder.DEMO_PAGE_YEAR` and every `parts["entries"][*].entry_date` starts with "2026". Also assert the demo page has `year == DEMO_PAGE_YEAR` and its day/month dates resolve to 2026 ISO dates with the fake reader's confidence
  - Backend: a test that `record_fixture` with `--live-only` and `run_live` monkeypatched to raise `LiveReadFailed` raises `RecorderError`, does not call `run_sample` and writes nothing at `--out`
  - Frontend, in the demo tests (`frontend/src/demo/demoStore.test.ts`, `demoTransport.test.ts`, `demoFifo.test.ts`): assert `fx.page.year === 2026`; line 1 has `fields.date.current === "2026-09-01"` with the recorded confidence and `missing_fields` `["customer"]`; every non-null `fx.balances[*].oldest_unpaid_date` is in 2026 with `days_overdue === daysOverdue(oldest_unpaid_date, fx.reference_date)` and under 365; `fx.summary.year === 2026`
  - Frontend: link Hamza on line 1 without editing the date, then run "Confirm all". Assert `eligible_for_confirm_all` is true and the line is confirmed (expected behavior 2.3)
  - Run on UNFIXED code: `backend/.venv/bin/python -m pytest tests/test_record_demo_fixture.py` from `backend/` and `npx vitest run src/demo` from `frontend/`
  - **EXPECTED OUTCOME**: Tests FAIL. Expected counterexamples: `page.year = null`; line 1 date `null` / `low` / unclear with `missing_fields` `["date", "customer"]`; history `year = 2025`; `days_overdue` 436 (Hamza) and 428 (Imran); `summary.year = 2025`; "Confirm all" skips line 1 with `ROW_INCOMPLETE`; `--live-only` is an unknown argument
  - If the backend history-year test does not fail with year 2025, the root cause is elsewhere. Stop and re-examine before task 3
  - Document the counterexamples found
  - Mark the task complete when the tests are written, run and the failures are documented
  - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 2.1, 2.2, 2.3, 2.4, 2.5, 2.7, 2.8_

- [x] 2. Write preservation property tests (BEFORE implementing the fix)
  - **Property 2: Preservation** - Demo ledger rules and recorder honesty unchanged
  - **IMPORTANT**: Follow observation-first methodology. Run the UNFIXED code on inputs where the bug condition does not hold and record what it does
  - Observe on unfixed code: `tests/property/demoStore.property.test.ts`, `tests/property/demoTransport.property.test.ts`, `src/demo/validateFixture.test.ts`, `tests/component/demoMode.test.tsx` and `npm run check:contract` all pass on the committed fixture
  - Observe on unfixed code: balances are Hamza 45000, Imran 128000 and Ayesha 0 paisa; `daysOverdue` gives 0 for a date after `reference_date`; unresolved lines skip "Confirm all" with `CUSTOMER_UNRESOLVED`; non-ISO date edits fail with `INVALID_DATE_FORMAT`
  - Backend, in `backend/tests/test_record_demo_fixture.py`: a Hypothesis property for `lantern_gaps`. For any generated rows, it reports exactly the missing unresolved customer link and nothing else (under the amended Requirement 20.18, `low` and unclear fields are not required)
  - Backend: without `--live-only`, a monkeypatched `LiveReadFailed` still makes `record_fixture` fall back to the sample states. Under the amended rule the first sample state (`test_data/day1_results.json`) has an unresolved link, so it writes a fixture labelled `sample_data` / "sample data" to the temp `--out` and leaves the real fixture untouched. With no sample state holding an unresolved link it would raise `RecorderError` and write nothing
  - Frontend: a fast-check property that balances stay the integer-paisa FIFO sum of confirmed entries and `days_overdue >= 0` (existing suite), with the amounts Hamza 45000, Imran 128000 and Ayesha 0 for the recorded entries
  - Run the tests on UNFIXED code
  - **EXPECTED OUTCOME**: Tests PASS. This confirms the baseline behavior to preserve
  - Mark the task complete when the tests are written, run and passing on unfixed code
  - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.8, 3.9, 3.10, 3.11_

- [x] 3. Fix the demo fixture years

  - [x] 3.1 Set the history upload year to `DEMO_PAGE_YEAR` in the recorder
    - In `frontend/scripts/record-demo-fixture.py`, function `record`, replace `history_year = today.year - 1` (line 441) with `history_year = DEMO_PAGE_YEAR`. The upload at line 454 keeps passing `history_year`. `today` is still used for `reference_date`
    - Update the `record` docstring (lines 436 to 437): the history page is the same photo uploaded with `allow_duplicate` and the demo page year
    - Update the module docstring (around lines 34 to 37) to say both uploads use `DEMO_PAGE_YEAR`
    - Update the step 2 comment: history shares dates with the demo lines, so linked demo lines may show possible duplicates
    - Keep the demo page upload as is: `DEMO_PAGE_YEAR`, no `allow_duplicate`, before any customer exists
    - _Bug_Condition: isRecorderBugCondition(today) where historyUploadYear(today) = today.year - 1 != DEMO_PAGE_YEAR_
    - _Expected_Behavior: for any today, the history upload sends DEMO_PAGE_YEAR and every recorded entry_date is in 2026 (Property 1 in design)_
    - _Preservation: other recorder steps (customers, linking, per-row confirm, reminders, deliberate errors, assets, honesty checks) unchanged_
    - _Requirements: 2.5, 2.6, 2.7_

  - [x] 3.2 Add the `--live-only` option to the recorder
    - In `build_parser`, add `--live-only` (store_true, help: "stop instead of using sample data when the live read fails; nothing is written")
    - Make `--live-only` and `--sample-only` mutually exclusive (argparse mutually exclusive group)
    - In `record_fixture`, after the live loop and before `load_sample_states()`: if `result is None` and `failure is not None` and `args.live_only`, raise `RecorderError` naming `failure.code` and stating that nothing was written
    - Leave the default fallback unchanged when `--live-only` is absent
    - _Bug_Condition: live read fails and the fallback silently writes a sample_data fixture over the live one_
    - _Expected_Behavior: with --live-only, the recorder exits non-zero and writes no fixture (Property 1 in design)_
    - _Preservation: without --live-only, LiveReadFailed still makes the recorder try the sample states; it writes the first with lantern content labelled sample_data, and when none has lantern content it raises RecorderError and writes nothing (3.11)_
    - _Requirements: 2.8_

  - [x] 3.3 Re-record the fixture with a live Gemini read
    - From the repository root, with `GEMINI_API_KEY` set in the environment (never written to the repo or printed in logs), run: `backend/.venv/bin/python frontend/scripts/record-demo-fixture.py --yes-fictional --live-only`
    - Accept the output only if the run summary says `live_gemini` and the recorder's checks pass
    - If the `page3_english` live read stops because `lantern_gaps` reports missing lantern content (no row with an unresolved customer link; a `low` or unclear field is no longer required, as approved by the user), re-record live from `test_data/page4_messy_mixed.png` with page year 2026: `backend/.venv/bin/python frontend/scripts/record-demo-fixture.py --yes-fictional --live-only --photo test_data/page4_messy_mixed.png`. Keep source `live_gemini`. Never hand-edit values
    - **STOP AND REPORT** to the user, without writing or editing the fixture, in every other case: the live read fails or falls back, or the page4 read also has no unresolved customer link. A later re-run is allowed. Values are never edited by hand
    - Confirm `git status` shows only `frontend/src/demo/fixtures/demo-fixture.json` and `frontend/src/demo/assets/*` changed by this step
    - _Bug_Condition: isBugCondition(fixture) holds for the committed fixture_
    - _Expected_Behavior: page.year = 2026, resolved dates in 2026 with the Backend's confidence, history dates in 2026, days_overdue under 365, source live_gemini_
    - _Preservation: lantern content comes from the read itself; source stays honest_
    - _Requirements: 2.1, 2.2, 2.4, 2.5, 2.6, 2.7, 2.8, 3.1, 3.2_

  - [x] 3.4 Run `--dry-check` on the re-recorded fixture
    - Run `backend/.venv/bin/python frontend/scripts/record-demo-fixture.py --dry-check` from the repository root
    - Confirm `page.year = 2026`, history `entry_date` values in 2026, and balances Hamza 45000, Imran 128000 and Ayesha 0 paisa
    - If the amounts differ, the new read differs from the old one. Report it to the user as a finding. Do not patch the fixture
    - _Requirements: 2.1, 2.5, 2.8, 3.2, 3.4_

  - [x] 3.5 Update the year-dependent demo tests
    - `frontend/src/demo/demoFifo.test.ts`: replace `daysOverdue("2025-09-01", "2026-11-11") === 436` with a fixture-derived check: for each balance with an `oldest_unpaid_date`, `daysOverdue(b.oldest_unpaid_date, fx.reference_date) === b.days_overdue`, the date is in 2026 and the value is under 365. Keep an arithmetic example on 2026 dates and the "after reference date gives 0" case. Leave the synthetic `entry()` dates unchanged
    - `frontend/src/demo/demoStore.test.ts`: change the `makeComplete` default date to a 2026 date after the history (for example `"2026-10-02"`) with matching `entry_date` and `selectSummary(…, 2026, 10)` assertions. Read Hamza's expected `oldest_unpaid_date` from `fx.balances`. In the duplicate test, use the recorded Hamza udhaar entry's `entry_date` instead of `"2025-09-01"`. In the Imran draft test, read `oldest_unpaid_date` and `days_overdue` from Imran's record in `fx.balances`. Use 2026 dates in the confirm-all patches
    - `frontend/src/demo/demoTransport.test.ts`: query `summary.getSummary({ year: fx.summary.year, month: fx.summary.month })` and expect year 2026. Change the patch date `"2025-09-01"` to `"2026-09-01"`. Keep reading `ROW_INCOMPLETE` `missing_fields` from the fixture, and expect `["customer"]` when line 1's date resolved
    - Change only assertions tied to the old 2025 values or 436/428 days. Do not change tests that do not depend on the recorded years
    - _Expected_Behavior: tests read 2026 values from the re-recorded fixture rather than repeating them_
    - _Preservation: tests not tied to the recorded years pass unchanged (3.9)_
    - _Requirements: 2.3, 2.4, 2.5, 2.7, 3.5, 3.7, 3.9_

  - [x] 3.6 Update the recorder tests
    - `backend/tests/test_record_demo_fixture.py`: keep the history-year, demo-page-year, `--live-only` and `lantern_gaps` tests from tasks 1 and 2. Add a test that `--live-only` together with `--sample-only` is refused. Check `test_live_shaped_history_page_gives_confirmed_entries` still records history rows confirmed, entries in 2026 and the later steps (errors, reminders)
    - `frontend/tests/recordDemoFixture.test.ts`: extend the `--help` test to expect `--live-only` in stdout
    - _Requirements: 2.5, 2.8, 3.1_

  - [x] 3.7 Verify the bug condition exploration tests now pass
    - **Property 1: Expected Behavior** - Demo page and history recorded in 2026
    - **IMPORTANT**: Re-run the SAME tests from task 1. Do NOT write new tests
    - The tests from task 1 encode the expected behavior. When they pass, the expected behavior is satisfied
    - Run `backend/.venv/bin/python -m pytest tests/test_record_demo_fixture.py` from `backend/` and `npx vitest run src/demo` from `frontend/`
    - **EXPECTED OUTCOME**: Tests PASS (confirms the bug is fixed)
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8_

  - [x] 3.8 Verify the preservation tests still pass
    - **Property 2: Preservation** - Demo ledger rules and recorder honesty unchanged
    - **IMPORTANT**: Re-run the SAME tests from task 2. Do NOT write new tests
    - Run the preservation property tests from task 2, `tests/component/demoMode.test.tsx` and `src/demo/validateFixture.test.ts`
    - **EXPECTED OUTCOME**: Tests PASS (confirms no regressions)
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.8, 3.9, 3.10, 3.11_

- [x] 4. Checkpoint - Ensure all tests pass
  - From `frontend/`: run `npx vitest run` and `npm run check:contract`
  - From `backend/`: run `.venv/bin/python -m pytest tests/test_record_demo_fixture.py`
  - Ensure all tests pass. Ask the user if questions arise
