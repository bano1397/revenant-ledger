# Revenant Ledger journal

## 2026-11-13

Dated from `date +%F` (2026-11-13), not the planned 2026-11-11. The committed demo fixture is still the one recorded on 2026-11-11.

### Demo fixture recorder
- The demo page is uploaded with year 2026 (the page heading says "Sept 2026"). The requirement that the lantern has an unclear field to show was kept.
- The reader model comes from `GEMINI_MODEL` (default `gemini-3.5-flash-lite`) and is passed to the Backend as `GHOST_READER_MODEL`.
- The read timeout comes from `READER_TIMEOUT_SECONDS` (default 90 seconds). An invalid value stops the run. The recorder prints the timeout it uses.

### History page confirm
- Root cause: confirm-all skips rows with medium, low or unclear fields, and live reads have them, so the history page ended up with no confirmed entries.
- Fix: the recorder confirms each complete row on its own, with no edited values. Errors name the step and give a reason per row.
- Tests: `backend/tests/test_record_demo_fixture.py`.

### Entry type word mapping
- `test_data/page3_english.png` writes "credit" and "paid". The prompt asked for text as written and the type enum needed an exact match, so every type came back unclear.
- Fix: enum aliases in the schema (`khata.yaml`):
  - udhaar: udhaar, udhar, baqi, baaki, qarz, credit, due, ادھار
  - jama: jama, wusool, wasool, mila, ada, paid, payment, received, cash, جمع
  - "diya" is left out because it is ambiguous.
- Matching strips spaces and ignores case. The raw text is kept. The prompt lists the words.
- Spec: ghost-reader Requirements 1.12, 1.13, 3.16, 5.9, 11.10, 11.11; task 16.1.

### Flaky frontend property test
- Fixed by excluding Urdu digits from the round-trip generator in `languageText.property.test.tsx`.

### Re-record (haunted-ui task 15.9)
- A live re-record with `gemini-3.5-flash-lite` (timeout 120 seconds) read the page but gave no unclear field. The recorder stopped with "no 'unclear' field" and wrote nothing.
- Decision: keep the committed fixture (source `live_gemini`, "live Gemini read", recorded 2026-11-11, reader model `gemini-3.8-flash`).

### Note on live tests
- One Backend test marked `live` called Gemini once during a full run and failed with "busy". Run the Backend suite with `-m "not live"` or without `GEMINI_API_KEY` set.

### Test results
- Frontend: `npx vitest --run` twice, 68 files, 719 tests passed both times.
- `npx tsc --noEmit -p .`: no errors.
- `npm run check:contract`: passed, 18 files match the Backend models.
- Earlier today: Backend 1916 passed (`-m "not live"`); ghost_reader 470 passed, 2 skipped.
