# Requirements Document

## Introduction

**reminders-and-voice** adds two features on top of the ledger that **ledger-core** and **page-review** already provide:

1. **Reminders.** For every Customer with a Balance greater than zero, the shopkeeper can draft a polite payment reminder in Urdu script or Roman Urdu. The draft shows the amount owed, the oldest unpaid date and, when it exists, the Crop of the handwritten line that proves the oldest unpaid Udhaar. The shopkeeper reads, optionally edits, and approves the draft. Only after approval does the system produce a WhatsApp Share_Link (`wa.me` with prefilled text). The proof image is served as a shareable PNG with a safe file name (`reminder-<customer>-proof.png`) and the Content-Type `image/png`. The approve response carries a Share_Object so that the frontend can send text and image to WhatsApp in one tap on mobile with the Web Share API (`navigator.share` with files). Where the browser cannot share files (desktop and other browsers), the frontend falls back to the `wa.me` Share_Link: the shopkeeper opens the link, attaches the downloaded proof image by hand, and presses send inside WhatsApp. The share itself happens only on a user gesture in the client. No paid API is used and the backend never sends a message.
2. **Voice and text questions.** The shopkeeper asks a question such as "Ahmed ka kitna baqi hai?". The browser converts speech to text with the Web Speech API, and the backend receives text only. Gemini extracts the intent and the customer name from that text; a deterministic Fallback_Parser does the same offline and whenever Gemini is busy, slow, unconfigured or returns an unusable answer. The answer always comes from ledger-core Balances.

**Scope.** Backend API only (FastAPI, SQLAlchemy 2.x, SQLite in development, PostgreSQL in production). The frontend, including microphone capture with the Web Speech API and the WhatsApp button, is out of scope and will consume the API defined here. Single-shopkeeper mode applies, as in ledger-core.

**Dependencies.** This spec depends on **ledger-core** (Customer, Alias, Entry, Balance, Days_Overdue, FIFO_Allocation, Audit_Record, Actor, amount_paisa, ISO_8601_Date), **page-review** (Page, Page_Row, Crop, Source_String, Name_Matcher, Name_Key, Matching_Candidate, Match_Status, Message_Catalog, pagination rules, error body shape) and **ghost-reader** (ReadError kinds, `GeminiReader` conventions, `FakeReader` testing approach). It reuses their terms and does not redefine their behaviour.

**Delivery_Rule (test tasks are required).** Every test task produced from this spec, including property-based tests, unit tests and integration tests that the tasks workflow would normally mark optional with `*`, is REQUIRED. The tasks phase SHALL NOT postfix any test sub-task with `*`, and the task executor SHALL implement every test sub-task. A feature task is not done until its tests are written and passing. Python tests run with `backend/.venv` from the repository root, for example `backend/.venv/bin/python -m pytest backend -q`.

**Error code casing.** All error codes, warning codes and Message_Catalog keys are UPPER_SNAKE_CASE, consistent with ledger-core and page-review.

---

## Glossary

- **Reminder_Service**: The backend component, part of the existing FastAPI app, that implements the reminder requirements.
- **Query_Service**: The backend component that implements the voice and text question requirements.
- **Ledger_Engine**: The ledger-core service that owns Customers, Aliases, Entries, Balances and Audit_Records.
- **Page_Review_Service**: The page-review service that owns Pages, Page_Rows and Crops.
- **Name_Matcher**: The page-review component that produces Name_Keys and ranks Matching_Candidates. Reused unchanged by the Query_Service.
- **Reminder_Language**: One of `urdu` (Urdu script, right-to-left) or `roman_urdu` (Urdu written in Latin letters).
- **Reminder_Settings**: The per-Customer record `{customer_id, do_not_remind, phone}` stored by the Reminder_Service in its own table. The ledger-core Customer record is not changed.
- **Do_Not_Remind**: The boolean in Reminder_Settings. While true, the Reminder_Service creates and approves no Reminder for that Customer.
- **Phone_Number**: The WhatsApp number of a Customer, optional, stored in Reminder_Settings as digits only in international form without `+` (for example `923001234567`).
- **Normalised_Phone**: The digits-only international form produced from user input by these steps: convert Arabic-Indic and Extended Arabic-Indic digits to ASCII digits; remove spaces, hyphens, parentheses and a leading `+`; remove a leading `00`; when the result starts with a single `0`, replace that `0` with the country code from `DEFAULT_COUNTRY_CODE` (default `92`). A valid Normalised_Phone has 8 to 15 digits and does not start with `0`.
- **Reminder_Candidate**: A non-deleted Customer whose Balance is greater than zero and whose Do_Not_Remind is false.
- **Reminder**: A stored message record with a Reminder_Status, the Customer, the Reminder_Language, the message text, and a snapshot of `balance_paisa`, `oldest_unpaid_date`, `days_overdue` and proof reference taken when the draft was created.
- **Reminder_Status**: One of `draft`, `approved`, `discarded`.
  - `draft`: created, awaiting the shopkeeper's decision; no Share_Link exists.
  - `approved`: the shopkeeper approved the exact message text; a Share_Link exists.
  - `discarded`: the shopkeeper abandoned the draft, or the system discarded it because the Customer became Do_Not_Remind.
- **Open_Draft**: A Reminder in Reminder_Status `draft`.
- **Oldest_Unpaid_Entry**: The confirmed, non-deleted Udhaar Entry of a Customer that the ledger-core FIFO_Allocation identifies as the first Udhaar not fully covered by Jama payments. Its `entry_date` is the Customer's `oldest_unpaid_date` as returned by the Ledger_Engine.
- **Proof_Crop**: The page-review Crop of the Page_Row whose Source_String equals the Source of the Oldest_Unpaid_Entry. It exists only when that Source has the form `page:<page_id>:row<line_number>`, the Page_Row exists, and the Page_Image exists in the Image_Store.
- **Message_Template**: A fixed, reviewed text pattern per Reminder_Language with named placeholders. The Reminder_Service builds every draft from a Message_Template and never from a generated language-model text.
- **Tone_Denylist**: A reviewed list of words and phrases, per Reminder_Language, that express a threat, a legal or police warning, public exposure or shaming. No Message_Template may contain an entry of the Tone_Denylist.
- **Share_Link**: A URL of the form `https://wa.me/<Phone_Number>?text=<encoded>` when the Customer has a Phone_Number, otherwise `https://wa.me/?text=<encoded>`. `<encoded>` is the approved message text encoded as UTF-8 and percent-encoded per RFC 3986.
- **Proof_Image**: The Proof_Crop as served by the proof endpoint, always encoded as PNG (bytes beginning with the 8-byte PNG signature `89 50 4E 47 0D 0A 1A 0A`), whatever format the stored Crop has.
- **Customer_Slug**: The filesystem-safe form of a Customer name: Unicode NFKD-normalised, reduced to ASCII, lower-cased, every run of characters outside `a-z0-9` replaced by a single `-`, leading and trailing `-` removed, and truncated to at most 40 characters (with trailing `-` removed again). When the result is empty (for example for an Urdu-script name), the Customer_Slug is derived from the `customer_id` by the same steps; when that result is also empty, it is the text `customer`.
- **Proof_Filename**: The text `reminder-<Customer_Slug>-proof.png`. It matches the regular expression `^reminder-[a-z0-9]+(-[a-z0-9]+)*-proof\.png$`, is at most 64 characters long, and contains no path separator, quotation mark, whitespace or control character. The Reminder_Service computes it once, at drafting time, from the Customer name stored at that moment.
- **Share_Object**: The object `share` in a Reminder response, with the fields `share_link` (the Share_Link, the `wa.me` fallback), `share_text` (the approved message text, exactly), `proof_url`, `proof_filename` (the Proof_Filename) and `proof_content_type` (`image/png`).
- **Web_Share**: The browser capability `navigator.share({text, files})` that the frontend uses, when `navigator.canShare({files})` is true, to pass `share_text` and the Proof_Image as a `File` to WhatsApp in one tap. It is a client-side feature and out of scope for the backend.
- **Rupee_Text**: The presentation form of an `amount_paisa` integer: whole rupees with thousands separators, followed by `.` and two digits only when the paisa remainder is not zero, prefixed `Rs. `. It is computed with integer division and remainder, never with floating point.
- **Display_Date**: The human-readable form of an ISO_8601_Date used only inside reminder message text. Roman Urdu: `<day> <English month name> <year>`, for example `3 October 2026`. Urdu script: `<day> <Urdu month name> <year>`, for example `3 اکتوبر 2026`. The day is an integer without a leading zero, the year has four digits, and both are written with ASCII digits. The Urdu month names are جنوری، فروری، مارچ، اپریل، مئی، جون، جولائی، اگست، ستمبر، اکتوبر، نومبر، دسمبر (months 1 to 12 in order). It is computed by a pure function from the integers of the date and a fixed month table, with no dependence on the system locale. The stored and API field `oldest_unpaid_date` stays an ISO_8601_Date; only the message text uses the Display_Date.
- **Query**: One question from the shopkeeper, submitted as a UTF-8 text string.
- **Transcript**: The text of a Query, produced by browser speech recognition or typed by the shopkeeper.
- **Intent**: The structured meaning of a Query: one `kind` and, for `customer_balance`, a `customer_name` string.
- **Intent_Kind**: One of `customer_balance` (what one Customer owes), `total_outstanding` (the sum of all positive Balances), `top_overdue` (the Customers with the oldest unpaid debts), `unknown`.
- **Intent_Extractor**: The interface `extract(transcript) -> Intent` implemented by the Gemini_Extractor and the Fallback_Parser.
- **Gemini_Extractor**: The Intent_Extractor that sends only the Transcript text to the Gemini API with `GEMINI_API_KEY` and returns the Intent that Gemini reports.
- **Fallback_Parser**: The deterministic, offline Intent_Extractor that recognises the Query_Grammar with no network access.
- **Query_Grammar**: The set of phrase patterns the Fallback_Parser recognises, in Urdu script, Roman Urdu and English, listed in Requirement 8.
- **Query_Formatter**: The component that renders an Intent into a canonical question text in a chosen language; it is the printer that pairs with the Fallback_Parser.
- **Parser_Used**: The value `gemini` or `fallback` reported in a Query answer to say which Intent_Extractor produced the accepted Intent.
- **Query_Answer**: The response to a Query: Intent, Parser_Used, Match_Status, the figures taken from Ledger_Engine Balances, and the answer text in the Answer_Language.
- **Answer_Language**: The language of the answer text, one of `urdu`, `roman_urdu`, `english`, chosen by the script and vocabulary of the Transcript, or by the request field `answer_language` when present.
- **Gemini_Timeout**: The maximum wait for the Gemini_Extractor, 5 seconds, configurable with `QUERY_GEMINI_TIMEOUT_SECONDS`.
- **Reminder_API**: The HTTP endpoints defined for Reminders in this spec.
- **Query_API**: The HTTP endpoints defined for Queries in this spec.

---

## Requirements

### Requirement 1: Reminder Settings and Do Not Remind

**User Story:** As a shopkeeper, I want to mark a customer as "do not remind" and store their WhatsApp number, so that I never send a reminder to someone I have chosen to leave alone, and so that a message opens straight to the right person.

#### Acceptance Criteria

1. WHEN `PUT /customers/{customer_id}/reminder-settings` receives a body with `do_not_remind` (boolean) and an optional `phone` string, THE Reminder_Service SHALL store the Reminder_Settings of that Customer and return the stored Reminder_Settings with HTTP 200.
2. WHEN `GET /customers/{customer_id}/reminder-settings` is requested for an existing Customer that has no stored Reminder_Settings, THE Reminder_Service SHALL return `do_not_remind` false and `phone` null with HTTP 200.
3. IF the Customer identifier does not exist or the Customer is soft-deleted, THEN THE Reminder_Service SHALL return HTTP 404 with error_code `CUSTOMER_NOT_FOUND` and SHALL NOT create or change any Reminder_Settings.
4. WHEN a `phone` value is supplied, THE Reminder_Service SHALL store its Normalised_Phone.
5. IF a supplied `phone` is a non-null value that does not produce a valid Normalised_Phone, THEN THE Reminder_Service SHALL return HTTP 422 with error_code `INVALID_PHONE`, and SHALL leave the Reminder_Settings, Open_Drafts and Audit_Records unchanged.
6. WHEN `phone` is supplied as `null`, THE Reminder_Service SHALL clear the stored Phone_Number.
7. IF the request body omits `do_not_remind` or supplies a value that is not a boolean, THEN THE Reminder_Service SHALL return HTTP 422 with error_code `VALIDATION_ERROR`, and SHALL leave the Reminder_Settings, Open_Drafts and Audit_Records unchanged.
8. WHEN `do_not_remind` changes from false to true, THE Reminder_Service SHALL set every Open_Draft of that Customer to Reminder_Status `discarded` in the same database transaction as the settings change.
9. WHEN a Reminder_Settings value changes, THE Reminder_Service SHALL create exactly one Audit_Record with action_type `reminder_settings.update`, record_type `reminder_settings`, actor `shopkeeper` and snapshots of the settings before and after, in the same database transaction as the change.
10. IF the transaction that stores a Reminder_Settings change, discards Open_Drafts or creates the Audit_Record fails, THEN THE Reminder_Service SHALL roll back all of those changes and return an error response indicating that the settings were not saved.
11. WHEN every supplied value equals the stored value, THE Reminder_Service SHALL leave the Reminder_Settings unchanged, create no Audit_Record, and return the stored Reminder_Settings with HTTP 200.
12. THE Reminder_Service SHALL keep Reminder_Settings when the Customer is merged or soft-deleted, and SHALL NOT remove an existing `do_not_remind` flag as a side effect of any other request.
13. WHEN a Customer is merged into a target Customer and the source Customer has `do_not_remind` true, THE Reminder_Service SHALL set `do_not_remind` true on the target Customer in the same database transaction as the merge.
14. THE Reminder_Service SHALL include `do_not_remind` and `has_phone` (true when a Phone_Number is stored, otherwise false) in each Reminder_Candidate listing item, and SHALL NOT include the Phone_Number in any Audit_Record data other than the `reminder_settings.update` snapshots.

---

### Requirement 2: Reminder Candidates

**User Story:** As a shopkeeper, I want a list of the customers who owe me money, oldest debts first, so that I know whom to remind.

#### Acceptance Criteria

1. WHEN `GET /reminders/candidates` is requested, THE Reminder_Service SHALL return HTTP 200 with every Reminder_Candidate, each containing `customer_id`, `customer_name`, `balance_paisa` (integer paisa), `oldest_unpaid_date` (ISO_8601_Date), `days_overdue` (integer ≥ 0), `has_phone` (boolean), `proof_available` (boolean), `last_approved_at` (timestamp or null) and `open_draft_id` (identifier or null).
2. THE Reminder_Service SHALL take `balance_paisa`, `oldest_unpaid_date` and `days_overdue` from the Ledger_Engine balance computation and SHALL NOT compute or store any Balance of its own.
3. THE Reminder_Service SHALL exclude from the listing every Customer whose Balance is zero or negative, every soft-deleted Customer and every Customer with Do_Not_Remind true.
4. THE Reminder_Service SHALL order Reminder_Candidates by `days_overdue` descending, then by `customer_name` ascending, then by `customer_id` ascending.
5. THE Reminder_Service SHALL set `has_phone` to true exactly when the Customer's Reminder_Settings hold a non-null Phone_Number, and to false otherwise.
6. THE Reminder_Service SHALL set `proof_available` to true exactly when a Proof_Crop exists for the Customer's Oldest_Unpaid_Entry, and to false otherwise, including when the Source of that Entry does not have the form `page:<page_id>:row<line_number>`.
7. THE Reminder_Service SHALL set `last_approved_at` to the approval timestamp of the Customer's most recent Reminder with Reminder_Status `approved`, or null when none exists, as information only; the value SHALL NOT block the creation or approval of a Reminder.
8. THE Reminder_Service SHALL set `open_draft_id` to the identifier of the Customer's Open_Draft, or null when none exists.
9. THE Reminder_Service SHALL apply the pagination rules of page-review Requirement 9 (`limit` default 50, minimum 1, maximum 200; `offset` default 0, minimum 0; response keys `items`, `total`, `limit`, `offset`), where `total` is the number of Reminder_Candidates before `limit` and `offset` are applied.
10. IF `limit` or `offset` is not an integer or lies outside its allowed range, THEN THE Reminder_Service SHALL return HTTP 422 with error_code `INVALID_PAGINATION` and return no items.
11. WHEN a Customer's Balance changes through a confirmed, unconfirmed, edited or deleted Entry, THE Reminder_Service SHALL reflect the new Balance in the next listing request without any cache refresh step.
12. WHEN no Reminder_Candidate exists, THE Reminder_Service SHALL return HTTP 200 with `items` as an empty list and `total` 0.

---

### Requirement 3: Draft a Reminder

**User Story:** As a shopkeeper, I want a ready, polite message in Urdu or Roman Urdu for a customer who owes me money, showing the amount, the oldest unpaid date and the proof from my own handwriting, so that I can remind them without writing the message myself.

#### Acceptance Criteria

1. WHEN `POST /reminders/drafts` receives a valid `customer_id`, `language` (`urdu` or `roman_urdu`), optional `shop_name` (1 to 100 characters after trimming leading and trailing whitespace) and optional `include_proof_note` (boolean, default true), THE Reminder_Service SHALL create a Reminder in Reminder_Status `draft`, store the trimmed `shop_name`, and return the Reminder with HTTP 201.
2. IF `language` is missing or is not `urdu` or `roman_urdu`, THEN THE Reminder_Service SHALL return HTTP 422 with error_code `INVALID_LANGUAGE` and create no Reminder.
3. IF the Customer identifier does not exist or the Customer is soft-deleted, THEN THE Reminder_Service SHALL return HTTP 404 with error_code `CUSTOMER_NOT_FOUND` and create no Reminder.
4. IF the Customer has Do_Not_Remind true, THEN THE Reminder_Service SHALL return HTTP 409 with error_code `CUSTOMER_DO_NOT_REMIND` and create no Reminder.
5. IF the Customer's Balance computed by the Ledger_Engine is zero or negative, THEN THE Reminder_Service SHALL return HTTP 409 with error_code `NO_BALANCE_DUE` and create no Reminder.
6. IF the Customer already has an Open_Draft, THEN THE Reminder_Service SHALL return HTTP 409 with error_code `DRAFT_ALREADY_OPEN` and the key `reminder_id` naming that Open_Draft, and create no Reminder.
7. THE Reminder_Service SHALL build the message text from the Message_Template of the chosen Reminder_Language, filled with: the Customer name exactly as stored, the Rupee_Text of the Balance, the Display_Date of the `oldest_unpaid_date` in the chosen Reminder_Language, and the `shop_name` when supplied.
8. THE Reminder_Service SHALL write the amount and the date with ASCII digits (0 to 9) in both Reminder_Languages, and SHALL NOT write any Urdu numeral (۰۱۲۳۴۵۶۷۸۹) in them; the Display_Date SHALL use ASCII digits for the day and the year.
9. THE Reminder_Service SHALL state in the message text an amount whose Rupee_Text equals the Customer's Balance at the time of drafting, and the Display_Date of the Customer's `oldest_unpaid_date` at the time of drafting, and SHALL NOT add, subtract or estimate any charge, fee, interest or rounding.
10. THE Reminder_Service SHALL store on the Reminder `balance_paisa` (integer), `oldest_unpaid_date` (ISO_8601_Date) and `days_overdue` (integer) with the values returned by the Ledger_Engine at drafting time, without recomputation.
11. THE Message_Template of each Reminder_Language SHALL contain, in this order: a greeting that addresses the Customer by name, one sentence stating the amount and the `oldest_unpaid_date` as fact, one sentence asking for payment when convenient for the Customer, and a closing sentence of thanks.
12. THE Message_Templates SHALL NOT contain any entry of the Tone_Denylist, any threat, any mention of legal, police or court action, any reference to other people being told, or any wording that blames or shames the Customer.
13. WHEN `include_proof_note` is true and a Proof_Crop exists, THE Reminder_Service SHALL add exactly one sentence to the message text, placed after the sentence stating the amount and date, that says the shopkeeper's own khata page photo is attached.
14. IF no Proof_Crop exists or `include_proof_note` is false, THEN THE Reminder_Service SHALL omit the proof sentence from the message text; and IF no Proof_Crop exists, THEN THE Reminder_Service SHALL set `proof_available` to false on the Reminder.
15. WHEN the Customer name is 1 to 200 characters of UTF-8 text, including Urdu script, THE Reminder_Service SHALL place the name in the message text identical to the stored value, and SHALL NOT truncate, transliterate, trim or normalise it.
16. WHEN a Reminder is created, THE Reminder_Service SHALL create one Audit_Record with action_type `reminder.draft`, record_type `reminder`, actor `shopkeeper`, and the Reminder fields as the after snapshot, in the same database transaction as the Reminder.
17. THE Reminder_Service SHALL NOT create the draft by calling Gemini or any other language model.
18. THE Reminder_Service SHALL NOT create, change or confirm any Entry, Customer, Alias or Page_Row while drafting a Reminder.
19. WHEN `GET /reminders/{reminder_id}` is requested for an existing Reminder, THE Reminder_Service SHALL return the Reminder including Reminder_Status, language, message text, `balance_paisa`, `oldest_unpaid_date`, `days_overdue`, `proof_available`, `proof_url` (null when no Proof_Crop exists), `proof_filename` (null when no Proof_Crop exists), `share_link` (null unless the Reminder_Status is `approved`), `share` (the Share_Object, as defined in Requirement 5, criterion 20), `approved_at` (null unless the Reminder_Status is `approved`) and the Customer name.
20. IF a reminder_id does not exist, THEN THE Reminder_Service SHALL return HTTP 404 with error_code `REMINDER_NOT_FOUND`.
21. WHEN `GET /reminders` is requested, THE Reminder_Service SHALL return Reminders ordered by creation timestamp descending, then by reminder_id descending, optionally filtered by `status` (one of `draft`, `approved`, `discarded`) and `customer_id`, using the pagination rules of Requirement 2, criteria 9 and 10.
22. IF `shop_name` is empty or longer than 100 characters after trimming, or `include_proof_note` is not a boolean, or `customer_id` is missing, THEN THE Reminder_Service SHALL return HTTP 422 with error_code `INVALID_REQUEST` and create no Reminder.
23. IF more than one validation or state check in criteria 2 to 6 and 22 fails for one request, THEN THE Reminder_Service SHALL return the error of the first failing check in this order: 22, 2, 3, 4, 5, 6.
24. IF `GET /reminders` receives a `status` value other than `draft`, `approved` or `discarded`, THEN THE Reminder_Service SHALL return HTTP 422 with error_code `INVALID_STATUS` and return no Reminders.

---

### Requirement 4: Proof Image

**User Story:** As a shopkeeper, I want to see, download and share in one tap the cropped image of my own handwritten line that created the oldest unpaid debt, so that I can show the customer the original entry together with my message.

#### Acceptance Criteria

1. WHEN a Reminder is drafted, THE Reminder_Service SHALL select the Oldest_Unpaid_Entry using the ledger-core FIFO_Allocation ordering (entry date ascending, amount descending, notes ascending with nulls last, Source ascending) so that its `entry_date` equals the `oldest_unpaid_date` returned by the Ledger_Engine.
2. WHEN a Reminder is drafted AND the Source of the Oldest_Unpaid_Entry has the form `page:<page_id>:row<line_number>` AND the matching Page_Row and Page_Image exist, THE Reminder_Service SHALL set `proof_url` of the Reminder to `/reminders/{reminder_id}/proof`.
3. WHEN a Reminder is drafted AND the Source of the Oldest_Unpaid_Entry is `manual`, is not of the form `page:<page_id>:row<line_number>`, or the matching Page_Row or Page_Image does not exist, THE Reminder_Service SHALL set `proof_url` of the Reminder to null.
4. WHEN `GET /reminders/{reminder_id}/proof` is requested AND the proof is available, THE Reminder_Service SHALL return the Crop of the proof Page_Row, produced by the same cropping rules as `GET /pages/{page_id}/rows/{row_id}/crop` (Crop_Padding, minimum size, 1,600 pixel limit, full-page fallback), as a Proof_Image with the headers `Content-Type: image/png` and `Cache-Control: private, no-store`.
5. WHEN `GET /reminders/{reminder_id}/proof?download=true` is requested AND the proof is available, THE Reminder_Service SHALL return the same image bytes as the request without `download`, with a `Content-Disposition` header of the form `attachment; filename="<Proof_Filename>"; filename*=UTF-8''<Proof_Filename percent-encoded per RFC 5987>`.
6. IF the Oldest_Unpaid_Entry recorded on the Reminder has Source `manual`, a Source that is not of the form `page:<page_id>:row<line_number>`, or a Page_Row or Page_Image that no longer exists, THEN THE Reminder_Service SHALL return HTTP 404 with error_code `PROOF_NOT_AVAILABLE` from the proof endpoint, SHALL NOT substitute the Crop of another Entry, and SHALL leave all stored Entries, Page_Rows and Page_Images unchanged.
7. IF a reminder_id does not exist, THEN THE Reminder_Service SHALL return HTTP 404 with error_code `REMINDER_NOT_FOUND` from the proof endpoint and SHALL NOT return any image bytes.
8. THE Reminder_Service SHALL resolve the proof Page_Row from the Oldest_Unpaid_Entry that was recorded on the Reminder at drafting time, so that the image the shopkeeper previewed is the image the shopkeeper downloads, even if a later Entry or payment changes the current Oldest_Unpaid_Entry.
9. THE Reminder_Service SHALL send Page_Image bytes and Crop bytes only to the shopkeeper's client in responses to the endpoint of this requirement and to no other destination, including the vision model and any analytics service.
10. THE Reminder_Service SHALL serve the proof image only through this endpoint and SHALL NOT embed image bytes or the proof URL in the Share_Link or in the message text.
11. WHEN the proof is available, THE Reminder_Service SHALL encode the Proof_Image as PNG, re-encoding the stored Crop when it has another format, so that the response body is a valid PNG that begins with the PNG signature and the `Content-Type` header equals `image/png`, with or without `download`.
12. WHEN `GET /reminders/{reminder_id}/proof` is requested without `download` AND the proof is available, THE Reminder_Service SHALL return a `Content-Disposition` header of the form `inline; filename="<Proof_Filename>"`, with the same Proof_Filename as the download form.
13. THE Reminder_Service SHALL derive the Proof_Filename from the Customer_Slug, so that for every Customer name, including names in Urdu script, emoji, path separators, quotation marks and control characters, the Proof_Filename is non-empty, matches the regular expression in the Proof_Filename definition, ends with `-proof.png`, and is at most 64 characters long.
14. WHEN a Reminder is drafted AND a Proof_Crop exists, THE Reminder_Service SHALL store the Proof_Filename on the Reminder and return it as `proof_filename`; and IF no Proof_Crop exists, THEN THE Reminder_Service SHALL return `proof_filename` null.
15. THE Reminder_Service SHALL return the stored Proof_Filename, unchanged, in every later response for that Reminder, including after the Customer is renamed.
16. THE Reminder_Service SHALL serve the proof endpoint under the existing CORS configuration of the application, so that a browser `fetch` from the allowed frontend origin can read the response body as a Blob, and THE Reminder_Service SHALL list `Content-Disposition` and `Content-Type` in the CORS exposed headers so that the frontend can read the file name.
17. WHILE the proof endpoint serves an image, THE Reminder_Service SHALL keep `Cache-Control: private, no-store` on the response and SHALL send the Proof_Image only to the shopkeeper's client.

---

### Requirement 5: Edit, Discard and Approve

**User Story:** As a shopkeeper, I want to read and change every reminder before it goes anywhere, and nothing to leave the system until I approve it, so that I stay in control of how I speak to my customers.

#### Acceptance Criteria

1. WHEN `PATCH /reminders/{reminder_id}` receives `message_text` for a Reminder in Reminder_Status `draft` and the text passes the validation in criterion 2, THE Reminder_Service SHALL replace the stored message text with the supplied text exactly as supplied (no trimming or other alteration) and return the updated Reminder.
2. IF `message_text` is empty after trimming whitespace, or is longer than 1,000 Unicode characters, THEN THE Reminder_Service SHALL return HTTP 422 with error_code `MESSAGE_TEXT_INVALID`, keep the stored message text unchanged, and create no Audit_Record.
3. WHEN a message text is changed and the new text differs from the stored text, THE Reminder_Service SHALL create exactly one Audit_Record with action_type `reminder.edit`, record_type `reminder`, actor `shopkeeper`, and snapshots of the message text before and after.
4. WHEN `POST /reminders/{reminder_id}/discard` targets a Reminder in Reminder_Status `draft`, THE Reminder_Service SHALL set the Reminder_Status to `discarded`, create exactly one Audit_Record with action_type `reminder.discard`, record_type `reminder` and actor `shopkeeper`, and return the Reminder with `share_link` null.
5. WHEN `POST /reminders/{reminder_id}/approve` targets a Reminder in Reminder_Status `draft` and none of the error conditions in criteria 7, 8 and 9 applies, THE Reminder_Service SHALL, as one atomic operation, set the Reminder_Status to `approved`, store `approved_at` as an ISO 8601 UTC timestamp, store the Share_Link, create exactly one Audit_Record with action_type `reminder.approve`, record_type `reminder` and actor `shopkeeper`, and return the Reminder including the Share_Link and the Share_Object.
6. IF a PATCH, discard or approve request targets a Reminder whose Reminder_Status is not `draft`, THEN THE Reminder_Service SHALL return HTTP 409 with error_code `REMINDER_NOT_DRAFT`, leave the Reminder unchanged, and create no Audit_Record.
7. IF an approve request targets a Customer who now has Do_Not_Remind true, THEN THE Reminder_Service SHALL return HTTP 409 with error_code `CUSTOMER_DO_NOT_REMIND`, keep the Reminder_Status `draft`, store no Share_Link, and create no Audit_Record.
8. IF an approve request targets a Customer whose current Balance or `oldest_unpaid_date`, as returned by the Ledger_Engine, differs from the values stored on the Reminder, THEN THE Reminder_Service SHALL return HTTP 409 with error_code `REMINDER_STALE`, include the current `balance_paisa` in the error body, keep the Reminder_Status `draft`, store no Share_Link, and create no Audit_Record, so that the shopkeeper discards the draft and drafts a new one.
9. IF an approve request targets a Customer who is soft-deleted, THEN THE Reminder_Service SHALL return HTTP 404 with error_code `CUSTOMER_NOT_FOUND`, keep the Reminder_Status `draft`, and create no Audit_Record.
10. THE Reminder_Service SHALL create a Share_Link only in the approve operation, and SHALL return `share_link` null for a Reminder in Reminder_Status `draft` or `discarded`.
11. THE Reminder_Service SHALL build the Share_Link from the message text stored at the moment of approval, so that the text decoded from the Share_Link equals the approved text exactly, including Urdu characters, line breaks and reserved URL characters.
12. WHEN a Reminder is approved, THE Reminder_Service SHALL use the Phone_Number in the Share_Link path if the Customer has one at that moment, and SHALL use the form without a number otherwise.
13. THE Reminder_Service SHALL provide no endpoint, background job, scheduler, webhook or setting that approves a Reminder, creates a Share_Link, or sends a message without a separate shopkeeper request to the approve endpoint for that one Reminder.
14. THE Reminder_Service SHALL provide no bulk approve operation, and each approve request SHALL affect exactly one Reminder.
15. THE Reminder_Service SHALL NOT call the WhatsApp Business API, any paid messaging API or any other network destination; the only outbound link it produces is the Share_Link text returned to the shopkeeper's client.
16. WHILE a Reminder is in Reminder_Status `approved`, THE Reminder_Service SHALL keep its message text, snapshot values and Share_Link unchanged, including after any later Balance change of the Customer.
17. WHEN a Reminder is approved, THE Reminder_Service SHALL include in the approve response the field `delivery` with the value `manual_share`, meaning that the shopkeeper still has to open the link and press send.
18. IF a PATCH, discard or approve request names a `reminder_id` that does not exist, THEN THE Reminder_Service SHALL return HTTP 404 with error_code `REMINDER_NOT_FOUND`, change nothing, and create no Audit_Record.
19. IF an approve request meets more than one error condition, THEN THE Reminder_Service SHALL evaluate them in this order and return only the first that applies: `REMINDER_NOT_FOUND`, `REMINDER_NOT_DRAFT`, `CUSTOMER_NOT_FOUND`, `CUSTOMER_DO_NOT_REMIND`, `REMINDER_STALE`.
20. THE Reminder_Service SHALL include in every Reminder response the Share_Object `share` with the keys `share_link`, `share_text`, `proof_url`, `proof_filename` and `proof_content_type`, where `proof_url`, `proof_filename` and `proof_content_type` (`image/png`) are non-null exactly when a Proof_Crop exists and are null otherwise.
21. WHILE a Reminder is in Reminder_Status `draft` or `discarded`, THE Reminder_Service SHALL return `share_link` null and `share_text` null in the Share_Object, and the proof fields of the Share_Object SHALL keep the values stated in criterion 20.
22. WHEN a Reminder is approved, THE Reminder_Service SHALL set `share_text` to the message text stored at the moment of approval, exactly as stored, so that `share_text` equals the text decoded from `share_link`, and SHALL return `share_link`, `share_text`, `proof_url`, `proof_filename` and `proof_content_type` in the approve response and in every later `GET /reminders/{reminder_id}` response for that Reminder.
23. THE Reminder_Service SHALL NOT send, upload or deliver any message or image when it builds the Share_Object; sharing SHALL happen only in the shopkeeper's client, after approval, through a user gesture, with `navigator.share({text, files})` where the browser supports sharing files and with the `share_link` otherwise.

---

### Requirement 6: Message Language, Tone and Formatting

**User Story:** As a shopkeeper, I want reminders that are respectful and correctly written in Urdu script or Roman Urdu, so that my customers feel respected and I keep their goodwill.

#### Acceptance Criteria

1. THE Message_Templates SHALL exist for exactly the Reminder_Languages `urdu` and `roman_urdu`, stored in one reviewed module so that wording can change without changing the Reminder_Service logic.
2. WHERE the Reminder_Language is `urdu`, THE Reminder_Service SHALL produce message text in Urdu script, and the client SHALL render it right-to-left.
3. THE Reminder_Service SHALL include in a Reminder the field `direction` with the value `rtl` for `urdu` and `ltr` for `roman_urdu`.
4. THE Reminder_Service SHALL compute Rupee_Text with integer arithmetic only, so that for every integer `amount_paisa` from 0 to 99,999,999,999 the parsed Rupee_Text equals the original `amount_paisa`.
5. THE Reminder_Service SHALL render a Balance of 125000 paisa as `Rs. 1,250`, a Balance of 125050 paisa as `Rs. 1,250.50`, and a Balance of 5 paisa as `Rs. 0.05`, using a comma as thousands separator and omitting the decimal part only when the paisa remainder is 0.
6. THE Reminder_Service SHALL write a date in the message as a Display_Date (not as `YYYY-MM-DD`) using ASCII digits 0-9 for the day and the year in both Reminder_Languages, while the stored and returned `oldest_unpaid_date` field remains an ISO_8601_Date.
7. WHEN the Customer name contains Urdu script and the Reminder_Language is `roman_urdu`, or the Customer name is in Latin letters and the Reminder_Language is `urdu`, THE Reminder_Service SHALL insert the stored name unchanged, character for character, and SHALL NOT transliterate or translate it.
8. WHEN a Customer name or `shop_name` contains characters of the opposite script direction to the Reminder_Language, THE Reminder_Service SHALL wrap that value in Unicode directional isolates (U+2068 before and U+2069 after) so that the surrounding sentence keeps its order.
9. THE Reminder_Service SHALL NOT insert the Customer's Phone_Number, the entry notes, the Page identifier or any stored value other than the Customer name, `shop_name`, Rupee_Text and dates into the message text.
10. IF the Reminder_Service returns an error, THEN THE Reminder_Service SHALL return an UPPER_SNAKE_CASE error code and a `message` in English, and, WHERE a Message_Catalog entry exists for that code, a `message_ur` in Urdu, consistent with page-review Requirement 9, criterion 8.
11. IF a Message_Template for the requested Reminder_Language is missing or a Customer name or `shop_name` is empty, THEN THE Reminder_Service SHALL return an error and SHALL NOT produce a Reminder or a partial message text.
12. THE Message_Templates SHALL contain no more than 500 characters of text before values are inserted, and THE Reminder_Service SHALL NOT truncate the Customer name, `shop_name`, Rupee_Text or Display_Date when inserting them.
13. THE Reminder_Service SHALL format a Display_Date with a pure function of the integer day, month and year, a fixed English month table (January to December) for `roman_urdu` and the Urdu month table in the Display_Date definition for `urdu`, with no locale dependency and no zero padding, so that `2026-10-03` gives `3 October 2026` for `roman_urdu` and `3 اکتوبر 2026` for `urdu`, and `2026-01-15` gives `15 January 2026` and `15 جنوری 2026`.
14. WHERE the Reminder_Language is `urdu`, THE Reminder_Service SHALL wrap the Display_Date and the Rupee_Text in Unicode directional isolates (U+2068 before and U+2069 after) so that the digits keep their left-to-right order inside the right-to-left sentence.

---

### Requirement 7: Reminder Audit, Privacy and Money Integrity

**User Story:** As a shopkeeper, I want a trace of every reminder I drafted and approved and a guarantee that reminders never change my balances or leak my customers' data, so that my ledger stays trustworthy and private.

#### Acceptance Criteria

1. THE Reminder_Service SHALL store and return every money value as an integer field whose name ends in `_paisa`, and SHALL NOT accept, store or return a float for money at any API boundary.
2. IF a request body supplies a money field as a float, a string or a boolean, THEN THE Reminder_Service SHALL reject the request with error_code `VALIDATION_ERROR`, SHALL create no Reminder and SHALL change no stored data.
3. THE Reminder_Service SHALL leave every Customer's Balance equal to the Balance the Ledger_Engine computes from Confirmed_Entries, after any sequence of settings, draft, edit, approve and discard requests, and SHALL create, edit or delete zero Entries.
4. WHEN the Reminder_Service changes Reminder_Settings or a Reminder, THE Reminder_Service SHALL create the Audit_Record for that change through the ledger-core audit writer in the same database transaction as the change, and SHALL use only the `actor` values `shopkeeper` and `system`.
5. IF the Audit_Record cannot be written, THEN THE Reminder_Service SHALL roll back the whole change, return an error body with error_code `INTERNAL_ERROR`, and leave the Reminder_Settings and Reminders as they were before the request.
6. WHEN the Reminder_Service discards Open_Drafts because a Customer became Do_Not_Remind, THE Reminder_Service SHALL create exactly one Audit_Record per discarded Reminder with action_type `reminder.discard`, record_type `reminder` and actor `system`.
7. THE Reminder_Service SHALL keep Customer names, amounts, phone numbers, message texts and image content out of application log lines at every log level.
8. THE Reminder_Service SHALL make zero outbound network calls, and SHALL contain no analytics, tracking or third-party calls.
9. THE Reminder_Service SHALL leave the request and response shapes of every existing ledger-core and page-review endpoint unchanged, and every existing backend test SHALL still pass.
10. THE Reminder_Service SHALL create the new tables (reminder settings, reminders) through an Alembic migration that applies without error to a database containing the ledger-core and page-review schemas, and that leaves the existing tables and their rows unchanged.
11. THE Reminder_Service SHALL return every error as a JSON body with `error_code` and `message`, SHALL NOT include stack traces or database error text in it, and SHALL use `application/json` for every response that is not an image.
12. THE repository `.env.example` files SHALL list `DEFAULT_COUNTRY_CODE`, `QUERY_USE_GEMINI`, `QUERY_GEMINI_TIMEOUT_SECONDS` and `GEMINI_QUERY_MODEL` by name with no secret values.
13. THE ledger-core Glossary table of Audit_Record action types SHALL list the action types added by this spec: `reminder_settings.update`, `reminder.draft`, `reminder.edit`, `reminder.approve`, `reminder.discard`.

---

### Requirement 8: Question Parsing with Gemini and the Fallback Parser

**User Story:** As a shopkeeper, I want to ask my khata a question by voice or text, in Urdu, Roman Urdu or English, and have it understood even when the internet or Gemini is down, so that I can get an answer while serving customers.

#### Acceptance Criteria

1. WHEN the Fallback_Parser receives a Transcript, THE Fallback_Parser SHALL match it after Name_Key normalisation against these Query_Grammar patterns and return Intent_Kind `customer_balance`, where `<name>` is the customer name text:
   - Roman Urdu: `<name> ka kitna udhaar hai`, `<name> ka kitna baqi hai`, `<name> ka balance kitna hai`, `<name> ka hisaab`, `<name> se kitna lena hai`.
   - Urdu script: `<name> کا کتنا ادھار ہے`, `<name> کا کتنا باقی ہے`, `<name> کا حساب`, `<name> سے کتنا لینا ہے`.
   - English: `how much does <name> owe`, `how much does <name> owe me`, `<name> balance`, `what does <name> owe`.
2. WHEN the Fallback_Parser receives a Transcript, THE Fallback_Parser SHALL match it after Name_Key normalisation against these Query_Grammar patterns and return Intent_Kind `total_outstanding`: `kul kitna udhaar hai`, `total baqi`, `سب کا کل ادھار`, `کل کتنا ادھار ہے`, `total outstanding`, `how much is owed in total`.
3. WHEN the Fallback_Parser receives a Transcript, THE Fallback_Parser SHALL match it after Name_Key normalisation against these Query_Grammar patterns and return Intent_Kind `top_overdue`: `sab se purana udhaar`, `kis ka udhaar sab se purana hai`, `سب سے پرانا ادھار`, `oldest debts`, `who owes the longest`.
4. WHEN a Transcript has one trailing question mark (`?`), Urdu question mark (`؟`) or full stop, or has leading, trailing or repeated whitespace, THE Fallback_Parser SHALL ignore these characters and SHALL match patterns case-insensitively, so that the Transcript returns the same Intent as the same Transcript without them.
5. THE Fallback_Parser SHALL treat these spellings as equal in every pattern: `udhaar` (`udhar`, `udhaar`, `ادھار`, `اُدھار`), `baqi` (`baqi`, `bakaya`, `باقی`, `بقایا`), `kitna` (`kitna`, `kitni`, `کتنا`, `کتنی`) and `hai` (`hai`, `he`, `hy`, `ہے`), and SHALL treat the Urdu letter variants folded by the Name_Key steps as equal.
6. IF a Transcript matches no Query_Grammar pattern, THEN THE Fallback_Parser SHALL return an Intent of Intent_Kind `unknown`.
7. THE Fallback_Parser SHALL return a `customer_name` that is a contiguous part of the Name_Key-normalised Transcript, and SHALL return a `customer_name` only for Intent_Kind `customer_balance`.
8. IF the name part of a `customer_balance` pattern is empty or contains only whitespace, THEN THE Fallback_Parser SHALL return Intent_Kind `unknown`.
9. THE Fallback_Parser SHALL return an Intent without raising an exception for every input string, including the empty string, strings of 100,000 characters and strings with control characters or unpaired surrogates, SHALL complete each call within 200 milliseconds for inputs up to 10,000 characters, and SHALL perform no network call and read no environment variable.
10. THE Query_Formatter SHALL render an Intent into a canonical question in `roman_urdu`, `urdu` or `english`, such that the Fallback_Parser applied to the rendered text returns an Intent equal to the original Intent (round trip: parse, then format, then parse) for every Intent whose kind is not `unknown` and whose `customer_name`, when present, is non-empty.
11. WHEN the Query_Service receives a Query, `QUERY_USE_GEMINI` is not `false` and `GEMINI_API_KEY` is set and non-empty, THE Query_Service SHALL call the Gemini_Extractor first with the Transcript, and SHALL wait at most the Gemini_Timeout (5 seconds unless `QUERY_GEMINI_TIMEOUT_SECONDS` is set).
12. THE Gemini_Extractor SHALL send only the Transcript text and a fixed instruction to Gemini, and SHALL NOT send any customer list, Balance, Entry, image or other ledger data.
13. THE Gemini_Extractor SHALL ask Gemini for a JSON object with the fields `kind` and `customer_name` only, and SHALL treat any other output shape, including non-JSON text, a JSON value that is not an object, a missing field or an extra field, as unusable.
14. IF the Gemini_Extractor reports a `kind` outside the Intent_Kind values, a non-string `customer_name`, a `customer_name` for a `kind` other than `customer_balance`, or an empty `customer_name` for `customer_balance`, THEN THE Query_Service SHALL treat the Gemini output as unusable.
15. IF the `customer_name` reported by Gemini is not a contiguous part of the Name_Key-normalised Transcript, THEN THE Query_Service SHALL treat the Gemini output as unusable, so that no invented name is accepted.
16. IF the Gemini_Extractor raises a ReadError of kind `busy`, `rate_limit`, `timeout`, `authentication`, `network`, `model_unavailable` or `invalid_response`, exceeds the Gemini_Timeout, or returns unusable output, THEN THE Query_Service SHALL run the Fallback_Parser on the same Transcript, set Parser_Used to `fallback`, and return a Query_Answer with no error status caused by the Gemini failure.
17. IF `GEMINI_API_KEY` is not set or is empty, or `QUERY_USE_GEMINI` is `false`, THEN THE Query_Service SHALL run the Fallback_Parser without any network call and set Parser_Used to `fallback`.
18. THE Query_Service SHALL NOT retry a Gemini call; one failed call SHALL lead directly to the Fallback_Parser, and each Query SHALL cause at most one Gemini call.
19. WHEN the Gemini_Extractor returns usable output with Intent_Kind `unknown` and the Fallback_Parser recognises a pattern, THE Query_Service SHALL use the Fallback_Parser Intent and set Parser_Used to `fallback`.
20. WHEN the Gemini_Extractor returns usable output with a kind other than `unknown`, THE Query_Service SHALL use that Intent and set Parser_Used to `gemini`.
21. THE Query_Service SHALL read the Gemini API key only from the environment variable `GEMINI_API_KEY`, and SHALL NOT write it to the repository, a log line, an error response or an Audit_Record.
22. THE Query_Service SHALL use the model named by `GEMINI_QUERY_MODEL` when set and non-empty, and the `ghost_reader` default model otherwise.

---

### Requirement 9: Query API and Answers from Ledger Balances

**User Story:** As a shopkeeper, I want a clear answer taken from my real ledger balances, so that I can trust what I hear without opening the book.

#### Acceptance Criteria

1. WHEN `POST /queries` receives a JSON body with `text` (1 to 500 Unicode characters after removing leading and trailing whitespace), optional `answer_language` (`urdu`, `roman_urdu` or `english`) and optional `customer_id`, THE Query_Service SHALL return a Query_Answer with HTTP 200.
2. IF `text` is missing, is empty after removing leading and trailing whitespace, or is longer than 500 Unicode characters after that removal, THEN THE Query_Service SHALL return HTTP 422 with error_code `QUERY_TEXT_INVALID` and SHALL change no stored data.
3. IF the request has a content type other than `application/json`, including any audio type, THEN THE Query_Service SHALL return HTTP 415 with error_code `UNSUPPORTED_MEDIA_TYPE` and read no body bytes as audio.
4. IF `answer_language` is present and is not one of `urdu`, `roman_urdu` or `english`, THEN THE Query_Service SHALL return HTTP 422 with error_code `INVALID_LANGUAGE`.
5. IF `answer_language` is absent, THEN THE Query_Service SHALL choose the Answer_Language `urdu` when the Transcript contains more Urdu-script letters than Latin letters, `roman_urdu` when the Transcript contains no more Urdu-script letters than Latin letters and matches a Roman Urdu pattern of the Query_Grammar, and `english` in every other case.
6. WHEN the accepted Intent has Intent_Kind `customer_balance` and the request has no `customer_id`, THE Query_Service SHALL resolve `customer_name` through the Name_Matcher against non-deleted Customers and their Aliases, and SHALL return the Match_Status and the Matching_Candidates (0 to 5, ordered from best match to weakest match).
7. WHEN the Match_Status is `exact`, THE Query_Service SHALL return in the Query_Answer the Customer, `balance_paisa`, `is_advance`, `days_overdue` and `oldest_unpaid_date` exactly as the Ledger_Engine computes them for that Customer, and an answer text that states the Balance.
8. WHEN the Match_Status is `probable` or `ambiguous`, THE Query_Service SHALL return the Matching_Candidates with no balance figures and an answer text that asks the shopkeeper to choose a Customer, and SHALL NOT pick a Customer on the shopkeeper's behalf.
9. WHEN the Match_Status is `none`, THE Query_Service SHALL return an empty Matching_Candidates list, no balance figures and an answer text that says no customer with that name was found, and SHALL NOT create a Customer.
10. WHEN the request includes `customer_id` of an existing, non-deleted Customer and the accepted Intent has Intent_Kind `customer_balance`, THE Query_Service SHALL answer for that Customer without name matching, so that the shopkeeper can resolve a `probable` or `ambiguous` result with a second request. WHEN the accepted Intent has any other Intent_Kind, THE Query_Service SHALL ignore `customer_id` for the answer.
11. IF `customer_id` is present and does not identify an existing, non-deleted Customer (including a deleted Customer), THEN THE Query_Service SHALL return HTTP 404 with error_code `CUSTOMER_NOT_FOUND` and no figures.
12. WHEN the accepted Intent has Intent_Kind `total_outstanding`, THE Query_Service SHALL return `total_outstanding_paisa` equal to the sum of the Balances greater than zero of all non-deleted Customers, and `customer_count` equal to the number of non-deleted Customers whose Balance is greater than zero. IF no such Customer exists, THEN both values SHALL be 0.
13. WHEN the accepted Intent has Intent_Kind `top_overdue`, THE Query_Service SHALL return from 0 to 5 non-deleted Customers with a Balance greater than zero, ordered by `days_overdue` descending and then by `balance_paisa` descending for equal `days_overdue`, each with `balance_paisa`, `days_overdue` and `oldest_unpaid_date`. IF no such Customer exists, THEN THE Query_Service SHALL return an empty list and an answer text that says nothing is overdue.
14. WHEN the accepted Intent has Intent_Kind `unknown`, THE Query_Service SHALL return no figures and an answer text that says the question was not understood and lists exactly three example questions, and SHALL NOT guess an answer.
15. WHEN the resolved Customer's Balance is zero, THE Query_Service SHALL return an answer text that states nothing is due.
16. THE Query_Service SHALL include in every Query_Answer the fields `intent`, `parser_used`, `match_status` (null unless Intent_Kind is `customer_balance`), `answer_language`, `answer_text` and `direction` (`rtl` for `urdu`, `ltr` for `roman_urdu` and `english`), and SHALL additionally include `message_ur` whenever `answer_language` is not `urdu`.
17. THE Query_Service SHALL take every figure from the Ledger_Engine balance computation and SHALL NOT store, cache or adjust a Balance.
18. THE Query_Service SHALL change no Entry, Customer, Alias, Page_Row, Reminder or Reminder_Settings, so that every Query is read-only. WHEN the Query states a payment or a new debt (for example "Ali ne 500 diye"), THE Query_Service SHALL produce Intent_Kind `unknown`.
19. THE Query_Service SHALL NOT store or log the Transcript, the extracted customer name or the answer text.
20. THE Query_Service SHALL return every money value as an integer field ending in `_paisa`, and SHALL convert to Rupee_Text only inside `answer_text`.
21. WHILE `QUERY_USE_GEMINI` is `false` or `GEMINI_API_KEY` is unset, THE Query_Service SHALL answer every supported Query without any outbound network connection.
22. IF Gemini returns a busy response, is unreachable, or gives no response within the Gemini_Timeout, THEN THE Query_Service SHALL return a Query_Answer with HTTP 200 and Parser_Used `fallback`, and SHALL NOT return an error to the shopkeeper for that reason.
23. IF Gemini returns output that is not a supported Intent_Kind or cannot be read as a valid Intent, THEN THE Query_Service SHALL discard that output, answer through the Fallback_Parser with Parser_Used `fallback`, and return HTTP 200.
24. WHILE no Gemini call is made, THE Query_Service SHALL return the Query_Answer within 500 milliseconds for a ledger of up to 1,000 non-deleted Customers.
25. WHEN the resolved Customer's Balance is negative, THE Query_Service SHALL return an answer text that states the Customer has paid in advance and gives the absolute value of the Balance as a positive Rupee_Text, with `is_advance` set to true.

---

### Requirement 10: Privacy and Third-Party Sharing

**User Story:** As a shopkeeper, I want to know exactly what leaves my phone and my server, so that my customers' data stays private.

#### Acceptance Criteria

1. WHEN the Gemini_Extractor calls the Gemini API, THE Query_Service SHALL include in the outbound request the Transcript text (1 to 500 characters) and the fixed extraction instruction, and SHALL NOT include any Customer name stored in the Ledger_Engine, Balance, Entry, Phone_Number, Reminder, Page_Image or Crop.
2. THE Query_Service SHALL call the Gemini API only from the Gemini_Extractor, and SHALL make no outbound network call from the Fallback_Parser, the Query_Formatter or the answer-building step.
3. THE Query_Service SHALL accept a Query only as a UTF-8 text string, and the backend SHALL expose no endpoint that accepts audio; speech recognition SHALL run in the browser with the Web Speech API.
4. IF a request to the backend carries an audio payload (any request whose declared content type begins with `audio/`), THEN THE backend SHALL reject it with error code `UNSUPPORTED_MEDIA_TYPE`, SHALL NOT store the payload, and SHALL NOT forward it to any service.
5. THE Reminder_Service SHALL make zero outbound network calls to any third party when it creates, approves or discards a Reminder; the Share_Link and the Share_Object SHALL leave the system only as text in the API response to the shopkeeper's client, and the Proof_Image SHALL leave the system only in the response of the proof endpoint to that client.
6. THE Query_Service and the Reminder_Service SHALL NOT include analytics, telemetry, tracking pixels, or any call to a third-party host other than the Gemini API call in criterion 1 and the Gemini call made by `ghost_reader` in criterion 7.
7. THE backend SHALL send a Page_Image only to the Gemini call made by `ghost_reader` and to the shopkeeper's client, and SHALL NOT send a Crop or a proof image to Gemini.
8. THE Query_Service SHALL write no Customer name, amount, Phone_Number or Transcript text into any application log line, at any log level, including log lines written when an error occurs.
9. IF the Gemini API call fails, exceeds the Gemini_Timeout, or is unavailable, THEN THE Query_Service SHALL use the Fallback_Parser for that Query, SHALL send no further data to any third party for that Query, and SHALL report Parser_Used as `fallback`.

---

### Requirement 11: Test Strategy and Property-Based Tests

**User Story:** As a developer, I want the behaviour proven by fast, offline, deterministic tests, so that I can change the code with confidence and never spend quota or leak data.

#### Acceptance Criteria

1. WHEN pytest is run from the repository root with `backend/.venv`, THE backend test suite SHALL execute every test named in this requirement and SHALL report a failure if any named test is missing, skipped or deselected.
2. THE backend tests SHALL supply a fake Intent_Extractor through an injectable factory as the only Gemini_Extractor, and SHALL make zero network calls and read no real `GEMINI_API_KEY` value.
3. THE backend test configuration SHALL reuse the page-review guard so that, for every test, any socket connection attempt fails that test and `GEMINI_API_KEY` is unset.
4. THE backend tests SHALL write images only to a per-test temporary directory, and SHALL leave no image file outside that directory after the suite finishes.
5. THE backend test suite SHALL include a Hypothesis property test PBT-RV-1 that runs at least 100 examples and asserts: for any integer `amount_paisa` from 0 to 99,999,999,999, parsing the Rupee_Text returns the same integer; and for any positive Balance, any valid ISO date and any Customer name of 1 to 100 characters, a drafted message in either Reminder_Language contains the Rupee_Text of the Balance and the Display_Date of the oldest unpaid Udhaar, and that Display_Date parses back to the same date (a round trip for both Reminder_Languages).
6. THE backend test suite SHALL include a Hypothesis property test PBT-RV-2 that runs at least 100 examples and asserts: for any Customer name of 1 to 100 characters, Balance, date, `shop_name` of 1 to 100 characters and Reminder_Language, the drafted message contains no entry of the Tone_Denylist; and every entry of the Tone_Denylist is absent from both Message_Templates.
7. THE backend test suite SHALL include a Hypothesis property test PBT-RV-3 that runs at least 100 examples and asserts: for any message text of 1 to 1,000 characters (including Urdu script, emoji, `&`, `=`, `#`, `+`, `%` and newlines) and any valid Normalised_Phone or no phone, decoding the `text` query parameter of the Share_Link returns the original text exactly, and the Share_Link path contains only the Normalised_Phone digits, or no digits when no phone is given.
8. THE backend test suite SHALL include a Hypothesis property test PBT-RV-4 that runs at least 100 examples and asserts: for any string, applying the Normalised_Phone operation twice gives the same result as applying it once; a valid result contains 8 to 15 ASCII digits and does not start with `0`; and replacing ASCII digits with the corresponding Arabic-Indic digits gives the same result.
9. THE backend test suite SHALL include a Hypothesis property test PBT-RV-5 that runs at least 100 examples and asserts: for any set of 0 to 20 Customers, 0 to 50 Entries and Reminder_Settings, `GET /reminders/candidates` returns exactly the non-deleted Customers with Balance greater than zero and Do_Not_Remind false, ordered by `days_overdue` descending, name ascending, identifier ascending, with each `balance_paisa` equal to an independent sum of confirmed Udhaar minus confirmed Jama.
10. THE backend test suite SHALL include a Hypothesis property test PBT-RV-6 that runs at least 100 examples and asserts: for any sequence of 1 to 30 draft, edit, discard, approve, set-do-not-remind and Balance-changing requests, a Share_Link exists exactly for Reminders in Reminder_Status `approved`; every approved Reminder was approved by one explicit approve request for that Reminder; no Reminder in Reminder_Status `approved` belongs to a Customer who was Do_Not_Remind at approval time; and every Customer's Balance equals the sum of its confirmed Udhaar minus confirmed Jama.
11. THE backend test suite SHALL include a Hypothesis property test PBT-RV-7 that runs at least 100 examples and asserts: for any set of confirmed Udhaar and Jama Entries, the Oldest_Unpaid_Entry selected by the Reminder_Service has an `entry_date` equal to the `oldest_unpaid_date` of the Ledger_Engine; and the Proof_Crop is present exactly when that Entry's Source has the `page:` form and the Page_Row and Page_Image exist.
12. THE backend test suite SHALL include a Hypothesis property test PBT-QV-1 that runs at least 100 examples and asserts: for any Intent, parsing the Query_Formatter output in each of the three languages returns an Intent equal to the original.
13. THE backend test suite SHALL include a Hypothesis property test PBT-QV-2 that runs at least 100 examples and asserts: for any string of 0 to 1,000 characters, the Fallback_Parser returns without raising an exception, and any returned `customer_name` is a contiguous substring of the Name_Key-normalised input.
14. THE backend test suite SHALL include a Hypothesis property test PBT-QV-3 that runs at least 100 examples and asserts: for any sequence of 1 to 20 Queries over any ledger, every Customer's Balance, every Entry and every Reminder is identical before and after the sequence, and each `balance_paisa` in an answer equals an independent sum of confirmed Udhaar minus confirmed Jama.
15. THE backend test suite SHALL include a Hypothesis property test PBT-QV-4 that runs at least 100 examples and asserts: for any outcome of the fake Gemini_Extractor (valid Intent, invented name, wrong shape, each ReadError-style kind, timeout), `POST /queries` returns HTTP 200; the accepted `customer_name` is a contiguous substring of the normalised Transcript; and Parser_Used is `fallback` whenever the Gemini output was unusable or an error occurred.
16. THE backend test suite SHALL include a Hypothesis property test PBT-QV-5 that runs at least 100 examples and asserts: for any set of 0 to 20 Customers, 0 to 3 Aliases per Customer and any written name, Match_Status `exact` returns the figures of exactly one Customer equal to the response of `GET /balances/{customer_id}`, and Match_Status `probable`, `ambiguous` and `none` return no figures.
17. THE backend test suite SHALL include one integration test for each of the following scenarios, each asserting the outcome stated: (a) the Roman Urdu question "Ahmed ka kitna baqi hai?" with Gemini unavailable is answered by the Fallback_Parser with the Customer's Balance; (b) the same question through a fake Gemini_Extractor is answered with Parser_Used `gemini`; (c) a complete draft, edit, approve flow for a page-sourced debt returns an approved Reminder with a Share_Link and a Proof_Crop; (d) a draft for a manual-only debt returns a Reminder with no Proof_Crop; (e) a Do_Not_Remind Customer is rejected at draft and rejected at approve with an error_code and no Reminder in `approved` status; (f) an approve request with a stale Balance is rejected with an error_code and the Reminder is left unchanged; (g) an audio content type is rejected with HTTP 415 and no Query is stored.
18. THE backend test suite SHALL include a test that fails when any module of the Reminder_Service or Query_Service imports an HTTP client other than the one already used by `ghost_reader` for Gemini, and a test that fails when the Message_Catalog lacks a non-empty Urdu text for any error_code defined by this spec.
19. THE backend test suite SHALL include a proof-image test that, for stored Crops in PNG, JPEG and WebP format, asserts: the response of `GET /reminders/{reminder_id}/proof` has HTTP 200, the `Content-Type` header `image/png`, the header `Cache-Control: private, no-store`, a body that begins with the PNG signature bytes `89 50 4E 47 0D 0A 1A 0A` and decodes as a valid PNG, a `Content-Disposition` header starting with `inline` that contains `filename="<Proof_Filename>"`, and, with `download=true`, a `Content-Disposition` header that starts with `attachment` and contains both the ASCII `filename="<Proof_Filename>"` and the `filename*=UTF-8''` form, with identical body bytes in both cases.
20. THE backend test suite SHALL include a Hypothesis property test PBT-RV-8 that runs at least 100 examples and asserts: for any Customer name of 0 to 200 Unicode characters (including Urdu script, emoji, `/`, `\`, `..`, quotation marks, NUL and other control characters, and whitespace-only strings) and any customer_id, the Proof_Filename is non-empty, is at most 64 characters long, matches `^reminder-[a-z0-9]+(-[a-z0-9]+)*-proof\.png$`, ends with `-proof.png` and contains no path separator, quotation mark or control character; and a name that has no ASCII letters or digits yields a Proof_Filename derived from the customer_id or the text `customer`.
21. THE backend test suite SHALL include a share-object test that asserts: for a Reminder in Reminder_Status `draft` or `discarded`, `share.share_link` and `share.share_text` are null and the proof fields are non-null exactly when a Proof_Crop exists; after approval, `share.share_text` equals the approved message text, the text decoded from `share.share_link` equals `share.share_text`, `share.proof_url` equals `/reminders/{reminder_id}/proof`, `share.proof_filename` equals the `proof_filename` of the Reminder, `share.proof_content_type` equals `image/png`, and the approve response and a later `GET /reminders/{reminder_id}` return identical Share_Objects; and for a Reminder without a Proof_Crop, all three proof fields are null.
22. THE backend test suite SHALL include a test that asserts the proof endpoint response is readable from the configured frontend origin: a request with an `Origin` header of an allowed origin receives `Access-Control-Allow-Origin` for that origin, and `Content-Disposition` appears in `Access-Control-Expose-Headers`.
23. THE backend test suite SHALL treat every test named in criteria 19 to 22 and 24 as REQUIRED under the Delivery_Rule, and the tasks phase SHALL NOT mark any of these test sub-tasks as optional.
24. THE backend test suite SHALL include a Hypothesis property test PBT-RV-9 that runs at least 100 examples and asserts: for any valid calendar date from year 1000 to 9999 and each Reminder_Language, parsing the Display_Date produced by the formatter returns the same date; the Display_Date has a day without leading zero, a four-digit year and ASCII digits only; the month name comes from the fixed table of the Reminder_Language; and the formatter gives the same result when the process locale changes.
