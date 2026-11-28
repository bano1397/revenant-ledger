# Bugfix Requirements Document

## Introduction

The offline demo replays a recorded fixture of real Backend responses for the sample page `page3_english` (fictional customers Hamza, Ayesha and Imran). The page heading says "Sept 2026", but the recorded demo page has `year: null`. Its six handwritten dates ("01/09" to "21/09") have no year, so the read leaves every date empty and unclear. The "earlier history" entries were recorded with the year before the recording year (2025). Against the fixture's reference date of 2026-11-11, that gives balances of 436 and 428 days overdue.

What the shopkeeper sees in the demo:
- Every line on the Review screen shows the date as "unclear".
- "Confirm all" offers 0 lines, even after the customer of a line is linked, because each line is still missing its date.
- The Customers screen, the reminder candidates and the reminder text describe debts as more than a year old ("1 ستمبر 2025", 436 days), which does not match a page headed "Sept 2026".

The fix is to re-record the fixture through the Fixture_Recorder with a live Gemini read. Both the demo page and the earlier-history page are uploaded with year 2026. Every value comes from a Backend response. No value is typed in by hand, so the source stays honestly `live_gemini`. Demo tests that hard-code the old 2025 values or the old overdue days are updated to the re-recorded values.

Decisions confirmed with the user:
- Re-record. Do not hand-edit the fixture.
- The recorder must still find review content in the read itself: at least one row with an unresolved customer link. A `low` field or an unclear field is shown with the lantern when present but is not required. If the read has no unresolved link, the recorder stops. It does not make values up.
- Approved: a live read whose only review item is an unresolved customer link is accepted. A later re-record from a real handwritten photo is planned to restore an unclear field for the lantern.
- Customer links on the demo page stay unresolved on purpose. "Confirm all" counts a line only after its customer is linked.
- The earlier history comes from the same photo, so its entries share dates with the demo lines. "Possible duplicate" warnings on linked demo lines are accepted. They are not refusals, because each entry comes from a different page.
- When the live read fails and `--live-only` is not set, the recorder still tries the sample states in order. Under the unresolved-link rule the first sample state (`test_data/day1_results.json`) has an unresolved link, so the recorder writes a fixture labelled `sample_data` / "sample data" to `--out`. It never labels such a fixture as live, and stops without writing when no sample state has an unresolved link. The re-record for this fix uses `--live-only`, so no fallback can replace the live fixture.
- If the live re-record of `page3_english` stops because the read has no unresolved customer link, re-record live from `test_data/page4_messy_mixed.png` with page year 2026. The source stays `live_gemini` and no value is edited by hand.

## Bug Analysis

### Current Behavior (Defect)

1.1 WHEN the demo page is loaded from the recorded fixture THEN the system reports the page `year` as `null`, although the page heading says "Sept 2026" and the recorder's intended page year is 2026

1.2 WHEN the Review screen shows the demo page THEN the system shows the date of every line as "unclear". Each line has `fields.date.current` and `fields.date.ai` null, `unclear: true`, confidence `low`, and only a day/month `raw_text` such as "01/09"

1.3 WHEN the shopkeeper links the customer of a demo line whose amount and type are clear THEN the system still leaves the line out of "Confirm all" with reason ROW_INCOMPLETE, because the date is missing. "Confirm all" offers 0 lines for the whole page

1.4 WHEN the shopkeeper tries to confirm a single demo line THEN the system returns the recorded ROW_INCOMPLETE error with `missing_fields` "date, customer" instead of only the fields really missing

1.5 WHEN the Customers screen, the reminder candidates or a reminder draft show the earlier-history balances THEN the system uses entry dates and `oldest_unpaid_date` values in September 2025 and shows 436 days (Hamza) and 428 days (Imran) overdue

1.6 WHEN the reminder draft or approved reminder for Hamza is shown or shared THEN the system says the oldest debt is from "1 ستمبر 2025" in the message text, the share text and the WhatsApp share link

1.7 WHEN the demo monthly summary is shown THEN the system reports September 2025 (`summary.year` 2025) as the month of the recorded history

### Expected Behavior (Correct)

2.1 WHEN the demo page is loaded from the re-recorded fixture THEN the system SHALL report the page `year` as 2026, as sent by the Backend for an upload with year 2026

2.2 WHEN the Review screen shows the demo page THEN the system SHALL show each line whose handwritten date the live read resolved as an ISO 8601 date in 2026 (for example "01/09" as 2026-09-01). Its confidence SHALL be exactly the value the Backend recorded, with no value typed in by hand. A date the live read could not resolve SHALL stay "unclear"

2.3 WHEN the shopkeeper links the customer of a demo line whose date, amount and type are clear and have confidence `high` THEN the system SHALL count that line in "Confirm all" (`eligible_for_confirm_all` true)

2.4 WHEN the shopkeeper tries to confirm a single demo line whose customer is not linked THEN the system SHALL return the re-recorded ROW_INCOMPLETE error. Its `missing_fields` SHALL list only the fields really missing, which is "customer" when the date was resolved

2.5 WHEN the Customers screen, the reminder candidates or a reminder draft show the earlier-history balances THEN the system SHALL use entry dates and `oldest_unpaid_date` values in 2026. Days overdue SHALL equal the whole days from `oldest_unpaid_date` to the fixture's `reference_date`, which is fewer than 365

2.6 WHEN the reminder draft or approved reminder for Hamza is shown or shared THEN the system SHALL state the oldest debt date in 2026 (for example "1 ستمبر 2026") in the message text, the share text and the WhatsApp share link, as produced by the Backend

2.7 WHEN the demo monthly summary is shown THEN the system SHALL report the recorded history month in 2026 (`summary.year` 2026)

2.8 WHEN the fixture is re-recorded THEN the system SHALL keep `source` as `live_gemini` with `source_label` "live Gemini read" only if the live read succeeded. IF the live read falls back to sample data, or the read has no unresolved customer link, THEN the recorder SHALL stop and report the problem, and the existing fixture SHALL NOT be replaced with a hand-edited one

### Unchanged Behavior (Regression Prevention)

3.1 WHEN the re-recorded fixture is loaded THEN the system SHALL CONTINUE TO hold at least one row with customer link `unresolved`, taken from the read itself (Requirement 20.18). A field with confidence `low` or an unclear field SHALL be shown with the Lantern_Glow when present but SHALL NOT be required

3.2 WHEN the re-recorded fixture is checked THEN the system SHALL CONTINUE TO pass the fixture validation (integer paisa, no secrets, ISO dates for `recorded_on`, `recorded_at` and `reference_date`, honest provenance, a crop asset for every row, the fictional-names sample photo, and only the normalised placeholder phone 920000000)

3.3 WHEN the contract check (`npm run check:contract` from `frontend/`) runs THEN the system SHALL CONTINUE TO find that every response object in the demo fixture and the Mock_Backend data has exactly the keys and types of the real Backend models

3.4 WHEN balances are computed in the demo THEN the system SHALL CONTINUE TO make each balance the sum of its confirmed entries, in integer paisa, with oldest unpaid debts first (FIFO). The amounts SHALL stay the same: Hamza 45000, Imran 128000 and Ayesha 0 paisa

3.5 WHEN days overdue are computed in the demo THEN the system SHALL CONTINUE TO measure them from the fixture's `reference_date` and not from the device clock, and SHALL CONTINUE TO return 0 for a date after the reference date

3.6 WHEN a demo line has an unresolved customer link THEN the system SHALL CONTINUE TO leave it out of "Confirm all" with reason CUSTOMER_UNRESOLVED, and SHALL CONTINUE TO show the customer-resolution panel with the exact-match suggestion

3.7 WHEN a linked demo line has the same customer, amount, type and date as a confirmed earlier-history entry from a different page THEN the system SHALL CONTINUE TO show it as a possible duplicate (`duplicate_of_entry_ids`) without refusing the confirm. The system SHALL CONTINUE TO refuse with DUPLICATE_ENTRY only when the source page and row are also the same

3.8 WHEN the shopkeeper edits a demo line's date THEN the system SHALL CONTINUE TO accept only a real ISO 8601 date, SHALL CONTINUE TO refuse other text with INVALID_DATE_FORMAT, and SHALL CONTINUE TO mark an edited field as confidence `high`, not unclear, edited

3.9 WHEN demo tests that do not depend on the recorded years or overdue days run (`npx vitest run` from `frontend/`) THEN the system SHALL CONTINUE TO pass them unchanged. Tests that assert the old 2025 values or 436/428 days SHALL be updated to the re-recorded values only

3.10 WHEN the demo runs THEN the system SHALL CONTINUE TO make no network call, SHALL CONTINUE TO show UI text in Urdu (right-to-left) and English, and SHALL CONTINUE TO keep the reminder language and direction of the recorded draft

3.11 WHEN the live read fails and `--live-only` is not set THEN the recorder SHALL CONTINUE TO try the sample states in order. WHEN a sample state has lantern content (an unresolved customer link) THEN the recorder SHALL write that fixture to `--out` with `source` `sample_data` and `source_label` "sample data", and SHALL NOT label it as a live read. IF no sample state has lantern content THEN the recorder SHALL stop with RecorderError and write nothing
