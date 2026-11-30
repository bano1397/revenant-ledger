# Requirements Document

## Introduction

**page-review** is the backend that turns a photo of a handwritten khata page into rows the shopkeeper can review, correct, confirm or reject. It connects the `ghost_reader` package (which reads a page photo using the bundled `khata` schema, `khata.yaml`) to the **ledger-core** data layer (Customer, Alias, Entry, Audit_Record). A page photo becomes Page_Rows, each linked to its page image, bounding box, line number and a crop. Nothing reaches a Customer's Balance until the shopkeeper confirms a row, and a confirmed row becomes a ledger-core Confirmed_Entry.

The spec covers:

1. Page upload and Page_Row creation.
2. Page image storage and Crops.
3. The review API (list, edit, confirm, reject, restore, confirm-all).
4. Customer matching against names and Aliases in Urdu script and Roman Urdu.
5. Old-register import (many pages at once) and a per-page Audit_Report.
6. A Corrections_Log of every AI value the shopkeeper changes.
7. Gemini busy, quota and model-unavailable handling, including the required `ghost_reader` change.
8. Cross-cutting rules and the test strategy.

**Scope.** This spec is backend API only (FastAPI, SQLAlchemy 2.x, SQLite in development, PostgreSQL in production). The frontend is out of scope. Single-shopkeeper mode applies, as in ledger-core.

**Dependencies.** This spec depends on the **ledger-core** spec (implemented in `backend/app`) and the **ghost-reader** spec (implemented in `ghost_reader/src/ghost_reader`). It reuses their glossary terms and does not redefine their behaviour: Customer, Alias, Entry, Proposed_Entry, Confirmed_Entry, Source, Confidence, Balance, Days_Overdue, Audit_Record, Actor, amount_paisa, ISO_8601_Date, FIFO_Allocation (ledger-core); Schema, ReadResult, ProposedRow, Cell, BBox, ArithmeticFlag, ReadError, PageReader, FakeReader (ghost-reader). `ghost_reader` never imports the Revenant Ledger app. The backend imports `ghost_reader` and installs it as an editable dependency in `backend/.venv`.

**Delivery_Rule (test tasks are required).** Every test task produced from this spec, including property-based tests, unit tests and integration tests that the tasks workflow would normally mark optional with `*`, is REQUIRED. The tasks phase SHALL NOT postfix any test sub-task with `*`, and the task executor SHALL implement every test sub-task. A feature task is not done until its tests are written and passing. Python tests for the backend run with `backend/.venv`; tests for `ghost_reader` run with `ghost_reader/.venv`.

**Error code casing.** ALL page-review error codes, warning codes and Message_Catalog keys are UPPER_SNAKE_CASE, consistent with ledger-core (for example `ROW_INCOMPLETE`, `READER_BUSY`, `CORRECTION_LOG_FAILED`). The `ghost_reader` ReadError `kind` values stay lowercase snake_case (`busy`, `model_unavailable`, and so on) because they are the `ghost_reader` vocabulary. A mapping table from Read_Error_Kind to error_code is defined in Requirement 8, criterion 14.

---

## Glossary

- **Page_Review_Service**: The backend component, part of the existing FastAPI app, that implements this spec.
- **Ledger_Engine**: The ledger-core service that owns Customers, Aliases, Entries, Balances and Audit_Records.
- **Ghost_Reader**: The `ghost_reader` Python package, used through its public API (`read_page`, `load_bundled_schema`, `GeminiReader`, `FakeReader`, `ReadError`, `ImageError`, `ConfigError`).
- **Khata_Schema**: The bundled register schema `khata` (`khata.yaml`) with columns `date`, `customer`, `item`, `amount` (integer money), `type` (`udhaar` or `jama`).
- **Reader_Gateway**: The single page-review component that calls `Ghost_Reader.read_page`, applies the Busy_Retry_Policy, and maps ReadError kinds to API errors.
- **Reader_Factory**: A callable `Reader_Factory(model: str | None)` that returns a PageReader for one read attempt with the named model (`None` means the `ghost_reader` default model). In production it returns a `GeminiReader(model=...)`; tests substitute a `FakeReader` per model.
- **Fallback_Model**: The model named by the optional environment variable `GHOST_READER_FALLBACK_MODEL`, used for a single attempt when the primary model stays busy or is unavailable (Requirement 8). It is active only when the value is non-blank after stripping whitespace and differs from the primary model name.
- **Models_Tried**: The ordered list of model names attempted for one read of a Page (one entry per model, not per attempt; the primary first, the Fallback_Model second when it was tried). It never contains an API key.
- **Model_Used**: The name of the model that produced the Page_Rows of a Page (`ReadResult.model`); null while no read has succeeded.
- **Page**: One uploaded photo of one ledger page, with its status, stored image reference, read metadata (including `model_used`, `fallback_used` and `models_tried`) and Page_Rows.
- **Page_Status**: One of `queued`, `reading`, `pending_read`, `ready_for_review`, `reviewed`.
  - `queued`: stored, waiting to be read (import only).
  - `reading`: a read is in progress.
  - `pending_read`: no rows yet because the last read failed; the photo is kept and a read can be retried.
  - `ready_for_review`: at least one Page_Row has Row_Status `proposed`.
  - `reviewed`: no Page_Row has Row_Status `proposed` (this includes a page with zero rows).
- **Page_Image**: The stored image bytes of a Page, in the orientation-corrected form that `Ghost_Reader` sends to the model, so that every bounding box applies to the stored image.
- **Image_Store**: The abstraction that saves, loads and checks existence of Page_Images, with a local-directory implementation configured by `PAGE_IMAGE_DIR`.
- **Page_Row**: One line read from a Page, with five fields (`date`, `customer`, `item`, `amount_paisa`, `type`), a line number, a Bounding_Box, warnings and a Row_Status.
- **Row_Status**: One of `proposed`, `confirmed`, `rejected`.
- **AI_Value**: The value `Ghost_Reader` read for a field. Immutable after the row is created. `null` when the field was unclear.
- **Current_Value**: The value the review API holds for a field. Starts equal to the AI_Value and changes only through a shopkeeper edit.
- **Field_Confidence**: `high`, `medium` or `low` for one field of a Page_Row, from `Ghost_Reader` until the shopkeeper edits that field, then `high`.
- **Unclear_Field**: A field whose Current_Value is `null` (unreadable, never guessed).
- **Missing_Field**: A field name that prevents a Page_Row from becoming an Entry. `date`, `amount_paisa` and `type` are Missing_Fields when null (or when `amount_paisa` is not a positive integer); `customer` is a Missing_Field while the Customer_Link is unresolved. `item` is never a Missing_Field.
- **Complete_Row**: A Page_Row with no Missing_Field.
- **Customer_Link**: The reference from a Page_Row to a Customer. `link_status` is `unresolved`, `auto_exact` (set by the system on an exact match) or `shopkeeper` (chosen or created by the shopkeeper).
- **Eligible_Row**: A Page_Row that confirm-all may confirm: Row_Status `proposed`, Complete_Row, Field_Confidence `high` for `amount_paisa`, `type` and `date`, no Unclear_Field among all five fields, and a resolved Customer_Link.
- **Source_String**: The Entry Source for a confirmed row, `page:<page_id>:row<line_number>`.
- **Bounding_Box**: Four normalised coordinates `x_min`, `y_min`, `x_max`, `y_max`, each in 0..1, as produced by `Ghost_Reader` (`BBox`).
- **Crop**: The sub-image of the Page_Image defined by a Bounding_Box plus Crop_Padding.
- **Crop_Padding**: Extra margin added on every side of a Bounding_Box before cropping: 2% of the page width horizontally and 2% of the page height vertically, clamped to the image.
- **Crop_URL**: The relative path `/pages/{page_id}/rows/{row_id}/crop` at which a Crop is served.
- **Name_Key**: The normalised comparison form of a name produced by the Name_Matcher.
- **Name_Matcher**: The component that normalises names and ranks Matching_Candidates.
- **Matching_Candidate**: An existing, non-deleted Customer proposed as the match for a written name, with an integer `score` from 0 to 100, the matched string, and whether it matched the primary name or an Alias.
- **Match_Status**: One of `exact`, `probable`, `ambiguous`, `none` (rules in Requirement 4).
- **New_Customer_Suggestion**: A suggestion `{"suggestion": "new_customer", "proposed_name": <written name>}` returned when Match_Status is `none` and the written name is not unclear.
- **Import_Batch**: A group of Pages uploaded together in one old-register import request.
- **Audit_Report**: The stored analysis of one Page in an Import_Batch: written total versus computed total, Suspicious_Gaps and Duplicate_Lines.
- **Written_Total**: The page total written on the paper page, as read by `Ghost_Reader` (`ArithmeticFlag.written_total_paisa`), in integer paisa.
- **Computed_Total**: The sum of the AI_Value `amount_paisa` of every Page_Row of the Page that has a readable amount, in integer paisa (the `Ghost_Reader` ArithmeticFlag definition; rows without a readable amount are counted in `excluded_row_count`).
- **Reference_Date**: The date against which Suspicious_Gaps are measured: the request's `reference_date` parameter if given, otherwise the latest date among the Complete_Rows of the Import_Batch.
- **Customer_Key**: The identity used to group rows in an Audit_Report: the linked Customer id, else the id of a candidate with Match_Status `exact`, else `name:<Name_Key of the written name>`.
- **Suspicious_Gap**: A Customer_Key that has at least one row on the reported Page, a positive net udhaar balance within the Import_Batch, and at least 60 days between its anchor date and the Reference_Date (rules in Requirement 6).
- **Duplicate_Line**: A group of two or more non-rejected Complete_Rows in the same Import_Batch with the same Customer_Key, `amount_paisa`, `type` and `date`, on the same Page or on different Pages.
- **Correction_Record**: One JSON file `<base>.json` in the Corrections_Dir describing one shopkeeper edit of one AI-read field, together with its Crop_Copy `<base>.png` in the same directory. The JSON references the PNG through `crop_file`.
- **Crop_Copy**: The PNG file `<base>.png` in the Corrections_Dir holding a copy of the Crop the shopkeeper saw for the edited row (same pixels, same Crop_Padding, minimum size and 1,600 px scale rules as the crop endpoint; for the full-page fallback, the whole Page_Image scaled by the 1,600 px rule), PNG-encoded.
- **Corrections_Dir**: The directory for Correction_Records and Crop_Copies, `backend/corrections/` by default, configurable with `CORRECTIONS_DIR`.
- **Corrections_Logger**: The component that writes Correction_Records and Crop_Copies.
- **Read_Error_Kind**: The `kind` attribute of a `Ghost_Reader` ReadError, in lowercase snake_case: `timeout`, `rate_limit`, `authentication`, `network`, `invalid_response`, `too_many_rows`, `busy`, `model_unavailable`. Each maps to an UPPER_SNAKE_CASE page-review error_code (Requirement 8, criterion 14).
- **Busy_Retry_Policy**: The rule that a read failing with kind `busy` is retried at most 2 times on the same model, after waiting 2 seconds and then 6 seconds, with every other kind never retried.
- **Sleeper**: An injectable function that performs the backoff wait; tests inject a no-op.
- **Message_Catalog**: The table of user-facing messages keyed by `error_code`, each with an English text (`message`) and an Urdu text (`message_ur`).
- **Page_Review_API**: The set of HTTP endpoints defined by this spec.

---

## Requirements

### Requirement 1: Page Upload and Page_Row Creation

**User Story:** As a shopkeeper, I want to photograph a ledger page and get every line back as a row to review, so that I do not retype the page and nothing is saved before I check it.

#### Acceptance Criteria

1. WHEN `POST /pages` receives a multipart request containing an image file part named `file`, THE Page_Review_Service SHALL store the image in the Image_Store, create a Page, read it through the Reader_Gateway using the Khata_Schema, and respond HTTP 201 with the Page and its Page_Rows.
2. WHERE the request includes the form field `year`, THE Page_Review_Service SHALL pass that integer year to `Ghost_Reader.read_page`.
3. IF the form field `year` is not an integer from 1900 to 2100 inclusive, THEN THE Page_Review_Service SHALL return HTTP 422 with error_code `INVALID_YEAR` and create no Page.
4. WHERE the request omits the form field `year`, THE Page_Review_Service SHALL pass no year to `Ghost_Reader.read_page`, so that dates written without a year remain Unclear_Fields.
5. WHERE the request includes the form field `page_number`, THE Page_Review_Service SHALL store that integer, which MUST be 1 or greater, on the Page.
6. IF the form field `page_number` is present and is not an integer of 1 or greater, THEN THE Page_Review_Service SHALL return HTTP 422 with error_code `INVALID_PAGE_NUMBER`.
7. IF the request has no `file` part, THEN THE Page_Review_Service SHALL return HTTP 422 with error_code `MISSING_REQUIRED_FIELD`.
8. IF the image is empty, THEN THE Page_Review_Service SHALL return HTTP 422 with error_code `IMAGE_EMPTY`, store no file, create no Page and make no reader call.
9. IF the image is larger than 10,485,760 bytes, THEN THE Page_Review_Service SHALL return HTTP 413 with error_code `IMAGE_TOO_LARGE`, store no file, create no Page and make no reader call.
10. IF the image is not JPEG, PNG or WebP, or cannot be decoded, THEN THE Page_Review_Service SHALL return HTTP 422 with error_code `IMAGE_UNSUPPORTED_FORMAT` or `IMAGE_UNDECODABLE` respectively, store no file, create no Page and make no reader call.
11. IF the SHA-256 digest of the uploaded bytes equals the digest of an existing Page and the request does not set the form field `allow_duplicate` to `true`, THEN THE Page_Review_Service SHALL return HTTP 409 with error_code `PAGE_ALREADY_UPLOADED` naming the existing page_id, and create no Page.
12. WHEN the Page_Image and the Page record (Page_Status `pending_read`) have been persisted and committed, THE Page_Review_Service SHALL call the Reader_Gateway, so that a failure of the read leaves the photo and the Page recoverable.
13. WHEN the read succeeds, THE Page_Review_Service SHALL create one Page_Row per ProposedRow of the ReadResult, in a single database transaction together with the Page_Status change, and the transaction SHALL leave either all rows and the new Page_Status committed or none of them.
14. THE Page_Review_Service SHALL store for each Page_Row: `line_number` (1..n in order), Row_Status `proposed`, the Bounding_Box, the row warnings, and for each of `date`, `customer`, `item`, `amount_paisa`, `type` the AI_Value, the Current_Value (equal to the AI_Value at creation), the Field_Confidence, the unclear flag and the raw text.
15. THE Page_Review_Service SHALL store on the Page the schema name, the model name (Model_Used, `ReadResult.model`), the ArithmeticFlag values (Written_Total, Computed_Total, difference, mismatch, excluded row count) when present, and the ReadResult warnings.
16. WHEN a read succeeds and the Page has at least one Page_Row, THE Page_Review_Service SHALL set the Page_Status to `ready_for_review`.
17. WHEN a read succeeds and the ReadResult has zero rows, THE Page_Review_Service SHALL set the Page_Status to `reviewed` and return the ReadResult warnings with the Page.
18. IF a Page_Row field is unclear, THEN THE Page_Review_Service SHALL store a null Current_Value, the unclear flag set, Field_Confidence `low` and the raw text, and SHALL list the field as a Missing_Field when it is `date`, `amount_paisa` or `type`.
19. THE Page_Review_Service SHALL keep a Page_Row with an unclear or non-positive `amount_paisa`, `date` or `type` as a Page_Row that needs manual completion, and SHALL create no ledger-core Entry for that row until the shopkeeper has supplied the value and confirmed the row.
20. THE Page_Review_Service SHALL NOT replace a null Current_Value with a default, a value from another row, or the current date.
21. THE Page_Review_Service SHALL NOT create any Entry and SHALL NOT change any Balance while uploading or reading a Page.
22. THE Page_Review_Service SHALL create each Entry Source as the Source_String `page:<page_id>:row<line_number>`, so that ledger-core's photo-sourced rules (status forced to `proposed`, per-field Confidence required, duplicate prevention among Confirmed_Entries keyed on the `page:` prefix) apply unchanged.
23. WHEN a Page is created, THE Page_Review_Service SHALL create an Audit_Record with action_type `page.create`, record_type `page` and actor `shopkeeper`, and for every created Page_Row an Audit_Record with action_type `page_row.create`, record_type `page_row` and actor `system`.
24. WHEN `GET /pages/{page_id}` is requested, THE Page_Review_Service SHALL return the Page including Page_Status, `page_number`, `year`, `import_batch_id`, schema name, model name, `model_used`, `fallback_used`, `models_tried`, arithmetic values, warnings, `last_error_code`, `read_attempts` and the count of Page_Rows per Row_Status.
25. IF a page_id does not exist, THEN THE Page_Review_Service SHALL return HTTP 404 with error_code `PAGE_NOT_FOUND`.
26. WHEN `GET /pages` is requested, THE Page_Review_Service SHALL return Pages newest first, filterable by `status`, using the pagination rules of Requirement 9.
27. THE Page_Review_Service SHALL store `model_used` (Model_Used), `fallback_used` (boolean) and `models_tried` (Models_Tried) on the Page after every read attempt sequence, SHALL return all three in the Page object of `GET /pages/{page_id}` and in the Page object of the `POST /pages` response, and SHALL include all three in the data of the `page.create` Audit_Record (Requirement 8, criteria 24 to 26).

---

### Requirement 2: Page Images and Crops

**User Story:** As a shopkeeper, I want to see the exact piece of the page that a row came from, so that I can check what the reader saw.

#### Acceptance Criteria

1. THE Image_Store SHALL store Page_Images under file names derived only from the Page identifier (a UUID) and the detected image format, and SHALL NOT use any client-supplied file name or path.
2. THE Image_Store SHALL store the orientation-corrected bytes that `Ghost_Reader` sends to the model, so that every Bounding_Box applies to the stored image.
3. THE Image_Store SHALL read its root directory from the environment variable `PAGE_IMAGE_DIR` and SHALL default to a directory under `backend/` that is excluded from version control.
4. THE Image_Store SHALL expose save, load and exists operations behind an interface so that another storage backend can replace the local directory without changing the Page_Review_API.
5. WHEN `GET /pages/{page_id}/image` is requested for an existing Page, THE Page_Review_Service SHALL return the Page_Image with its image content type and the header `Cache-Control: private, no-store`.
6. WHEN `GET /pages/{page_id}/rows/{row_id}/crop` is requested, THE Page_Review_Service SHALL return the Crop of that row as an image with the header `Cache-Control: private, no-store`.
7. THE Page_Review_Service SHALL compute the Crop rectangle from the Bounding_Box plus the Crop_Padding, clamped to the image bounds, rounded outward to whole pixels.
8. IF the Bounding_Box is invalid (a coordinate outside 0..1, a minimum greater than its maximum, or not a number), or is the full-page fallback that `Ghost_Reader` uses for an unknown location, THEN THE Page_Review_Service SHALL return the whole Page_Image as the Crop and SHALL NOT fail.
9. THE Page_Review_Service SHALL return a Crop at least 1 pixel wide and 1 pixel high, and SHALL expand a smaller rectangle around its centre to at least 32 pixels in each dimension, limited to the image size.
10. WHERE the longer side of a Crop exceeds 1,600 pixels, THE Page_Review_Service SHALL scale the Crop down so that its longer side is 1,600 pixels.
11. IF the page_id or the row_id does not exist, or the row does not belong to the page, THEN THE Page_Review_Service SHALL return HTTP 404 with error_code `PAGE_NOT_FOUND` or `ROW_NOT_FOUND` respectively.
12. IF the Page record exists but the Page_Image file is missing from the Image_Store, THEN THE Page_Review_Service SHALL return HTTP 404 with error_code `PAGE_IMAGE_MISSING` and SHALL NOT return HTTP 500.
13. THE Page_Review_Service SHALL serve the Image_Store directory only through the endpoints of this requirement and SHALL NOT mount it as a static file path.
14. THE Page_Review_Service SHALL send Page_Image bytes only to the Ghost_Reader reader call and to the shopkeeper's client in responses to the endpoints of this requirement, and to no other destination.

---

### Requirement 3: Row Review API

**User Story:** As a shopkeeper, I want to check each row against its crop, fix it, and confirm or reject it, and to confirm all the clearly read rows at once, so that only lines I have checked affect balances.

#### Acceptance Criteria

1. WHEN `GET /pages/{page_id}/rows` is requested, THE Page_Review_Service SHALL return Page_Rows ordered by `line_number` ascending, filterable by `status`, using the pagination rules of Requirement 9.
2. THE Page_Review_Service SHALL include in every returned Page_Row: `row_id`, `line_number`, Row_Status, for each of the five fields the Current_Value, AI_Value, Field_Confidence, unclear flag and an `edited` flag, the Bounding_Box, `crop_url`, warnings, `missing_fields`, `complete`, `eligible_for_confirm_all`, the Customer_Link with its Match result (Requirement 4), `entry_id` and `entry_status` (null until confirmed), and `duplicate_of_entry_ids`.
3. THE Page_Review_Service SHALL set `crop_url` to the Crop_URL of the row.
4. WHEN `GET /pages/{page_id}/rows/{row_id}` is requested, THE Page_Review_Service SHALL return the single Page_Row in the same shape.
5. IF a Confirmed_Entry exists with the same customer, `amount_paisa`, type and date as a proposed row, THEN THE Page_Review_Service SHALL list that Entry identifier in `duplicate_of_entry_ids` of the row and SHALL still allow the shopkeeper to confirm the row.
6. WHEN `PATCH /pages/{page_id}/rows/{row_id}` receives any of `date`, `customer`, `item`, `amount_paisa`, `type` for a row with Row_Status `proposed`, THE Page_Review_Service SHALL set the Current_Value of each supplied field, set that field's Field_Confidence to `high`, clear its unclear flag, and return the updated Page_Row.
7. IF `amount_paisa` is supplied and is not an integer from 1 to 999,999,999,999, including a float such as `100.5`, THEN THE Page_Review_Service SHALL return HTTP 422 and change nothing.
8. IF `date` is supplied and is neither an ISO_8601_Date nor text that `Ghost_Reader` can parse to a real calendar date (including Urdu numerals and Urdu month names), THEN THE Page_Review_Service SHALL return HTTP 422 with error_code `INVALID_DATE_FORMAT` and change nothing.
9. IF `type` is supplied and is neither `udhaar` nor `jama`, THEN THE Page_Review_Service SHALL return HTTP 422 with error_code `INVALID_ENTRY_TYPE`.
10. IF `customer` is supplied empty, whitespace only, or longer than 200 characters, or `item` is supplied longer than 500 characters, THEN THE Page_Review_Service SHALL return HTTP 422 with error_code `VALIDATION_ERROR`.
11. IF a supplied field is `null`, THEN THE Page_Review_Service SHALL return HTTP 422, because an edit supplies a value and unreadable fields stay unclear until the shopkeeper supplies one.
12. IF the PATCH body supplies no field, THEN THE Page_Review_Service SHALL return HTTP 422 with error_code `NO_FIELDS_TO_UPDATE`.
13. WHEN a supplied value equals the field's Current_Value, THE Page_Review_Service SHALL leave that field unchanged, SHALL create no Audit_Record and no Correction_Record for it, and SHALL return HTTP 200.
14. WHEN a field changes, THE Page_Review_Service SHALL create one Audit_Record with action_type `page_row.update`, record_type `page_row`, actor `shopkeeper`, and snapshots of the row before and after.
15. WHEN the `customer` text of a row is changed, THE Page_Review_Service SHALL clear any existing Customer_Link and run the Name_Matcher on the new text (Requirement 4).
16. IF a PATCH, confirm, reject or restore request targets a row whose Row_Status does not allow the action, THEN THE Page_Review_Service SHALL return HTTP 409 with error_code `ROW_ALREADY_CONFIRMED`, `ROW_ALREADY_REJECTED` or `ROW_NOT_REJECTED` as applicable, and change nothing.
17. WHEN `POST /pages/{page_id}/rows/{row_id}/confirm` targets a Complete_Row with Row_Status `proposed`, THE Page_Review_Service SHALL, in one database transaction, create a ledger-core Entry, confirm it using the same rules as `POST /entries/{id}/confirm`, set the Row_Status to `confirmed`, store the `entry_id` on the row, and return the Page_Row.
18. THE Page_Review_Service SHALL create the Entry with `customer_id` of the Customer_Link, `amount_paisa`, `entry_type` and `entry_date` from the Current_Values, `notes` equal to the Current_Value of `item` (null when `item` is unclear), Source equal to the Source_String, and `confidence_amount`, `confidence_type`, `confidence_date` equal to the Field_Confidence values of the row.
19. WHEN a row is confirmed, THE Page_Review_Service SHALL create Audit_Records with action_types `entry.create`, `entry.confirm` and `page_row.confirm`, each with actor `shopkeeper`.
20. IF a confirm request targets a row that is not a Complete_Row, THEN THE Page_Review_Service SHALL return HTTP 422 with error_code `ROW_INCOMPLETE` and a `missing_fields` list, and SHALL create no Entry.
21. IF the confirmation would produce a duplicate of an existing Confirmed_Entry under the ledger-core duplicate rule, THEN THE Page_Review_Service SHALL return HTTP 409 with error_code `DUPLICATE_ENTRY` identifying the conflicting entry, and SHALL leave the Row_Status `proposed`, create no Entry and write no Audit_Record.
22. IF the linked Customer no longer exists or is soft-deleted when a row is confirmed, THEN THE Page_Review_Service SHALL return HTTP 404 with error_code `CUSTOMER_NOT_FOUND` and create no Entry.
23. WHEN `POST /pages/{page_id}/rows/{row_id}/reject` targets a row with Row_Status `proposed`, THE Page_Review_Service SHALL set the Row_Status to `rejected`, create no Entry, and create an Audit_Record with action_type `page_row.reject` and actor `shopkeeper`.
24. WHEN `POST /pages/{page_id}/rows/{row_id}/restore` targets a row with Row_Status `rejected`, THE Page_Review_Service SHALL set the Row_Status to `proposed` and create an Audit_Record with action_type `page_row.restore` and actor `shopkeeper`.
25. WHEN the last `proposed` row of a Page is confirmed or rejected, THE Page_Review_Service SHALL set the Page_Status to `reviewed`.
26. WHEN a row is restored on a Page with Page_Status `reviewed`, THE Page_Review_Service SHALL set the Page_Status to `ready_for_review`.
27. WHEN `POST /pages/{page_id}/confirm-all` is requested, THE Page_Review_Service SHALL confirm every Eligible_Row of the Page, each in its own transaction following criteria 17 to 19, and SHALL NOT confirm any other row.
28. THE Page_Review_Service SHALL return from confirm-all HTTP 200 with the lists `confirmed` (row ids) and `skipped` (row id and reason code for every `proposed` row that was not confirmed), plus the counts of both.
29. IF confirming one Eligible_Row fails (for example `DUPLICATE_ENTRY`), THEN THE Page_Review_Service SHALL list that row in `skipped` with the error_code as reason and SHALL continue with the remaining Eligible_Rows.
30. WHEN confirm-all is requested and no Eligible_Row remains, THE Page_Review_Service SHALL return HTTP 200 with an empty `confirmed` list.
31. IF the Page has `mismatch` true in its arithmetic values and the confirm-all body does not contain `acknowledge_total_mismatch` set to `true`, THEN THE Page_Review_Service SHALL return HTTP 409 with error_code `TOTAL_MISMATCH_UNACKNOWLEDGED` and confirm nothing.
32. THE Page_Review_Service SHALL NOT confirm a row with Field_Confidence `medium` or `low` for `amount_paisa`, `type` or `date`, or with any Unclear_Field, or with an unresolved Customer_Link, through confirm-all.
33. WHEN a Page_Row is confirmed, rejected or left proposed, THE Page_Review_Service SHALL leave every Customer's Balance equal to the Balance computed by the Ledger_Engine from Confirmed_Entries only, with no adjustment outside Entry records.
34. WHEN an Entry created by this requirement is later unconfirmed or soft-deleted through ledger-core endpoints, THE Page_Review_Service SHALL keep the Row_Status `confirmed` and report the current state of the Entry in `entry_status`.

---

### Requirement 4: Customer Name Matching and Resolution

**User Story:** As a shopkeeper, I want the name written on each line matched to my existing customers, including different spellings, so that the right person is credited without creating duplicates.

#### Acceptance Criteria

1. THE Name_Matcher SHALL produce the Name_Key of a name by applying these steps in order: Unicode NFKC normalisation; removal of zero-width characters (U+200B to U+200D, U+2060, U+FEFF, U+200E, U+200F) and tatweel (U+0640); removal of Arabic and Urdu diacritics (U+064B to U+065F, U+0670); folding of Arabic letter forms to their Urdu forms (`ي` and `ى` to `ی`, `ك` to `ک`, `ه` to `ہ`, `أ` and `إ` to `ا`); conversion of Arabic-Indic and Extended Arabic-Indic digits to ASCII digits; case folding; replacement of punctuation by a space; collapse of repeated whitespace; trimming.
2. THE Name_Matcher SHALL give two names the same Name_Key when they differ only in zero-width characters, diacritics, tatweel, the Arabic-versus-Urdu letter forms listed in criterion 1, letter case, punctuation or whitespace.
3. THE Name_Matcher SHALL give the same Name_Key to each of these Roman Urdu variant groups: {`muhammad`, `mohammad`, `muhammed`, `mohamed`}, {`hussain`, `hussein`, `husain`}, {`ahmed`, `ahmad`}, {`ali`, `aly`}, {`khan`, `khaan`}.
4. THE Name_Matcher SHALL be idempotent: the Name_Key of a Name_Key equals that Name_Key.
5. THE Name_Matcher SHALL compare a written name only with names and Aliases of existing, non-deleted Customers, and SHALL match across scripts (Urdu script to Roman Urdu) only through stored Aliases.
6. THE Name_Matcher SHALL assign each Customer a `score` that is an integer from 0 to 100: 100 when the Name_Key of the written name equals the Name_Key of the Customer's name or of one of its Aliases, otherwise a similarity score computed from the Name_Keys, taking the highest score over the Customer's name and Aliases.
7. THE Name_Matcher SHALL return at most 5 Matching_Candidates, each with a score of 80 or more, one per Customer, ordered by score descending and then by Customer creation time ascending.
8. THE Name_Matcher SHALL set Match_Status as follows, evaluating the rules in this order: `ambiguous` when two or more Customers have score 100; `exact` when exactly one Customer has score 100; `ambiguous` when the top two Customers both have a score of 80 or more and differ by 10 points or fewer; `probable` when the top Customer has a score from 80 to 99 and is more than 10 points ahead of the second; `none` when no Customer has a score of 80 or more.
9. WHEN the Match_Status of a row is `exact` at the time the row is created or its `customer` text is edited, THE Page_Review_Service SHALL set the Customer_Link to that Customer with `link_status` `auto_exact` and create an Audit_Record with action_type `page_row.link_customer` and actor `system`.
10. WHEN the Match_Status is `probable`, `ambiguous` or `none`, THE Page_Review_Service SHALL leave the Customer_Link `unresolved`, so that no ambiguous or probable match is linked automatically.
11. WHEN the Match_Status is `none` and the written name is not unclear, THE Page_Review_Service SHALL return a New_Customer_Suggestion whose `proposed_name` is the written text trimmed of surrounding whitespace.
12. IF the written name is unclear, THEN THE Page_Review_Service SHALL return Match_Status `none`, no candidates and no New_Customer_Suggestion.
13. THE Page_Review_Service SHALL NOT create a Customer unless the shopkeeper sends the request in criterion 17.
14. WHEN `GET /pages/{page_id}/rows/{row_id}/customer-matches` is requested, THE Page_Review_Service SHALL compute the Match_Status, the Matching_Candidates and the New_Customer_Suggestion against the Customers existing at that moment.
15. WHEN `GET /customer-matches?name=<text>` is requested, THE Page_Review_Service SHALL return the same result shape for the supplied text, without reading or changing any row.
16. WHEN `POST /pages/{page_id}/rows/{row_id}/customer` receives `{"action": "link", "customer_id": <id>}` for a row with Row_Status `proposed`, THE Page_Review_Service SHALL set the Customer_Link to that Customer with `link_status` `shopkeeper` and create an Audit_Record with action_type `page_row.link_customer` and actor `shopkeeper`.
17. WHEN `POST /pages/{page_id}/rows/{row_id}/customer` receives `{"action": "create_new", "name": <text>}` (name defaults to the New_Customer_Suggestion), THE Page_Review_Service SHALL create the Customer using the Ledger_Engine customer rules and audit, link the row to it with `link_status` `shopkeeper`, and return HTTP 201.
18. WHERE the request of criterion 16 or 17 includes `"save_alias": true`, THE Page_Review_Service SHALL store the written customer text of the row as an Alias of the linked Customer using the Ledger_Engine alias rules and audit, unless the Name_Key of the written text equals the Name_Key of the Customer's name or of one of its existing Aliases.
19. WHEN an Alias is saved or skipped under criterion 18, THE Page_Review_Service SHALL report `alias_saved` as `true` or `false` in the response.
20. THE Page_Review_Service SHALL save an Alias only when the request sets `save_alias` to `true`.
21. IF the `customer_id` of a link request does not exist or is soft-deleted, THEN THE Page_Review_Service SHALL return HTTP 404 with error_code `CUSTOMER_NOT_FOUND`.
22. IF the `action` of the request is neither `link` nor `create_new`, or `name` is empty or whitespace only, THEN THE Page_Review_Service SHALL return HTTP 422.
23. IF a customer request targets a row whose Row_Status is not `proposed`, THEN THE Page_Review_Service SHALL return HTTP 409 with error_code `ROW_ALREADY_CONFIRMED` or `ROW_ALREADY_REJECTED`.

---

### Requirement 5: Old-Register Import

**User Story:** As a shopkeeper with years of paper registers, I want to upload many old pages at once and have them processed one by one, so that one bad photo or a busy reader does not lose the rest.

#### Acceptance Criteria

1. WHEN `POST /imports` receives a multipart request with one or more image parts named `files`, THE Page_Review_Service SHALL create an Import_Batch, store every valid image, create one Page per valid image with Page_Status `queued`, and respond HTTP 202 with the Import_Batch.
2. THE Page_Review_Service SHALL accept at most 30 files and at most 104,857,600 bytes in total per import request, and SHALL accept each file up to the 10,485,760 byte image limit.
3. IF the request contains zero files, THEN THE Page_Review_Service SHALL return HTTP 422 with error_code `MISSING_REQUIRED_FIELD`.
4. IF the request contains more than 30 files, THEN THE Page_Review_Service SHALL return HTTP 422 with error_code `TOO_MANY_PAGES` and create no Import_Batch.
5. IF the total request size exceeds 104,857,600 bytes, THEN THE Page_Review_Service SHALL return HTTP 413 with error_code `IMPORT_TOO_LARGE` and create no Import_Batch.
6. IF an individual file fails image validation (empty, over 10,485,760 bytes, unsupported format, undecodable) or has the same SHA-256 digest as an existing Page or an earlier file in the request, THEN THE Page_Review_Service SHALL skip that file, report it in the response list `rejected_files` with its position in the request and an error_code, and continue with the other files.
7. IF every file in the request is rejected, THEN THE Page_Review_Service SHALL return HTTP 422 with error_code `NO_VALID_PAGES`, listing `rejected_files`, and create no Import_Batch.
8. THE Page_Review_Service SHALL assign `page_number` 1, 2, 3 and so on in the order of the files in the request, counting only stored files, and SHALL record the same optional `year` (Requirement 1, criteria 2 to 4) for every Page of the batch.
9. WHEN an Import_Batch has been created, THE Page_Review_Service SHALL read its Pages one at a time in `page_number` order in a background task, using the Reader_Gateway and the Busy_Retry_Policy for each Page.
10. THE Page_Review_Service SHALL process each Page independently, so that a failure while reading one Page leaves that Page in Page_Status `pending_read` with its `last_error_code`, keeps its Page_Image, and does not stop, roll back or alter any other Page of the batch.
11. WHEN a Page of a batch is read successfully, THE Page_Review_Service SHALL create its Page_Rows exactly as in Requirement 1, criteria 13 to 20, and SHALL NOT confirm any Page_Row automatically.
12. WHEN `GET /imports/{import_id}` is requested, THE Page_Review_Service SHALL return the batch status, the counts of Pages per Page_Status, and for each Page its `page_id`, `page_number`, Page_Status and `last_error_code`.
13. THE Page_Review_Service SHALL report the batch status as `processing` while any Page is `queued` or `reading`, as `completed` when every Page is `ready_for_review` or `reviewed`, and as `completed_with_errors` when no Page is `queued` or `reading` and at least one Page is `pending_read`.
14. WHEN `POST /imports/{import_id}/resume` is requested and at least one Page is `pending_read`, or `reading` for longer than 10 minutes, THE Page_Review_Service SHALL set those Pages to `queued`, process them as in criterion 9 and respond HTTP 202.
15. WHEN `POST /imports/{import_id}/resume` is requested and no Page is `pending_read` or stale `reading`, THE Page_Review_Service SHALL respond HTTP 200 and change nothing.
16. IF `POST /imports/{import_id}/resume` is requested while the batch is `processing` and no Page is stale, THEN THE Page_Review_Service SHALL return HTTP 409 with error_code `IMPORT_IN_PROGRESS`.
17. IF an import_id does not exist, THEN THE Page_Review_Service SHALL return HTTP 404 with error_code `IMPORT_NOT_FOUND`.
18. WHEN an Import_Batch is created, THE Page_Review_Service SHALL create an Audit_Record with action_type `import.create`, record_type `import` and actor `shopkeeper`.
19. THE Page_Review_Service SHALL NOT create any Entry, change any Row_Status, or change any Balance as part of an import.
20. WHILE a Page is `reading`, THE Page_Review_Service SHALL reject a second concurrent read of the same Page with HTTP 409 and error_code `PAGE_READ_IN_PROGRESS`.

---

### Requirement 6: Import Audit Report

**User Story:** As a shopkeeper importing an old register, I want a report for each page that shows where the written total disagrees, who has been owing for a long time, and which lines repeat, so that I know where to look first.

#### Acceptance Criteria

1. WHEN an Import_Batch reaches `completed` or `completed_with_errors`, THE Page_Review_Service SHALL generate and store an Audit_Report for every Page of the batch that has been read, and SHALL store for every other Page an Audit_Report whose totals status is `not_read`.
2. WHEN `GET /pages/{page_id}/audit-report` is requested for a Page whose Audit_Report exists, THE Page_Review_Service SHALL return the stored Audit_Report.
3. IF the Page has no stored Audit_Report, THEN THE Page_Review_Service SHALL return HTTP 409 with error_code `REPORT_NOT_AVAILABLE`.
4. WHEN `POST /imports/{import_id}/audit-reports` is requested, THE Page_Review_Service SHALL regenerate the Audit_Reports of the batch from the current Page_Row data, replace the stored reports, increase each report's `revision` by 1 and respond HTTP 200.
5. THE Page_Review_Service SHALL accept an optional `reference_date` (ISO_8601_Date) on regeneration, and SHALL return HTTP 422 with error_code `INVALID_DATE_FORMAT` when it is not a real calendar date.
6. THE Audit_Report SHALL contain: `page_id`, `page_number`, `import_id`, `revision`, `generated_at`, `reference_date`, `model_used` (null when the Page is not read), `totals`, `suspicious_gaps` and `duplicate_lines`.
7. THE Audit_Report `totals` SHALL contain `written_total_paisa`, `computed_total_paisa`, `difference_paisa`, `excluded_row_count` and a `status`, all money values as integers in paisa.
8. THE Page_Review_Service SHALL compute `computed_total_paisa` as the Computed_Total, `difference_paisa` as `written_total_paisa` minus `computed_total_paisa`, and SHALL use the AI_Values as read, so that the totals compare the paper page with what the reader saw.
9. THE Audit_Report `totals.status` SHALL be `match` when the difference is 0, `mismatch` when the difference is not 0, `no_written_total` when the Page has no Written_Total (and `written_total_paisa` and `difference_paisa` are null), and `not_read` when the Page is `pending_read`, `queued` or `reading`.
10. THE Page_Review_Service SHALL base `suspicious_gaps` and `duplicate_lines` on the Current_Values of the non-rejected Complete_Rows of all read Pages of the Import_Batch.
11. THE Page_Review_Service SHALL compute, per Customer_Key, the net udhaar balance in paisa as the sum of `udhaar` amounts minus the sum of `jama` amounts dated on or before the Reference_Date, and the anchor date as the date of the latest `jama` on or before the Reference_Date, or the date of the earliest `udhaar` when the customer has no `jama`.
12. THE Audit_Report SHALL list a Customer_Key as a Suspicious_Gap when it has at least one row on the reported Page, its net udhaar balance is greater than 0 and the number of days from the anchor date to the Reference_Date is 60 or more.
13. THE Audit_Report SHALL give for each Suspicious_Gap: `customer_key`, `display_name` (the linked Customer's name or the written name), `customer_id` (null when unlinked), `gap_days`, `last_jama_date` (null when none) and `outstanding_paisa`.
14. IF the Import_Batch has no Complete_Row, THEN THE Page_Review_Service SHALL set the Reference_Date to null and return empty `suspicious_gaps`.
15. THE Audit_Report SHALL list a Duplicate_Line group when two or more non-rejected Complete_Rows of the Import_Batch share the same Customer_Key, `amount_paisa`, `type` and `date`, and at least one of those rows is on the reported Page.
16. THE Audit_Report SHALL give for each Duplicate_Line group the shared Customer_Key, `amount_paisa`, `type` and `date`, and the list of occurrences with `page_id`, `page_number`, `line_number` and `row_id`, ordered by `page_number` and then `line_number`.
17. THE Page_Review_Service SHALL present Duplicate_Lines as information for the shopkeeper and SHALL NOT delete, merge, reject or confirm any row because of a Duplicate_Line.
18. THE Audit_Report generation SHALL be pure analysis: it SHALL NOT create or modify any Entry, Customer, Alias, Page_Row or Balance.
19. WHEN the same data is analysed twice with the same Reference_Date, THE Page_Review_Service SHALL produce Audit_Reports that are identical except for `generated_at` and `revision`.

---

### Requirement 7: Corrections Log

**User Story:** As the product owner, I want every correction the shopkeeper makes to an AI-read value saved together with a copy of its crop image, so that reading quality can be measured and corrections can later be turned into regression tests even after the page images are deleted, without exposing customer data.

#### Acceptance Criteria

1. WHEN a PATCH on a Page_Row changes the Current_Value of a field, THE Corrections_Logger SHALL write one Correction_Record for that field.
2. THE Corrections_Logger SHALL write no Correction_Record when the supplied value equals the field's Current_Value, when the request is rejected, or when the row is not edited.
3. THE Correction_Record SHALL be a UTF-8 JSON object with the keys `correction_id`, `page`, `row`, `field`, `ai_value`, `corrected_value`, `previous_value`, `bbox`, `crop_file`, `crop_url`, `model_used` and `corrected_at` (the timestamp).
4. THE Corrections_Logger SHALL set `page` to an object `{"page_id": <page_id>, "page_number": <page_number or null>}`, `row` to an object `{"row_id": <row_id>, "line_number": <line_number>}`, `crop_file` to the path of the Crop_Copy relative to the Corrections_Dir (criterion 21), `crop_url` to the Crop_URL of the row (a reference that stays valid only while the Page_Image is kept), `ai_value` to the AI_Value (null when the AI left the field unclear), `corrected_value` to the new Current_Value, `previous_value` to the Current_Value before the edit, `bbox` to the Bounding_Box, `model_used` to the Model_Used of the Page, and `corrected_at` to an ISO 8601 UTC timestamp.
5. THE Corrections_Logger SHALL use `date`, `customer`, `item`, `amount_paisa` or `type` as `field`, store `amount_paisa` values as JSON integers, and store dates as ISO_8601_Date strings.
6. THE Corrections_Logger SHALL write each Correction_Record to the file `<base>.json` and its Crop_Copy to the file `<base>.png` in the Corrections_Dir, where `<base>` is the newly generated UUID `correction_id`, so that file names never collide and never depend on user input.
7. THE Corrections_Logger SHALL write each of the two files atomically by writing a temporary file inside the Corrections_Dir and renaming it, so that a reader never sees a partial file.
8. THE Corrections_Logger SHALL resolve the final path of each file and SHALL refuse to write outside the Corrections_Dir.
9. THE Corrections_Logger SHALL write Urdu text as UTF-8 characters rather than escape sequences, so that parsing a written file yields an object equal to the object that was serialised.
10. THE Correction_Record JSON SHALL NOT contain the API key, any environment variable value, embedded image bytes or any customer identifier other than the free text the shopkeeper typed in the `customer` and `item` fields; the image pixels exist only in the Crop_Copy PNG.
11. IF writing a Correction_Record or its Crop_Copy fails, THEN THE Page_Review_Service SHALL complete the edit, return HTTP 200, include a warning with code `CORRECTION_LOG_FAILED` and its English and Urdu text in the response, and log the failure without the field values.
12. WHEN the Corrections_Dir does not exist, THE Corrections_Logger SHALL create it before writing.
13. THE Corrections_Dir (`backend/corrections/`, including every Crop_Copy PNG) and the Image_Store directory SHALL be excluded from version control by `.gitignore`, because they hold customer data.
14. THE Corrections_Logger SHALL keep Correction_Records and Crop_Copies on the server only and SHALL NOT send them to any third party.
15. WHEN a field the AI left unclear is filled in by the shopkeeper, THE Corrections_Logger SHALL write a Correction_Record whose `ai_value` is null.
16. WHEN the shopkeeper links or creates a Customer (Requirement 4), THE Corrections_Logger SHALL write no Correction_Record and no Crop_Copy, because the written customer text was not edited.
17. WHEN the Corrections_Logger writes a Correction_Record, THE Corrections_Logger SHALL write the Crop_Copy as a PNG-encoded copy of the Crop of the edited row, with the same pixels, Crop_Padding, minimum size and 1,600 pixel scaling as the crop endpoint of Requirement 2, criteria 7 to 10.
18. IF the Bounding_Box is invalid or is the full-page fallback, THEN THE Corrections_Logger SHALL write the whole Page_Image, scaled so that its longer side is at most 1,600 pixels, as the Crop_Copy.
19. THE Corrections_Logger SHALL write the Crop_Copy PNG first and the Correction_Record JSON last, so that a JSON file never refers to a missing PNG.
20. IF the Crop_Copy cannot be produced (for example the Page_Image is missing from the Image_Store), THEN THE Corrections_Logger SHALL write no Correction_Record JSON, SHALL remove any temporary file it created, and THE Page_Review_Service SHALL complete the edit with the warning of criterion 11; IF the JSON write fails after the PNG was written, THEN THE Corrections_Logger SHALL remove the PNG written by the same operation.
21. THE Corrections_Logger SHALL store `crop_file` as `<base>.png`, a path relative to the Corrections_Dir with no leading slash and no `..` segment, and the resolved path of `crop_file` SHALL lie inside the Corrections_Dir.
22. IF either `<base>.json` or `<base>.png` already exists for a generated `<base>`, THEN THE Corrections_Logger SHALL generate a new `correction_id` and use it for both files, so that the two files always share one base name and no existing file is overwritten.
23. THE Page_Review_Service SHALL NOT delete or alter a Crop_Copy when the Page_Image or the Page is later deleted.
24. THE Corrections_Logger SHALL treat the Crop_Copy as customer data because it contains customer handwriting, and SHALL keep it only on the server.

---

### Requirement 8: Reader Errors, Busy Retry and Quota Handling

**User Story:** As a shopkeeper, I want a clear message and no lost photo when the reader is busy or unavailable, so that I can simply try again later.

#### Acceptance Criteria

**Ghost_Reader changes**

1. WHEN `classify_error` receives an exception with HTTP status 503, THE Ghost_Reader SHALL return the kind `busy`.
2. WHEN `classify_error` receives an exception with HTTP status 404, THE Ghost_Reader SHALL return the kind `model_unavailable`.
3. THE Ghost_Reader SHALL keep every other mapping of `classify_error` unchanged: 408 and 504 to `timeout`, 429 to `rate_limit`, 401 and 403 to `authentication`, and every remaining failure to `network`.
4. THE Ghost_Reader SHALL make one attempt per read call, with no retry inside the package, and SHALL raise a `ReadError` with kind `busy` or `model_unavailable` whose message and details contain no API key.
5. THE Ghost_Reader MCP `read_page` tool SHALL return the error type `busy` or `model_unavailable` for these kinds, as it already returns the other kinds.
6. THE Ghost_Reader test suite in `ghost_reader/tests` SHALL cover the two new kinds, including a Hypothesis property that for any integer HTTP status `classify_error` returns one of the six classifier kinds `timeout`, `rate_limit`, `authentication`, `network`, `busy`, `model_unavailable`, with 503 giving `busy` and 404 giving `model_unavailable`.

**Retry policy**

7. THE Reader_Gateway SHALL call `Ghost_Reader.read_page` through a Reader_Factory, calling `Reader_Factory(model)` with the model name for each attempt, and SHALL obtain a new reader for each attempt.
8. IF a read attempt on the primary model raises a ReadError with kind `busy`, THEN THE Reader_Gateway SHALL wait 2 seconds and retry once on the primary model, and if that attempt is also `busy` SHALL wait 6 seconds and retry once more, for at most 3 attempts in total on the primary model.
9. THE Reader_Gateway SHALL read the retry count (default 2) and the backoff seconds (default 2 and 6) from configuration, and SHALL perform every wait through an injectable Sleeper.
10. THE Reader_Gateway SHALL NOT retry a read that fails with any kind other than `busy`, and SHALL NOT retry after an `ImageError`, a `ConfigError` or a successful read.
11. WHEN a retry succeeds, THE Page_Review_Service SHALL continue exactly as for a first-attempt success and record the total number of attempts in `read_attempts` of the Page.

**Failure responses and keep-the-photo rule**

12. IF the attempts, including the single Fallback_Model attempt when one applies (criteria 20 to 23), end with kind `busy` on the primary model, THEN THE Page_Review_Service SHALL respond HTTP 503 with error_code `READER_BUSY`, `message` equal to `Reader is busy, try again in a minute`, `message_ur` equal to `ریڈر مصروف ہے، ایک منٹ بعد دوبارہ کوشش کریں`, `retry_after_seconds` equal to 60, the `page_id`, and the header `Retry-After: 60`.
13. IF the read fails with any Read_Error_Kind or with a `ConfigError`, THEN THE Page_Review_Service SHALL keep the Page_Image, keep the Page with Page_Status `pending_read`, store `last_error_code` and `models_tried`, and add the failed attempts to `read_attempts`.
14. THE Page_Review_Service SHALL map each Read_Error_Kind (lowercase, the `ghost_reader` vocabulary) to an UPPER_SNAKE_CASE error_code with this mapping table, each response carrying the `page_id` in the body, `message` and `message_ur` from the Message_Catalog, and no API key or provider detail in any text:
    - kind `busy`: HTTP 503, `READER_BUSY`, `Retry-After: 60`
    - kind `rate_limit`: HTTP 429, `READER_RATE_LIMITED`, `Retry-After: 60`
    - kind `timeout`: HTTP 504, `READER_TIMEOUT`, `Retry-After: 60`
    - kind `model_unavailable`: HTTP 503, `READER_MODEL_UNAVAILABLE`
    - kind `network`: HTTP 502, `READER_UNREACHABLE`, `Retry-After: 60`
    - kind `invalid_response`: HTTP 502, `READER_INVALID_RESPONSE`
    - kind `too_many_rows`: HTTP 422, `READER_TOO_MANY_ROWS`
    - kind `authentication` or a `ConfigError`: HTTP 503, `READER_NOT_CONFIGURED`
15. WHEN `POST /pages/{page_id}/read` is requested for a Page with Page_Status `pending_read`, THE Page_Review_Service SHALL read the stored Page_Image without a new upload, apply the Busy_Retry_Policy, and respond as in Requirement 1 on success or as in criteria 12 to 14 on failure.
16. IF `POST /pages/{page_id}/read` is requested for a Page whose Page_Status is `ready_for_review` or `reviewed`, THEN THE Page_Review_Service SHALL return HTTP 409 with error_code `PAGE_ALREADY_READ` and change nothing.
17. WHEN a read fails, THE Page_Review_Service SHALL leave the Page_Image file, the Page record and its stored metadata unchanged, so that no uploaded photo is lost.
18. THE Message_Catalog SHALL contain, for every error_code defined by this spec, a non-empty English `message` and a non-empty Urdu `message_ur`.
19. WHILE a Page is being read inside an Import_Batch, THE Reader_Gateway SHALL apply the same Busy_Retry_Policy, the same Fallback_Model rules (criteria 20 to 29) and the same failure rules as for a single upload, without returning an HTTP error for that Page.

**Fallback model**

20. WHERE the environment variable `GHOST_READER_FALLBACK_MODEL` is set to a value that is non-blank after stripping whitespace and differs from the primary model name after stripping, THE Reader_Gateway SHALL use that stripped value as the Fallback_Model.
21. WHERE no Fallback_Model applies (the variable is unset, blank, or equal to the primary model name after stripping), THE Reader_Gateway SHALL behave exactly as defined in criteria 7 to 19 and SHALL make no fallback attempt.
22. WHEN a Fallback_Model applies and the primary model ends in kind `busy` after the Busy_Retry_Policy retries are exhausted, or raises kind `model_unavailable` on any primary attempt (including after earlier `busy` attempts), THE Reader_Gateway SHALL stop retrying the primary model and make exactly one attempt with the Fallback_Model, with no retry and no wait, before returning the failure.
23. THE Reader_Gateway SHALL NOT start a Fallback_Model attempt for any other Read_Error_Kind (`timeout`, `rate_limit`, `authentication`, `network`, `invalid_response`, `too_many_rows`), for an `ImageError` or for a `ConfigError`.
24. WHEN the Fallback_Model attempt succeeds, THE Page_Review_Service SHALL continue exactly as for a first-attempt success and SHALL set `model_used` to the Fallback_Model name, `fallback_used` to `true` and `models_tried` to the primary model name followed by the Fallback_Model name.
25. WHEN a read succeeds on the primary model, THE Page_Review_Service SHALL set `model_used` to the primary model name, `fallback_used` to `false` and `models_tried` to a list containing only the primary model name.
26. THE Page_Review_Service SHALL expose `model_used`, `fallback_used` and `models_tried` in `GET /pages/{id}`, in the `POST /pages` response, in the data of the `page.create` Audit_Record, and `model_used` in the Audit_Report and in every Correction_Record, and SHALL never place an API key in any of them.
27. IF the Fallback_Model attempt also fails, THEN THE Page_Review_Service SHALL return the error of the primary model (`READER_BUSY` with HTTP 503, `Retry-After: 60`, `message` `Reader is busy, try again in a minute` and `message_ur` `ریڈر مصروف ہے، ایک منٹ بعد دوبارہ کوشش کریں` when the primary was `busy`; `READER_MODEL_UNAVAILABLE` when the primary was `model_unavailable`), keep the Page_Image, keep the Page with Page_Status `pending_read`, set `fallback_used` to `false`, `model_used` to null, and record `last_error_code` and `models_tried` (both model names).
28. WHEN `POST /pages/{page_id}/read` retries a `pending_read` Page, THE Reader_Gateway SHALL start again with the primary model, regardless of which model was tried before.
29. THE Reader_Gateway SHALL make at most 4 reader attempts per read (3 on the primary model and 1 on the Fallback_Model), and SHALL count all of them in `read_attempts`.
30. THE Page_Review_Service SHALL resolve the Fallback_Model name from page-review configuration and SHALL NOT write a model name literal in page-review source code; the only model literal is the default inside `ghost_reader`, which `Reader_Factory(None)` uses for the primary model.
31. THE backend tests SHALL inject a Reader_Factory that returns a `FakeReader` per model name, SHALL verify the ordered sequence of models called, and SHALL use a zero-sleep Sleeper.
32. WHEN a Fallback_Model applies and the primary model raises kind `model_unavailable` on primary attempt `k`, THE Reader_Gateway SHALL make exactly `k` primary attempts followed by exactly 1 Fallback_Model attempt, with the waits of the `k-1` preceding `busy` attempts only and no wait before the Fallback_Model attempt.
33. THE Message_Catalog SHALL contain, for every error_code, warning code and user-facing message code defined by this spec, an English `message` and an Urdu `message_ur` written in Urdu script, with placeholders such as `{page_id}` identical in both texts; THE Urdu texts SHALL be reviewed by Shehar Bano (native speaker) before release.

---

### Requirement 9: Cross-Cutting Rules

**User Story:** As a maintainer, I want privacy, money integrity, error shapes, pagination and compatibility rules stated once, so that every endpoint of this spec behaves consistently with ledger-core.

#### Acceptance Criteria

1. THE Page_Review_Service SHALL store and return every money value as an integer `amount_paisa` or a field ending in `_paisa`, and SHALL NOT accept, store or return a float for money at any API boundary.
2. IF a request contains a money value that is not a JSON integer, THEN THE Page_Review_Service SHALL return HTTP 422.
3. THE Page_Review_Service SHALL derive every Balance only from Confirmed_Entries through the Ledger_Engine and SHALL NOT store a Balance or an adjustment.
4. THE Page_Review_Service SHALL read the Gemini API key only from the environment variable `GEMINI_API_KEY`, and SHALL NOT write it to the repository, a log line, an error response, an Audit_Record or a Correction_Record.
5. THE repository `.env.example` files SHALL list `PAGE_IMAGE_DIR`, `CORRECTIONS_DIR`, the Busy_Retry_Policy settings and `GHOST_READER_FALLBACK_MODEL` (name only, empty value) by name with no secret values.
6. THE Page_Review_Service SHALL NOT include analytics, tracking or third-party calls, and SHALL send Page_Image bytes to no destination other than the Gemini call made by `Ghost_Reader`.
7. THE Page_Review_Service SHALL keep customer names, amounts and image content out of application log lines.
8. THE Page_Review_Service SHALL return every error as a JSON body with `error_code` and `message`, and WHERE a Message_Catalog entry exists SHALL also include `message_ur`.
9. THE Page_Review_Service SHALL include in an error body, where relevant, the optional keys `page_id`, `retry_after_seconds` and `missing_fields`.
10. THE Page_Review_Service SHALL NOT include stack traces or database error text in any response.
11. THE Page_Review_Service SHALL apply to every list endpoint (`GET /pages`, `GET /pages/{id}/rows`) the query parameters `limit` (default 50, minimum 1, maximum 200) and `offset` (default 0, minimum 0), and SHALL return `items`, `total`, `limit` and `offset`.
12. IF `limit` or `offset` is outside its range or is not an integer, THEN THE Page_Review_Service SHALL return HTTP 422 with error_code `INVALID_PAGINATION`.
13. THE Page_Review_Service SHALL leave the request and response shapes of every existing ledger-core endpoint unchanged, and every existing ledger-core test SHALL still pass.
14. THE Page_Review_Service SHALL write the new tables (pages, page rows, import batches, audit reports) through an Alembic migration that applies cleanly to a database containing the ledger-core schema.
15. THE Page_Review_Service SHALL use `actor` values `shopkeeper` and `system` only, as defined by ledger-core.
16. THE Page_Review_Service SHALL create Audit_Records through the ledger-core audit writer in the same transaction as the change they describe.
17. WHERE a page-review request targets an unknown row or page, THE Page_Review_Service SHALL return HTTP 404 with error_code `PAGE_NOT_FOUND` or `ROW_NOT_FOUND`, and SHALL use `application/json` for every response that is not an image.
18. THE backend dependency list (`backend/requirements.txt` and `backend/pyproject.toml`) SHALL include `ghost_reader` as an editable local dependency and the multipart parser required by FastAPI file uploads, each at a pinned version.

---

### Requirement 10: Test Strategy and Property-Based Tests

**User Story:** As a developer, I want the behaviour proven by fast, offline, deterministic tests, so that I can change the code with confidence and never spend quota or leak data.

#### Acceptance Criteria

1. THE backend test suite SHALL run with `backend/.venv` using pytest, and the `ghost_reader` test suite SHALL run with `ghost_reader/.venv`.
2. THE backend tests SHALL use `ghost_reader.FakeReader` as the only reader, supplied through the Reader_Factory, and SHALL NOT call the network or use a real `GEMINI_API_KEY`.
3. THE backend test configuration SHALL install an automatic guard that makes any socket connection attempt fail the test, and SHALL unset `GEMINI_API_KEY` for every test.
4. THE backend tests SHALL inject a no-op Sleeper so that retry tests wait 0 seconds, and SHALL assert the requested wait values 2 and 6.
5. THE backend tests SHALL write images only to a temporary directory and Correction_Records and Crop_Copies only to a temporary directory.
6. THE backend test suite SHALL include a Hypothesis property test PBT-PR-1: for any string, the Name_Key is idempotent, and inserting zero-width characters, diacritics, tatweel or Arabic letter variants into a name does not change its Name_Key.
7. THE backend test suite SHALL include a Hypothesis property test PBT-PR-2: for any set of Customers and any written name, the Matching_Candidates are at most 5, have integer scores from 80 to 100 in descending order, Match_Status is `exact` only when exactly one Customer has score 100, and no row is auto-linked unless Match_Status is `exact`.
8. THE backend test suite SHALL include a Hypothesis property test PBT-PR-3: for any Bounding_Box, valid or invalid, and any image size, the Crop rectangle lies within the image, has width and height of at least 1 pixel, and contains the Bounding_Box when that box is valid.
9. THE backend test suite SHALL include a Hypothesis property test PBT-PR-4: for any Correction_Record, writing it and parsing the file returns an equal object, including Urdu text, integer paisa, the `page` and `row` objects, `crop_file`, `crop_url` and `model_used`.
10. THE backend test suite SHALL include a Hypothesis property test PBT-PR-5: for any sequence of edits to a row, the number of Correction_Records equals the number of edits that changed a field's Current_Value, and every record's `ai_value` equals the AI_Value of its field.
11. THE backend test suite SHALL include a Hypothesis property test PBT-PR-6: for any sequence of reader outcomes with no Fallback_Model, the number of reader calls is at most 3, retries happen only after kind `busy`, and the waits are exactly the configured backoff values in order.
12. THE backend test suite SHALL include a Hypothesis property test PBT-PR-7: for any set of rows, `difference_paisa` equals `written_total_paisa` minus `computed_total_paisa`, all values are integers, and `computed_total_paisa` equals the sum of the readable AI_Value amounts.
13. THE backend test suite SHALL include a Hypothesis property test PBT-PR-8: for any set of Complete_Rows and Reference_Date, a Customer_Key is a Suspicious_Gap exactly when it has a row on the reported Page, a positive net udhaar balance and a gap of 60 or more days, checked against an independent simple reference implementation.
14. THE backend test suite SHALL include a Hypothesis property test PBT-PR-9: for any set of rows spread over any order of Pages, Duplicate_Line groups have two or more occurrences with identical Customer_Key, amount, type and date, and the result does not depend on the order of the Pages.
15. THE backend test suite SHALL include a Hypothesis property test PBT-PR-10: for any Page of rows with mixed confidences, unclear fields and link states, confirm-all confirms exactly the Eligible_Rows and confirms no other row.
16. THE backend test suite SHALL include a Hypothesis property test PBT-PR-11: for any sequence of confirm, reject, restore and edit actions on rows, every Customer's Balance equals the sum of its confirmed udhaar amounts minus the sum of its confirmed jama amounts, and rejected or proposed rows contribute nothing.
17. THE backend test suite SHALL include a Hypothesis property test PBT-PR-12: for any Import_Batch, generating or regenerating Audit_Reports leaves all Entries, Customers, Aliases, Page_Rows and Balances unchanged and produces identical reports on repetition (except `generated_at` and `revision`).
18. THE backend test suite SHALL include a Hypothesis property test PBT-PR-13: for any Page_Row, the actions edit, confirm, reject and restore follow the Row_Status transitions `proposed` to `confirmed`, `proposed` to `rejected` and `rejected` to `proposed` only, and every other action returns HTTP 409.
19. THE backend test suite SHALL include example tests for every error_code in the Message_Catalog, for `READER_BUSY` (503, `Retry-After: 60`, both messages, photo kept, Page `pending_read`, later successful `POST /pages/{id}/read` without re-upload), for each other kind in Requirement 8 criterion 14, and for the HTTP statuses and limits stated in Requirements 1, 3, 5 and 9.
20. THE backend test suite SHALL include an example test that a Page with an unclear amount, date or type is not confirmable (`ROW_INCOMPLETE`), is not eligible for confirm-all, and creates no Entry.
21. THE backend test suite SHALL include an example test that an import with one corrupt file and one `pending_read` Page still stores and reports the other Pages, and that `resume` completes the batch.
22. THE backend test suite SHALL include a test that every ledger-core test still passes unchanged.
23. THE Delivery_Rule in the Introduction SHALL apply to every test listed in this requirement.
24. THE backend test suite SHALL include a Hypothesis property test PBT-PR-14: for any Fallback_Model-enabled configuration where the primary model returns kind `busy` on every attempt, the ordered sequence of reader calls is exactly the primary model three times followed by the Fallback_Model once, the waits are exactly 2 and 6 seconds, and the total number of attempts is at most 4; and where the primary returns `busy` on attempts 1 to `k-1` and `model_unavailable` on attempt `k`, the calls are exactly `k` primary attempts followed by 1 Fallback_Model attempt.
25. THE backend test suite SHALL include a Hypothesis property test PBT-PR-15: for any ReadResult returned by the Fallback_Model after the primary stays `busy` or raises `model_unavailable`, the Page has `model_used` equal to the Fallback_Model name, `fallback_used` equal to `true` and `models_tried` equal to the primary then the Fallback_Model, and the same values appear in `GET /pages/{id}` and in the `page.create` Audit_Record.
26. THE backend test suite SHALL include a Hypothesis property test PBT-PR-16: for any primary outcome of kind `timeout`, `rate_limit`, `authentication`, `network`, `invalid_response` or `too_many_rows`, or an `ImageError` or `ConfigError`, the Fallback_Model is never called, and when the Fallback_Model also fails the final error is the primary model's error.
27. THE backend test suite SHALL include a Hypothesis property test PBT-PR-17: for any value of `GHOST_READER_FALLBACK_MODEL` that is unset, blank, whitespace only, or equal to the primary model name after stripping, no model is called a second time as a fallback and the behaviour equals that without a fallback.
28. THE backend test suite SHALL include a Hypothesis property test PBT-PR-18: for any valid Correction_Record write, the `crop_file` PNG exists and decodes as a PNG image, shares the base name of the JSON file, resolves to a path inside the Corrections_Dir with no leading slash and no `..`, the JSON `crop_file` references an existing PNG, and a failed PNG production leaves no JSON file.
29. THE backend test suite SHALL include example tests that the Crop_Copy has the same dimensions as the crop endpoint response for the same row, that the full-page fallback Crop_Copy follows the 1,600 pixel rule, that deleting the Page_Image leaves the Crop_Copy untouched, and that a missing Page_Image produces the `CORRECTION_LOG_FAILED` warning, no JSON file and HTTP 200 for the edit.
30. THE backend test suite SHALL include a Message_Catalog test asserting that every error_code, warning code and user-facing message code has a non-empty English text and a non-empty Urdu text, that each Urdu text contains Urdu-script characters, that the placeholders in the English and Urdu text of each code are identical, and that `READER_BUSY` has exactly the texts of Requirement 8, criterion 12.

---

## Assumptions and Decisions for Review

1. **Source string is `page:<page_id>:row<n>`, not `photo:...`.** The implemented ledger-core code and design key the duplicate rule and unconfirm rule on the prefix `page:` (`source LIKE 'page:%'`). The ledger-core requirements text uses the example `photo:page3:row7`. A `photo:` source would silently skip duplicate prevention. I used `page:` with the page UUID (a page number can be null or repeat across batches).
2. **No Entry exists before confirmation.** Ledger-core requires `customer_id` and a positive amount, and an unknown customer or unclear field cannot satisfy that. So a "proposed entry" at review time is a Page_Row, and the ledger Entry is created and confirmed in one transaction when the shopkeeper confirms. Rows with an unclear amount, date or type stay Page_Rows needing manual completion.
3. **Stored image is the orientation-corrected image.** The `Ghost_Reader` bounding boxes apply to the image after EXIF rotation, so the Image_Store keeps those bytes, not the raw upload. This needs `ghost_reader.images.prepare_image`, which is not in the package `__all__`.
4. **Exact matches are auto-linked.** An `exact` match (unique name-key equality) sets the link with `auto_exact`, and confirm-all counts that as resolved. `probable` and `ambiguous` are never auto-linked. If you want every link to be a shopkeeper action, confirm-all would need to skip `auto_exact` rows.
5. **Cross-script matching only through aliases.** No automatic Urdu-script to Roman Urdu transliteration. The `save_alias` option builds the bridge over time.
6. **Score thresholds** (candidate score at least 80, ambiguity margin 10, at most 5 candidates) and **gap threshold** (60 days) are my choices. They should be configuration constants.
7. **Gap analysis scope is the Import_Batch only**, not the existing ledger, and the default Reference_Date is the latest row date in the batch (not today), because old registers would otherwise flag every customer.
8. **Audit totals use AI values as read; gaps and duplicates use the shopkeeper's current values.**
9. **Confirm-all is blocked by an unacknowledged total mismatch** (`TOTAL_MISMATCH_UNACKNOWLEDGED`). This was not requested; it follows "nothing saved silently". Remove criterion 3.31 if unwanted.
10. **Duplicate photo guard** (`PAGE_ALREADY_UPLOADED` by SHA-256), because a second upload of the same photo would create rows with different Sources that ledger-core would not see as duplicates and Balances would double. A `restore` endpoint (rejected back to proposed) is also added so a misclick does not lose a line.
11. **All page-review error codes are UPPER_SNAKE_CASE** (user-decided), including the reader codes (`READER_BUSY`) and the warning `CORRECTION_LOG_FAILED`, consistent with ledger-core. The `ghost_reader` ReadError `kind` values stay lowercase (`busy`, `model_unavailable`); Requirement 8, criterion 14 holds the mapping table.
12. **Error body gets extra optional keys** (`message_ur`, `page_id`, `retry_after_seconds`, `missing_fields`). This is additive to the ledger-core `{error_code, message}` shape.
13. **Urdu text (decided):** the Urdu messages for every code are written in the design's Message_Catalog table. They are to be reviewed by Shehar Bano (native speaker) before release.
14. **Single upload reads synchronously.** Worst case is four reader attempts (three primary, one fallback) plus 8 seconds of backoff. A host with a short request timeout may need a lower reader timeout. Import reads run in a background task started after the 202 response.
15. **Edits after confirmation** are done through the ledger-core `PATCH /entries/{id}` and are not written to the Corrections_Log, which covers only edits to proposed rows.
16. **A Correction_Record includes the crop pixels** (user-decided). The crop is saved as `<base>.png` next to `<base>.json` in `backend/corrections/`, referenced by `crop_file` (relative to the Corrections_Dir), and `crop_url` is kept too, though it works only while the Page_Image exists. Reason: a later hook turns corrections into regression tests and needs the real pixels after page images are deleted. The PNG is written first and the JSON last; if the PNG cannot be made, no JSON is written and the edit still succeeds with a warning. JSON key choices: `row` is an object `{row_id, line_number}` and `page` is an object `{page_id, page_number}` (replacing the flat `row_id` and `line_number` keys); the timestamp key stays `corrected_at`. The PNG holds customer handwriting, stays on the server, and is gitignored with `backend/corrections/`.
17. **No second-year or per-page year in import.** One optional `year` applies to the whole batch.
18. **Page re-read is only allowed in `pending_read`**, so a re-read never overwrites rows the shopkeeper has already reviewed.
19. **Optional fallback model** (user-decided). `GHOST_READER_FALLBACK_MODEL`, when set to a non-blank value different from the primary, gets exactly one attempt after the primary stays `busy` (retries exhausted). Decision (decided): `model_unavailable` on the primary, on ANY primary attempt including after earlier `busy` attempts, stops the primary retries and goes to the fallback once (a 404 on the model name is what a fallback is for); no other kind does. With `model_unavailable` at primary attempt `k` there are exactly `k` primary attempts and then 1 fallback attempt. If the fallback fails too, the primary's error is returned (`READER_BUSY` or `READER_MODEL_UNAVAILABLE`), the Page stays `pending_read`, and a later retry starts with the primary again. `models_tried` lists one entry per model (not per attempt); `read_attempts` counts attempts, at most 4. On a failed read `fallback_used` is `false` and `model_used` is null; the attempted models are in `models_tried`.
20. **Fallback quality may differ.** A fallback model can read less accurately, so `model_used` is shown with the Page and stored in the Audit_Report and Correction_Records, and rows are still reviewed before saving as always.
21. **Primary model name for `models_tried`** comes from the reader the factory returns (for `GeminiReader`, its configured model, which defaults inside `ghost_reader`), so page-review holds no model literal.
22. **Deployment note:** the backend now depends on the sibling `ghost_reader` folder. A Render deploy rooted at `backend/` cannot see `../ghost_reader`, so the build needs the repository root or a vendored copy.
23. **Ephemeral storage on the hosted demo (decided).** On the Render free tier, Page_Images (`PAGE_IMAGE_DIR`) and the Corrections_Dir are lost on every restart or redeploy; only the database is durable. The hosted demo is therefore not a place where corrections accumulate. Corrections and the regression tests built from them are produced locally, against a local backend. `PAGE_IMAGE_DIR` and `CORRECTIONS_DIR` are configurable (defaults under `backend/`, gitignored), a persistent disk can be mounted later by pointing the two variables at it with no code change, and the Image_Store interface (Requirement 2, criterion 4) lets another backend replace the local directory.
24. **Accepted engineering decisions.** Entry and customer logic is first extracted from the ledger-core routers into service functions; Pillow, python-multipart and `ghost_reader` (editable) are added to `backend/.venv` and the backend dependency files.

## Implied Changes to Other Specs and Code (not made here)

**ledger-core**
- Requirements Glossary: change the Source example from `photo:page3:row7` to `page:<page_id>:row3`, to match the design and code.
- Requirement 9 and the audit action table: add record_types `page`, `page_row`, `import` and the action_types `page.create`, `page_row.create`, `page_row.update`, `page_row.confirm`, `page_row.reject`, `page_row.restore`, `page_row.link_customer`, `import.create`.
- Error handling (Requirement 10, design `main.py`): the HTTP exception handler currently keeps only `error_code` and `message`. It must pass through the optional keys `message_ur`, `page_id`, `retry_after_seconds`, `missing_fields` and the `Retry-After` header (the handler already forwards `exc.headers`).
- Entry creation and confirmation logic in `routers/entries.py` should be callable as service functions, so Requirement 3 can reuse the same rules without HTTP calls.
- Customer and alias creation likewise need service-level functions for Requirement 4.

**ghost-reader**
- Requirements 3.10: the kind list becomes `timeout`, `rate_limit`, `authentication`, `network`, `busy`, `model_unavailable`. `invalid_response` and `too_many_rows` remain read-error kinds raised elsewhere.
- Design: the classifier section ("Failures", the exception table) and the `ReadError.kind` Literal in the data-model section gain `busy` and `model_unavailable`; the `ReadError` docstring in `errors.py` too.
- Code: `readers/gemini.py` `classify_error` (503 to `busy`, 404 to `model_unavailable`); the MCP server needs no code change since it passes `exc.kind` through, but `POWER/` docs that list error types should be updated.
- Tests to update: `tests/test_gemini_reader.py` and `tests/test_gemini_sanity.py` (status parametrisation), `tests/test_gemini_properties.py` (the kind sets), `tests/test_mcp.py` and `tests/test_pipeline_status_failures.py` (kind lists), plus a new property test for the classifier.
- Tasks: a new task under the Gemini reader group for the classifier change and tests.
- Optional: export `prepare_image`, `parse_date_text` and `normalise_digits` from the package root so the backend does not import private modules.

**backend / repo**
- `backend/pyproject.toml` and `requirements.txt`: add `ghost_reader` (editable) and `python-multipart`.
- `.gitignore`: add `backend/corrections/` and the default `PAGE_IMAGE_DIR`.
- `.env.example` files: add `PAGE_IMAGE_DIR`, `CORRECTIONS_DIR`, the retry settings and `GHOST_READER_FALLBACK_MODEL` (empty value).
- No `ghost_reader` code change is needed for the fallback: `GeminiReader(model=...)` already exists, and page-review constructs one reader per model through `Reader_Factory(model)`.
