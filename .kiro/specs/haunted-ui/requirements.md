# Requirements Document

## Introduction

**haunted-ui** is the mobile-first web frontend of Revenant Ledger. It lets a small shopkeeper photograph a handwritten ledger page, watch the ink lift off the paper into ghostly entry cards, check every line, see per-customer balances, send polite WhatsApp reminders and ask the khata questions by voice or text. It talks only to the existing FastAPI backend (specs **ledger-core**, **ghost-reader**, **page-review** and **reminders-and-voice**) and adds no backend endpoint.

**Scope.** Frontend only, in a new top-level `frontend/` folder. The screens are: Camera/Upload, Page Review, Customers & Balances, Reminders, Question Box, and Old-Register Audit Report. Out of scope for this spec: manual entry creation, customer merge and customer deletion screens, alias management screens, and any backend change.

**Recorded deviation from the workspace tech rule.** The workspace `tech` rule names Next.js (App Router) for the frontend. The user explicitly chose React + Vite + TypeScript + Tailwind CSS for this spec, and this spec follows the user. Vitest and React Testing Library are used for component tests, as the tech rule states Vitest for the frontend. Playwright is added for one end-to-end test.

**Backend facts this spec relies on** (read from `backend/app/routers/`, `backend/app/main.py`, `backend/app/schemas/` and `backend/app/services/messages.py`):

- Endpoints used: `POST /pages`, `GET /pages`, `GET /pages/{page_id}`, `POST /pages/{page_id}/read`, `GET /pages/{page_id}/image`, `GET /pages/{page_id}/rows`, `GET|PATCH /pages/{page_id}/rows/{row_id}`, `POST /pages/{page_id}/rows/{row_id}/confirm|reject|restore`, `GET /pages/{page_id}/rows/{row_id}/customer-matches`, `POST /pages/{page_id}/rows/{row_id}/customer`, `GET /pages/{page_id}/rows/{row_id}/crop`, `POST /pages/{page_id}/confirm-all`, `GET /pages/{page_id}/audit-report`, `GET /customer-matches?name=`, `POST /imports`, `GET /imports/{import_id}`, `POST /imports/{import_id}/resume`, `POST /imports/{import_id}/audit-reports`, `GET|POST /customers`, `GET|PATCH /customers/{customer_id}`, `GET /balances`, `GET /balances/{customer_id}`, `GET /entries`, `GET /entries/{entry_id}/audit`, `GET /customers/{customer_id}/audit`, `GET /summary`, `GET|PUT /customers/{customer_id}/reminder-settings`, `GET /reminders/candidates`, `POST /reminders/drafts`, `GET /reminders`, `GET /reminders/{reminder_id}`, `PATCH /reminders/{reminder_id}`, `POST /reminders/{reminder_id}/discard`, `POST /reminders/{reminder_id}/approve`, `GET /reminders/{reminder_id}/proof` and `POST /queries`.
- Error body shape: `{error_code, message}` plus optional `message_ur`, `page_id`, `retry_after_seconds`, `missing_fields`, `rejected_files`, `reminder_id`, `balance_paisa`. The reader errors also send a `Retry-After` header.
- Correction endpoint: a correction of an AI-read value is a `PATCH /pages/{page_id}/rows/{row_id}`; the backend writes the Correction_Record itself and reports `CORRECTION_LOG_FAILED` as a notice inside a 200 response.
- Re-submitting an unchanged value in a PATCH changes nothing on the server (the confidence stays as the reader reported it). The backend therefore has no "I checked this field" call; the lantern acknowledgement of Requirement 11 is client-side state, and the row's confirm request is the shopkeeper's explicit decision.
- The backend CORS default allows only `http://localhost:3000` and the headers `Content-Type` only. The Vite dev server therefore runs on port 3000.
- Reminder drafts support the languages `urdu` and `roman_urdu` only. Question answers support `urdu`, `roman_urdu` and `english`.
- Bounding boxes are normalised coordinates from 0 to 1. A box can be the full-page fallback for an unknown location.

**Delivery_Rule (test tasks are required).** Every test task produced from this spec, including component tests and the end-to-end test, is REQUIRED. The tasks phase SHALL NOT postfix any test sub-task with `*`, and the task executor SHALL implement every test sub-task. A feature task is not done until its tests are written and passing. Backend commands (if any are needed, for example to start the real API for manual checks) run from the repository root with `backend/.venv`.

## Glossary

- **Frontend**: The React + Vite + TypeScript + Tailwind CSS web application in `frontend/`.
- **Backend**: The existing Revenant Ledger FastAPI service.
- **API_Client**: The Frontend module that sends every request to the Backend and turns every failure into an Api_Error.
- **API_Base_URL**: The value of `VITE_API_URL`, or `http://localhost:8000` when the variable is unset or blank.
- **Api_Error**: The Frontend object built from a failed request, with `error_code`, `http_status`, `message`, optional `message_ur`, and the optional pass-through fields `page_id`, `retry_after_seconds`, `missing_fields`, `rejected_files`, `reminder_id` and `balance_paisa`.
- **Network_Failure**: A request that produced no HTTP response (offline, DNS failure, connection refused, CORS block) or a response body that is not valid JSON where JSON is required. The Frontend gives it the client-side code `NETWORK_ERROR`.
- **Error_Screen**: A friendly full-width panel or page that explains one Api_Error to the shopkeeper in the active Language, with an icon, a plain sentence, and one or more action buttons.
- **Error_Catalog**: The Frontend table that maps every known `error_code` to an icon, an Error_Screen text in each Language, and the actions offered.
- **Language**: One of `ur` (Urdu script, right-to-left), `roman` (Roman Urdu, left-to-right) or `en` (English, left-to-right).
- **Language_Switch**: The control that changes the Language.
- **RTL_Layout**: A layout with `dir="rtl"` on the document or subtree, with mirrored horizontal order, alignment and directional icons.
- **Theme**: The dark "haunted ledger" visual style: dark background, paper texture on ledger surfaces, lantern glow, Noto Nastaliq Urdu for Urdu text.
- **Lantern_Glow**: A warm, pulsing amber glow around a field value that the reader reported with Field_Confidence `low`, or flagged `unclear`, until the shopkeeper acknowledges it.
- **Field_Confidence**: The Backend value `high`, `medium` or `low` for a field of a Page_Row.
- **Unclear_Field**: A field of a Page_Row whose `unclear` flag is true; its `current` value is null.
- **Acknowledged_Field**: A field whose Lantern_Glow the shopkeeper has cleared in the current session by an explicit tap, or by a successful edit of that field.
- **Page_Row**: A `PageRowRead` object from the Backend: five fields (`date`, `customer`, `item`, `amount_paisa`, `type`), `status` (`proposed`, `confirmed`, `rejected`), `bbox`, `crop_url`, `warnings`, `missing_fields`, `complete`, `eligible_for_confirm_all`, `customer_link`, `match` and duplicate information.
- **Page_Card**: The Frontend card that shows one Page_Row.
- **Ink_Lift_Animation**: The signature effect in which the handwriting on the page photo lifts off line by line (using each Page_Row `bbox`) and floats into the Page_Cards.
- **Reduced_Motion**: The browser preference `prefers-reduced-motion: reduce`.
- **Rupee_Display**: The text form of an `amount_paisa` integer for the shopkeeper: whole rupees with thousands separators, then `.` and two digits only when the paisa remainder is not zero, computed with integer division and remainder.
- **Paisa**: The integer unit for all money values; 100 paisa equal 1 rupee.
- **Share_Object**: The `share` object of a Reminder response: `share_link`, `share_text`, `proof_url`, `proof_filename`, `proof_content_type`.
- **Web_Share**: The browser call `navigator.share({text, files})`, usable when `navigator.canShare({files})` is true.
- **Speech_Input**: Speech recognition in the browser through the Web Speech API (`SpeechRecognition` or `webkitSpeechRecognition`), where the Backend receives text only.
- **Speech_Output**: Reading text aloud in the browser through `speechSynthesis`.
- **Voice_Notice**: The one-time notice shown before the first use of Speech_Input that says the browser may send the recorded speech to the browser vendor's speech service.
- **Mock_Backend**: The in-process fake of the Backend API used by the Playwright test, which serves fixed JSON and PNG responses and sends no request to the real Backend or to Gemini.
- **Delivery_Rule**: The rule in the Introduction that makes every test task required.
- **Demo_Mode**: The Frontend state in which every Backend call is answered from the Demo_Fixture by the Demo_Adapter, so that no request reaches the API_Base_URL.
- **Demo_Fixture**: The JSON file `frontend/src/demo/fixtures/demo-fixture.json`, recorded from a real local Backend run, plus the local image assets in `frontend/src/demo/assets/` (the sample page photo, the line crops and the proof image).
- **Demo_Adapter**: The Frontend module that sits behind the API_Client while Demo_Mode is on and returns Backend-shaped responses and Backend-shaped Api_Errors from the Demo_Fixture and the Demo_Store.
- **Demo_Store**: The in-memory state of the current Demo_Mode session that holds the changes the shopkeeper makes in the demo (edits, confirms, customer links, reminder drafts). It is discarded when Demo_Mode ends or the page reloads.
- **Demo_Badge**: The non-dismissible label "Demo" with an icon, shown on every screen while Demo_Mode is on.
- **Fixture_Recorder**: The script `frontend/scripts/record-demo-fixture.py` that records the Demo_Fixture from a local Backend.

## Requirements

### Requirement 1: Project Setup and Configuration

**User Story:** As a developer, I want a clean Vite + React + TypeScript + Tailwind project in `frontend/` that finds the Backend through one variable, so that I can run, build and test the Frontend with standard commands.

#### Acceptance Criteria

1. THE Frontend SHALL live in the top-level folder `frontend/` and use React, Vite, TypeScript and Tailwind CSS.
2. THE Frontend SHALL read the API_Base_URL from `VITE_API_URL` and SHALL use `http://localhost:8000` when the variable is unset, empty, or contains only whitespace.
3. THE Frontend SHALL strip exactly one trailing `/` from the API_Base_URL before building request URLs, so that `http://x/` becomes `http://x` and `http://x//` becomes `http://x/`.
4. THE Frontend SHALL provide `frontend/.env.example` that lists the variable name `VITE_API_URL` with no secret value, and SHALL read no Gemini key or other secret.
5. THE Frontend SHALL configure the Vite development server to listen on port 3000, so that the Backend default CORS origin `http://localhost:3000` accepts its requests.
6. THE Frontend SHALL provide the npm scripts `dev`, `build`, `preview`, `test` (Vitest, single run, exits after one pass), `test:e2e` (Playwright) and `lighthouse`.
7. THE Frontend SHALL record the Next.js-to-Vite deviation of the Introduction in `frontend/README.md`.
8. THE Frontend SHALL send only the request header `Content-Type` that the Backend CORS configuration allows, and SHALL set no custom request header.
9. THE Frontend SHALL be a single-page application with client-side routes for the six screens (Camera/Upload, Page Review, Customers & Balances, Reminders, Question Box, Old-Register Audit Report) and the privacy page, as listed in Requirement 17, so that the Backend needs no server-side rendering support.
10. WHEN a user opens a client-side route URL directly or reloads the browser on it, THE Frontend SHALL show the screen for that route without a request to the Backend for an HTML page at that path.
11. IF a user opens a URL that matches none of the defined routes, THEN THE Frontend SHALL show the not-found screen of Requirement 17, criterion 2.
12. WHEN the command `npm run build` runs in `frontend/` with dependencies installed, THE Frontend SHALL finish with exit code 0 and report zero TypeScript errors.
13. WHEN the command `npm test` runs in `frontend/`, THE Frontend SHALL run the Vitest suite once and exit with code 0 only if every test passes.
14. THE Frontend SHALL list `VITE_DEMO_MODE` in `frontend/.env.example` with the value `false` and no secret, and `frontend/README.md` SHALL document Demo_Mode as defined in Requirement 20.

### Requirement 2: API Client and Error Handling

**User Story:** As a shopkeeper, I want every failure to be understood by the app, so that I never see a blank screen or a raw error.

#### Acceptance Criteria

1. THE API_Client SHALL send every Backend request to the API_Base_URL and to no other host.
2. WHEN the Backend answers with a non-2xx status and a JSON body that contains `error_code` and `message`, THE API_Client SHALL throw an Api_Error that carries those fields, the `http_status`, and every pass-through field present in the body.
3. IF the Backend answers with a non-2xx status and a body that is not the Backend error shape (not valid JSON, or valid JSON missing `error_code` or `message`), THEN THE API_Client SHALL throw an Api_Error whose `error_code` is `HTTP_ERROR` and whose `http_status` is the response status.
4. IF a request ends in a Network_Failure (no response received, connection refused, or DNS failure), THEN THE API_Client SHALL throw an Api_Error with `error_code` `NETWORK_ERROR` and no `http_status`.
5. IF a request receives no complete response within 30 seconds, THEN THE API_Client SHALL abort the request and throw an Api_Error with `error_code` `NETWORK_ERROR`. The page upload (`POST /pages`) and import upload (`POST /imports`) use the longer limit of 60 seconds stated in Requirements 8 and 15.
6. WHEN a non-2xx response carries `retry_after_seconds` as a non-negative whole number in the body, THE API_Client SHALL expose that value in the Api_Error; WHEN the body has none but the response has a `Retry-After` header whose value is a non-negative whole number of seconds, THE API_Client SHALL expose the header value instead; IF neither is a valid non-negative whole number, THEN THE API_Client SHALL leave `retry_after_seconds` undefined.
7. THE API_Client SHALL send every amount as a JSON integer number of Paisa and SHALL never send a decimal number or a numeric string for a field whose name ends in `_paisa`.
8. IF a caller supplies a `_paisa` value that is not a safe integer, THEN THE API_Client SHALL reject the call with an Api_Error whose `error_code` is `VALIDATION_ERROR` before any request is sent.
9. THE API_Client SHALL send page photos and import files as `multipart/form-data` and every other request body as JSON.
10. THE API_Client SHALL describe each endpoint with a TypeScript type that mirrors the Backend response model, with every `*_paisa` field typed as an integer-valued `number`.
11. WHEN the Backend answers a list endpoint with a 2xx status, THE API_Client SHALL return the `items`, `total`, `limit` and `offset` of the `Paginated` model, and SHALL send `limit` and `offset` only as non-negative whole numbers.
12. THE API_Client SHALL not retry a failed request on its own; a retry happens only through a button the shopkeeper presses.
13. THE API_Client SHALL set no cookie, store no token and read no credential, because the Backend is single-shopkeeper and has no authentication.

### Requirement 3: Friendly Screens for Every Backend Error Code

**User Story:** As a shopkeeper, I want a clear, kind explanation and a button that helps me, whatever goes wrong, so that I can carry on without reading technical text.

#### Acceptance Criteria

1. THE Error_Catalog SHALL contain an entry for every `error_code` of the Backend `ErrorCode` catalog: `PAGE_NOT_FOUND`, `ROW_NOT_FOUND`, `PAGE_IMAGE_MISSING`, `PAGE_ALREADY_UPLOADED`, `PAGE_ALREADY_READ`, `PAGE_READ_IN_PROGRESS`, `INVALID_YEAR`, `INVALID_PAGE_NUMBER`, `MISSING_REQUIRED_FIELD`, `IMAGE_EMPTY`, `IMAGE_TOO_LARGE`, `IMAGE_UNSUPPORTED_FORMAT`, `IMAGE_UNDECODABLE`, `READER_BUSY`, `READER_RATE_LIMITED`, `READER_TIMEOUT`, `READER_MODEL_UNAVAILABLE`, `READER_UNREACHABLE`, `READER_INVALID_RESPONSE`, `READER_TOO_MANY_ROWS`, `READER_NOT_CONFIGURED`, `INVALID_AMOUNT`, `FLOAT_MONEY_VALUE`, `INVALID_DATE_FORMAT`, `INVALID_ENTRY_TYPE`, `VALIDATION_ERROR`, `NO_FIELDS_TO_UPDATE`, `ROW_ALREADY_CONFIRMED`, `ROW_ALREADY_REJECTED`, `ROW_NOT_REJECTED`, `ROW_INCOMPLETE`, `DUPLICATE_ENTRY`, `CUSTOMER_NOT_FOUND`, `ALIAS_ALREADY_EXISTS`, `TOTAL_MISMATCH_UNACKNOWLEDGED`, `TOO_MANY_PAGES`, `IMPORT_TOO_LARGE`, `NO_VALID_PAGES`, `IMPORT_NOT_FOUND`, `IMPORT_IN_PROGRESS`, `REPORT_NOT_AVAILABLE`, `INVALID_PAGINATION`, `INTERNAL_ERROR`, `INVALID_PHONE`, `CUSTOMER_DO_NOT_REMIND`, `NO_BALANCE_DUE`, `DRAFT_ALREADY_OPEN`, `INVALID_LANGUAGE`, `INVALID_REQUEST`, `INVALID_STATUS`, `REMINDER_NOT_FOUND`, `REMINDER_NOT_DRAFT`, `REMINDER_STALE`, `MESSAGE_TEXT_INVALID`, `PROOF_NOT_AVAILABLE`, `QUERY_TEXT_INVALID` and `UNSUPPORTED_MEDIA_TYPE`.
2. THE Error_Catalog SHALL also contain an entry for each code that ledger-core and the Backend error handlers emit outside that catalog: `ENTRY_NOT_FOUND`, `ALREADY_CONFIRMED`, `ALREADY_PROPOSED`, `MANUAL_UNCONFIRM`, `NON_ZERO_BALANCE`, `MERGE_SOURCE_MISMATCH`, `SELF_MERGE`, `INVALID_MONTH_FORMAT`, the HTTP-status names the Backend uses for unstructured errors (for example `NOT_FOUND` and `METHOD_NOT_ALLOWED`), and the client-side codes `NETWORK_ERROR` and `HTTP_ERROR`.
3. THE Error_Catalog SHALL contain, for the notice code `CORRECTION_LOG_FAILED` and for the skip reasons `CUSTOMER_UNRESOLVED`, `UNCLEAR_FIELD`, `LOW_CONFIDENCE` and `READ_INTERRUPTED`, a text of 1 to 120 characters in each Language, so that notices and skipped rows are explained in the same way.
4. THE Error_Catalog SHALL give each entry a text of 1 to 200 characters in each of the three Languages written by the Frontend, so that the Error_Screen does not depend on the Backend `message_ur`.
5. WHEN an Api_Error has an `error_code` that is not in the Error_Catalog, THE Frontend SHALL show a generic Error_Screen in the active Language with a "try again" action that repeats the last user action once per press.
6. WHEN an Api_Error has an `error_code` that is not in the Error_Catalog and the active Language is Urdu and the Api_Error has a non-empty `message_ur`, THE Frontend SHALL show that `message_ur` as the detail line of the Error_Screen.
7. IF the data for a placeholder in an Error_Catalog text (such as `{page_id}` or `{max_mb}`) is absent from the Api_Error, THEN THE Frontend SHALL show the Error_Screen text with that placeholder and its surrounding clause removed, so that no `{...}` token is ever visible on an Error_Screen.
8. THE Frontend SHALL show the Backend English `message` only inside a collapsible "details" element that is closed on first render, and SHALL never show it as the main text of an Error_Screen.
9. WHEN the error is `READER_BUSY`, `READER_RATE_LIMITED`, `READER_TIMEOUT` or `READER_UNREACHABLE`, THE Error_Screen SHALL tell the shopkeeper that the photo is safe, SHALL show a countdown in whole seconds starting at `retry_after_seconds` when that value is present and between 1 and 3600, SHALL show no countdown when it is absent, and SHALL offer a "read again" button that calls `POST /pages/{page_id}/read` for the `page_id` of the Api_Error.
10. WHILE the countdown of an Error_Screen is above zero, THE "read again" button SHALL stay visible and enabled, so that the shopkeeper can retry earlier on purpose.
11. WHEN the error is `READER_MODEL_UNAVAILABLE`, `READER_INVALID_RESPONSE` or `READER_NOT_CONFIGURED`, THE Error_Screen SHALL tell the shopkeeper that the photo is safe and SHALL offer a "read again" button that calls `POST /pages/{page_id}/read` for the `page_id` of the Api_Error.
12. WHEN the error is `READER_TOO_MANY_ROWS`, THE Error_Screen SHALL tell the shopkeeper that the photo is safe and SHALL offer a "take a new photo of half the page" button that opens the camera/upload screen, and SHALL NOT offer a "read again" button.
13. WHEN the error is `PAGE_ALREADY_UPLOADED` and carries a `page_id`, THE Error_Screen SHALL offer a button that opens that page, and a second button that uploads the same photo again with `allow_duplicate` set to `true` only after the shopkeeper presses it.
14. WHEN the error is `PAGE_READ_IN_PROGRESS`, THE Error_Screen SHALL offer a "check again" button that reloads the page.
15. WHEN the error is `PAGE_ALREADY_READ`, THE Error_Screen SHALL offer a button that opens the page review.
16. WHEN the error is `IMAGE_TOO_LARGE`, `IMAGE_EMPTY`, `IMAGE_UNSUPPORTED_FORMAT` or `IMAGE_UNDECODABLE`, THE Error_Screen SHALL offer a "take another photo" button that opens the camera/upload screen.
17. WHEN the error is `ROW_INCOMPLETE` and carries `missing_fields`, THE Page_Card SHALL mark each named field as missing and open the editor of the first named field, with the other named fields still marked as missing.
18. WHEN the error is `DUPLICATE_ENTRY`, THE Page_Card SHALL tell the shopkeeper that the same entry already exists and SHALL offer a "reject this line" button as the only action, because the Backend refuses to confirm a duplicate.
19. WHEN the error is `REMINDER_STALE`, THE Error_Screen SHALL show the current balance from the `balance_paisa` field in Rupee_Display and SHALL offer a button that discards the draft and creates a new draft.
20. WHEN the error is `DRAFT_ALREADY_OPEN` and carries `reminder_id`, THE Error_Screen SHALL offer a button that opens that draft.
21. WHEN the error is `CUSTOMER_DO_NOT_REMIND`, `NO_BALANCE_DUE`, `REMINDER_NOT_DRAFT` or `PROOF_NOT_AVAILABLE`, THE Error_Screen SHALL explain in one sentence of at most 140 characters what is blocked and SHALL offer a button back to the previous screen.
22. WHEN the error is `NETWORK_ERROR`, THE Error_Screen SHALL tell the shopkeeper that the phone cannot reach the ledger server, SHALL say that nothing was lost, and SHALL offer a "try again" button that repeats the last user action once per press.
23. IF a repeated action after `NETWORK_ERROR` fails again, THEN THE Frontend SHALL show the `NETWORK_ERROR` Error_Screen again, SHALL keep the shopkeeper's unsaved input on the screen, and SHALL keep the "try again" button available.
24. WHEN the error is `INTERNAL_ERROR` or `HTTP_ERROR` with an HTTP status from 500 to 599, THE Error_Screen SHALL tell the shopkeeper that the server had a problem and SHALL offer a "try again" button.
25. WHEN a request fails with `TOTAL_MISMATCH_UNACKNOWLEDGED`, THE Frontend SHALL show the page total difference in Rupee_Display and a plain-language acknowledgement checkbox that is unticked by default, and SHALL repeat the confirm-all request with `acknowledge_total_mismatch` set to `true` only after the shopkeeper ticks it and presses confirm.
26. WHEN a 200 response carries a notice with code `CORRECTION_LOG_FAILED`, THE Frontend SHALL show a dismissible message that the change is saved and that only the correction record failed, and SHALL keep the message visible until the shopkeeper dismisses it.
27. WHEN an Error_Screen is shown for a blocking error, THE Error_Screen SHALL announce its text to assistive technology through a live region with the role `alert`, and WHEN a notice is shown, THE Frontend SHALL announce it through a live region with the role `status`.
28. THE Error_Screen SHALL use the same large-button and icon style as the rest of the Frontend and SHALL show a lantern or ghost illustration that carries no information beyond the text, with empty alternative text so that assistive technology skips it.

### Requirement 4: Languages, Right-to-Left Layout and Fonts

**User Story:** As a shopkeeper who reads Urdu better than English, I want the whole app in Urdu, Roman Urdu or English, so that I understand every screen.

#### Acceptance Criteria

1. THE Language_Switch SHALL be visible on every screen and SHALL offer exactly three choices labelled in their own script: "اردو", "Roman Urdu" and "English".
2. WHEN the shopkeeper chooses a Language, THE Frontend SHALL change all interface text to that Language within 200 ms and without a page reload, and SHALL set the `lang` attribute of the document to `ur`, `ur-Latn` or `en` respectively.
3. WHEN the Language is Urdu, THE Frontend SHALL apply an RTL_Layout to the whole document, set `dir="rtl"`, and mirror horizontal order, text alignment, padding, margins, progress direction and directional icons.
4. WHEN the Language is Roman Urdu or English, THE Frontend SHALL apply `dir="ltr"`.
5. WHEN the shopkeeper chooses a Language, THE Frontend SHALL store it in `localStorage` under one key.
6. WHEN the Frontend starts and `localStorage` holds one of the three valid Language values, THE Frontend SHALL restore that Language.
7. IF the Frontend starts and `localStorage` holds no value, an unreadable value, or a value that is not one of the three valid Languages, THEN THE Frontend SHALL use Urdu when the browser language starts with `ur`, and English otherwise, and SHALL continue to work without showing an error.
8. THE Frontend SHALL provide a text for every interface string in all three Languages, so that no screen shows a translation key, an empty string, or a string of another Language because a translation is missing.
9. THE Frontend SHALL render Urdu-script text in the font Noto Nastaliq Urdu, with a line height of at least 1.8 times the font size so that tall Nastaliq glyphs are not clipped.
10. THE Frontend SHALL serve the Noto Nastaliq Urdu font file from its own origin and SHALL load no font, script or stylesheet from a third-party host.
11. IF the Noto Nastaliq Urdu font file fails to load, THEN THE Frontend SHALL display Urdu text in the system fallback font, SHALL keep all text visible and readable, and SHALL keep the layout usable.
12. WHEN text in a value (a customer name, an item, a message) has a direction different from the surrounding Language, THE Frontend SHALL isolate it with `dir="auto"` or a bidi isolate, so that mixed Urdu and Latin text and digits display in the correct order.
13. THE Frontend SHALL display a customer name, an item and a reminder message exactly as the Backend returned it (same characters, no trimming, no case change, no transliteration), in its own script.
14. WHILE the Language is Urdu and the "Urdu digits" option is off, THE Frontend SHALL display digits of amounts, dates and counts as Latin digits `0-9`.
15. WHERE the "Urdu digits" option is on and the Language is Urdu, THE Frontend SHALL display digits of amounts, dates and counts with the Extended Arabic-Indic digits `۰۱۲۳۴۵۶۷۸۹`.
16. THE Frontend SHALL keep every date value as an ISO 8601 `YYYY-MM-DD` string in its data and convert it to display text only at the last step, with the Urdu, Roman Urdu or English month name according to the active Language.
17. WHEN the Language is Roman Urdu, THE Frontend SHALL show the entry types as "udhaar" and "jama"; WHEN the Language is Urdu, as "ادھار" and "جمع"; and WHEN the Language is English, as "Credit given (udhaar)" and "Payment received (jama)".
18. WHEN the shopkeeper sends a question, THE Frontend SHALL send `answer_language` as `urdu`, `roman_urdu` or `english` according to the active Language.
19. WHEN the shopkeeper requests a reminder, THE Frontend SHALL send the reminder `language` as `urdu` or `roman_urdu` according to a separate "message language" choice that offers only those two values, because the Backend has no English reminder.

### Requirement 5: Haunted Ledger Theme, Large Controls and Accessibility

**User Story:** As a shopkeeper using an Android phone in a busy shop, I want big, clear, high-contrast buttons with pictures, so that I can use the app quickly even without reading.

#### Acceptance Criteria

1. THE Frontend SHALL use the Theme on every screen: a dark background, ledger surfaces with a paper texture, and warm amber for Lantern_Glow.
2. THE Frontend SHALL generate the paper texture with CSS or a locally stored image of 100 KB or less per file, so that the texture adds no third-party request.
3. THE Frontend SHALL lay out every screen for a viewport width of 360 CSS pixels first and SHALL remain usable, without horizontal scrolling of the main content, from 320 CSS pixels up to 1280 CSS pixels.
4. THE Frontend SHALL give every button, link and input a touch target of at least 48 by 48 CSS pixels, and every primary action (take photo, confirm, send reminder, ask) a target of at least 64 CSS pixels in height, with at least 8 CSS pixels of spacing between adjacent touch targets.
5. THE Frontend SHALL show an icon together with a text label on every primary and secondary button, and every icon-only control SHALL have an accessible name in the active Language.
6. THE Frontend SHALL keep a text contrast ratio of at least 4.5 to 1 for normal text (below 18 pt, or below 14 pt bold) and 3 to 1 for large text and interface components, including on the paper texture and under Lantern_Glow.
7. THE Frontend SHALL show a visible focus ring of at least 2 CSS pixels with a contrast ratio of at least 3 to 1 against adjacent colours on every focusable element, and SHALL keep the keyboard focus order equal to the visual order, in both LTR and RTL layouts.
8. THE Frontend SHALL use native or properly labelled form controls, each with a visible label in the active Language.
9. IF an input is invalid, THEN THE Frontend SHALL show an error message in text in the active Language, with an error icon, next to the invalid input, SHALL keep the value the shopkeeper entered, and SHALL NOT use colour alone to indicate the error.
10. THE Frontend SHALL never convey a state (confidence, status, type, error) by colour alone; each state SHALL also have an icon and a text label.
11. THE Frontend SHALL give every informative image an `alt` text in the active Language, and SHALL mark purely decorative ghost, lantern and texture graphics as hidden from assistive technology.
12. WHEN the shopkeeper zooms the page to 200 percent, THE Frontend SHALL keep all content and functions available, with no horizontal scrolling of the main content at a 320 CSS pixel viewport width and no overlapping or clipped text.
13. WHERE the browser sets Reduced_Motion, THE Frontend SHALL replace every animation of this spec (Ink_Lift_Animation, Lantern_Glow pulse, floating ghosts, transitions) with an instant or static change that shows the same information, so that no element moves or pulses.
14. THE Frontend SHALL achieve a Lighthouse accessibility score of at least 90 on each of the six screens, measured with the `lighthouse` npm script in Requirement 19.
15. THE Frontend SHALL make spooky decoration (ghost, ink, glow, fog) subordinate to information: no decoration SHALL cover, hide or blur a value, a label or a button, and decoration SHALL NOT intercept pointer or touch events.
16. WHILE the viewport width is 767 CSS pixels or less, THE Frontend SHALL show a bottom navigation bar with the five main destinations (Scan, Customers, Reminders, Ask, Reports), each with an icon and a label, and SHALL mark the current destination with `aria-current="page"`.
17. WHILE the active Language is Urdu, THE Frontend SHALL lay out every screen right-to-left, and SHALL mirror directional icons (such as back and next arrows) and the order of the bottom navigation bar.

### Requirement 6: Using the App Without Reading

**User Story:** As a shopkeeper who reads slowly, I want to understand and operate the app through pictures and my voice, so that I am not blocked by text.

#### Acceptance Criteria

1. THE Frontend SHALL use one consistent icon for each action on every screen (camera for scan, check mark for confirm, cross for reject, pencil for edit, speech bubble for ask, bell for remind, share arrow for send), and SHALL NOT use the same icon for two different actions.
2. WHERE the browser supports Speech_Output, THE Frontend SHALL show a "read aloud" button on every Page_Card, every balance card, every reminder draft and every question answer.
3. WHEN the shopkeeper presses a "read aloud" button, THE Frontend SHALL begin speaking the visible text of that item within 1 second, in the Language of the item (Urdu voice for Urdu, otherwise the English voice), using Speech_Output.
4. WHEN a Page_Card is read aloud, THE Frontend SHALL speak each Unclear_Field as the word for "unclear" in the active Language and SHALL NOT speak a guessed value.
5. WHEN a Page_Card is read aloud, THE Frontend SHALL speak each amount as Rupee_Display words and numbers computed from the integer Paisa value, with no rounding of whole-paisa values.
6. WHERE the browser supports Speech_Input, THE Question Box SHALL offer a microphone button with a touch target of at least 48 by 48 CSS pixels (Requirement 14).
7. WHERE the browser does not support Speech_Output or Speech_Input, THE Frontend SHALL hide the matching button and SHALL still offer every function through touch and text.
8. THE Frontend SHALL send Speech_Output text nowhere; Speech_Output SHALL use only the browser's speech engine on the device.
9. WHILE a "read aloud" item is being spoken, WHEN the shopkeeper presses the same button again or a different "read aloud" button, THE Frontend SHALL stop the current speech within 500 milliseconds, and SHALL start the newly selected item only if a different button was pressed.
10. IF the browser's speech engine has no voice for the item's Language or reports an error, THEN THE Frontend SHALL NOT speak in a different language, SHALL show a visible message with an icon indicating that reading aloud is unavailable for this item, and SHALL leave the item's content unchanged.

### Requirement 7: Money and Date Display Rules

**User Story:** As a shopkeeper, I want amounts shown in rupees exactly as they are in my khata, so that I can trust every number.

#### Acceptance Criteria

1. THE Frontend SHALL hold every money value as an integer number of Paisa and SHALL convert to Rupee_Display only when it renders text.
2. THE Frontend SHALL compute Rupee_Display with integer division and remainder and never with floating-point division.
3. WHEN the Paisa remainder is zero, THE Rupee_Display SHALL show whole rupees only, and WHEN the remainder is not zero, THE Rupee_Display SHALL show exactly two decimal digits (for example 150050 Paisa shows "1,500.50" and 150000 Paisa shows "1,500").
4. THE Rupee_Display SHALL separate thousands with commas in groups of three digits and SHALL prefix "Rs." in Roman Urdu and English and "روپے" as a suffix in Urdu.
5. WHEN the shopkeeper types an amount into an edit field, THE Frontend SHALL accept digits with an optional decimal part of at most two digits, SHALL convert it to integer Paisa with string and integer operations only, and SHALL reject an amount that is not between 1 and 999,999,999,999 Paisa inclusive with an inline message stating the allowed range, before any request is sent.
6. IF the shopkeeper types a value that cannot be read as a plain amount (empty text, letters, more than one decimal point, a decimal part longer than two digits, or a negative sign), THEN THE Frontend SHALL show an inline message indicating the amount is not valid, SHALL leave the stored value on the Backend unchanged, SHALL retain the typed text in the field for correction, SHALL send no request, and SHALL NOT guess an amount.
7. WHEN a balance is negative, THE Frontend SHALL show it as an advance paid by the customer, with the absolute value in Rupee_Display, an "advance" label and an icon, and SHALL NOT show a minus sign alone.
8. THE Frontend SHALL show a balance as the value returned by the Backend and SHALL NOT sum, adjust or round balances; totals shown on a screen SHALL come from the Backend (`/balances`, `/summary`, `/queries`, the page `arithmetic` object).
9. WHEN the shopkeeper types a date into an edit field, THE Frontend SHALL accept an ISO 8601 date or text in the shopkeeper's script of at most 50 characters and SHALL send the text to the Backend unchanged for parsing, so that the Backend parser (including Urdu numerals and Urdu month names) decides whether it is valid.
10. IF the Backend rejects a date or amount edit, THEN THE Frontend SHALL show an inline message next to the field indicating which field was rejected, SHALL keep the shopkeeper's typed text in the field, and SHALL NOT save or change the entry.
11. IF the shopkeeper types a date longer than 50 characters or leaves the date field empty, THEN THE Frontend SHALL show an inline message indicating the date is missing or too long and SHALL send no request.

### Requirement 8: Camera and Upload Screen

**User Story:** As a shopkeeper, I want to photograph a ledger page with one big button, so that its lines become digital entries without retyping.

#### Acceptance Criteria

1. THE Camera/Upload screen SHALL show a large "take photo of page" button that opens the phone camera through a file input with `accept="image/jpeg,image/png,image/webp"` and `capture="environment"`.
2. THE Camera/Upload screen SHALL show a second button "choose from gallery" that opens the same file input without `capture`.
3. THE Camera/Upload screen SHALL offer optional inputs for the year (a whole number from 1900 to 2100) and the page number (a whole number from 1 to 9999), each with a visible label, and SHALL send them as the form fields `year` and `page_number` only when the shopkeeper filled them.
4. WHEN the shopkeeper picks a photo, THE Frontend SHALL show a preview of the photo within 1 second and a large "read this page" button, SHALL let the shopkeeper replace the photo by picking another one (the new photo replaces the old preview), and SHALL send nothing until the shopkeeper presses that button.
5. WHEN the shopkeeper presses "read this page", THE Frontend SHALL send `POST /pages` as `multipart/form-data` with the field `file` and the optional fields, and SHALL show the reading state of Requirement 9 while the request runs.
6. IF the picked file is larger than 10 MB (10,485,760 bytes), is 0 bytes, or is not JPEG, PNG or WebP, THEN THE Frontend SHALL show the matching Error_Screen of Requirement 3 before sending any request, SHALL discard the rejected file, and SHALL leave the year and page number inputs unchanged.
7. WHEN `POST /pages` answers 201, THE Frontend SHALL navigate to the Page Review screen for the returned `page_id` and play the Ink_Lift_Animation of Requirement 9.
8. IF `POST /pages` fails after the page was stored (the error carries a `page_id`), THEN THE Frontend SHALL show the matching Error_Screen with the "read again" action of Requirement 3 and SHALL keep the `page_id` so that the retry calls `POST /pages/{page_id}/read` instead of uploading the photo again.
9. WHEN the Camera/Upload screen opens, THE Frontend SHALL request `GET /pages?status=pending_read` and, WHEN the list is not empty, SHALL show each waiting page (up to 50, newest first) with a thumbnail from `GET /pages/{page_id}/image`, its page number when known, and a "read again" button.
10. IF `GET /pages?status=pending_read` fails or gets no answer within 15 seconds, THEN THE Frontend SHALL show a message that waiting pages could not be loaded with a "try again" button, and SHALL keep the take-photo and choose-from-gallery buttons usable.
11. WHEN the shopkeeper chooses 2 or more pages in one gallery selection for an old register, THE Frontend SHALL offer the Old-Register flow of Requirement 15 instead of uploading them one by one.
12. THE Frontend SHALL keep the picked photo only in memory of the current screen, SHALL release it when the shopkeeper leaves the screen, and SHALL write it to no `localStorage`, `IndexedDB`, cache or service-worker store.
13. WHILE the upload request is running, THE Frontend SHALL disable the "read this page" button and SHALL show a progress indicator with a "cancel" button, so that the shopkeeper cannot send the same photo twice by accident.
14. WHEN the shopkeeper presses "cancel" while the upload request is running, THE Frontend SHALL abort the request, return to the preview of the same photo with the "read this page" button enabled, and keep the year and page number inputs unchanged.
15. IF `POST /pages` fails without a `page_id` (no network, or no answer within 60 seconds), THEN THE Frontend SHALL show the matching Error_Screen of Requirement 3 with a "try again" action, SHALL keep the photo in memory with the year and page number inputs unchanged, and SHALL upload the photo again only when the shopkeeper presses "try again".

### Requirement 9: Reading State and the Ink-Lift Animation

**User Story:** As a shopkeeper, I want to see the handwriting rise off my page into entry cards, so that I feel the dead ledger come back to life while understanding what was read.

#### Acceptance Criteria

1. WHILE a `POST /pages` or `POST /pages/{page_id}/read` request is running (the Backend holds the Page_Status `reading` for that time), THE Frontend SHALL show the uploaded photo with a lantern sweep that repeats once every 3 seconds, a text in the active Language stating that the page is being read, and a hint in the active Language that the read can take up to 60 seconds.
2. WHEN the reading state has lasted more than 20 seconds, THE Frontend SHALL add a message in the active Language stating that the photo is safe on the server, and SHALL keep the message visible until the reading state ends.
3. WHEN a read finishes with Page_Status `ready_for_review`, THE Frontend SHALL play the Ink_Lift_Animation exactly once on the Page Review screen.
4. THE Ink_Lift_Animation SHALL take each Page_Row `bbox` (normalised 0 to 1) and position a highlight and an ink layer over the matching band of the photo, in ascending `line_number` order, so that the rows lift one after another from top to bottom.
5. THE Ink_Lift_Animation SHALL move each lifted line from its place on the photo into its Page_Card, and each Page_Card SHALL fade in from opacity 0 to opacity 1 at its final position in the list.
6. THE Ink_Lift_Animation SHALL complete, from its first frame to the moment all Page_Cards are at rest, in less than 2000 milliseconds for a page of 1 to 40 rows, by shortening the delay between rows as the row count grows.
7. THE Ink_Lift_Animation SHALL be implemented with CSS transforms and opacity, or with a canvas, SHALL use `requestAnimationFrame` or CSS animations, and SHALL load no animation library from a third-party host.
8. WHERE the browser sets Reduced_Motion, THE Frontend SHALL skip the Ink_Lift_Animation, show all Page_Cards at rest from the first frame, and show the reading state without the lantern sweep motion.
9. IF a Page_Row `bbox` has any value outside 0 to 1, has a minimum greater than its maximum, or is the full-page fallback, THEN THE Frontend SHALL skip the lift for that row, fade its Page_Card in without a position on the photo, and continue the lift for the remaining rows.
10. WHILE the Ink_Lift_Animation is playing, THE Frontend SHALL keep every Page_Card focusable and operable from the first frame.
11. WHEN the shopkeeper taps, clicks or presses a key during the Ink_Lift_Animation, THE Frontend SHALL cancel the animation within 100 milliseconds and show all Page_Cards at rest, and the input SHALL still act on its target.
12. THE Ink_Lift_Animation SHALL change no value, status or order of any Page_Row, and SHALL only decorate the display of the data that the Backend returned.
13. WHEN the shopkeeper opens a page whose Page_Status is already `ready_for_review` or later, THE Frontend SHALL show the Page_Cards without the Ink_Lift_Animation and SHALL show a "replay" button in the active Language.
14. WHEN the shopkeeper activates the "replay" button and Reduced_Motion is not set, THE Frontend SHALL play the Ink_Lift_Animation once from the first row, and WHERE Reduced_Motion is set, THE Frontend SHALL leave the Page_Cards unchanged.

### Requirement 10: Page Review Screen

**User Story:** As a shopkeeper, I want to check every line against my own handwriting, fix what is wrong, and confirm it, so that nothing is saved to my khata without my approval.

#### Acceptance Criteria

1. WHEN the Page Review screen opens for a `page_id`, THE Frontend SHALL load the page with `GET /pages/{page_id}` and its rows with `GET /pages/{page_id}/rows`, paging through all rows with `limit` 200 until `total` rows are loaded.
2. IF loading the page or any rows page fails, THEN THE Frontend SHALL show the matching Error_Screen with a retry button, SHALL keep the rows already loaded visible, and SHALL show no row count as final until all `total` rows are loaded.
3. THE Page Review screen SHALL show the page photo (`GET /pages/{page_id}/image`) with a zoom control offering at least 100% to 400% in steps of at most 100%, and below it one Page_Card per Page_Row ordered by `line_number` ascending.
4. THE Page_Card SHALL show the crop image of the line (`crop_url` resolved against the API_Base_URL) and, beside or below it, the five fields: date, customer, item, amount and type.
5. IF the crop image fails to load, THEN THE Page_Card SHALL show a text placeholder stating the crop is unavailable and SHALL keep the five fields and all buttons usable.
6. THE Page_Card SHALL show the amount in Rupee_Display, the date as display text, and the type with its icon and label (Requirement 4, criterion 17).
7. WHEN a field is an Unclear_Field, THE Page_Card SHALL show the label "unclear" in the active Language in place of the value, SHALL show no guessed or default value, and SHALL give the field an edit button.
8. THE Page_Card SHALL show the Row_Status (`proposed`, `confirmed`, `rejected`) with an icon and a label.
9. THE Page_Card SHALL show each entry of `warnings` as a short text in the active Language, and WHEN `duplicate_of_entry_ids` is not empty, SHALL show a "same entry may already exist" warning.
10. WHEN the shopkeeper presses the pencil of a field, THE Page_Card SHALL open an inline editor for that field, with a numeric text input for the amount, a text input for the date, a text input for the customer and the item, and a two-button choice (udhaar / jama) for the type.
11. WHEN the shopkeeper saves an edit, THE Frontend SHALL send `PATCH /pages/{page_id}/rows/{row_id}` with only the edited field, as the single correction endpoint, and SHALL replace the Page_Card data with the returned row.
12. WHILE a PATCH, confirm, reject, restore, customer or confirm-all request is in flight, THE Frontend SHALL disable the buttons that would send the same request again for the same Page_Card (for confirm-all, the confirm-all button) and SHALL show a busy indicator, so that at most one request of each kind is in flight per Page_Card.
13. WHEN a PATCH answers 422 with `INVALID_AMOUNT`, `FLOAT_MONEY_VALUE`, `INVALID_DATE_FORMAT`, `INVALID_ENTRY_TYPE`, `VALIDATION_ERROR` or `NO_FIELDS_TO_UPDATE`, THE Page_Card SHALL keep the editor open with the typed text unchanged, SHALL show the matching message of the Error_Catalog beside the field, and SHALL leave the stored row data unchanged.
14. WHEN the PATCH response contains notices, THE Frontend SHALL show them as described in Requirement 3, criterion 26.
15. WHEN the shopkeeper presses the confirm button of a Page_Card, THE Frontend SHALL send `POST /pages/{page_id}/rows/{row_id}/confirm` and SHALL replace the Page_Card data with the returned row.
16. THE Frontend SHALL send a confirm request only after a tap on that Page_Card's confirm button or on the confirm-all button, and SHALL send no confirm request on page load, on a timer, on scroll or on any other event.
17. WHILE a Page_Card has a `status` other than `proposed`, THE Frontend SHALL hide its edit and confirm buttons; a `proposed` Page_Card SHALL offer reject, and a `rejected` Page_Card SHALL offer restore.
18. WHEN the shopkeeper presses reject or restore, THE Frontend SHALL send `POST /pages/{page_id}/rows/{row_id}/reject` or `/restore` and SHALL replace the Page_Card data with the returned row.
19. WHILE a Page_Row is not `complete` (`missing_fields` is not empty), THE Page_Card SHALL show the missing fields as "needs your answer" and SHALL keep the confirm button enabled so that the Backend decides.
20. IF a confirm request answers `ROW_INCOMPLETE`, THEN THE Page_Card SHALL open the editor of each field named in `missing_fields`, SHALL show the matching Error_Catalog message, and SHALL keep the row `proposed`.
21. WHEN the Page_Row `customer_link.link_status` is `unresolved`, THE Page_Card SHALL show the customer-resolution panel, and WHEN `match.status` is `exact` or the link is `auto_exact` or `shopkeeper`, SHALL show the linked customer name with a "change" button.
22. WHEN `match.status` is `probable` or `ambiguous`, THE customer-resolution panel SHALL list all `candidates` (name, score, and whether the match came from the name or an alias) as buttons with a touch target of at least 48 by 48 CSS pixels, SHALL not pre-select any candidate, and SHALL send `POST /pages/{page_id}/rows/{row_id}/customer` with `action` `link` only after the shopkeeper presses one of them.
23. THE customer-resolution panel SHALL offer a checkbox "remember this spelling" that sets `save_alias` for the link or create request, unchecked by default and reset to unchecked after each request.
24. WHEN `match.status` is `none` and `match.suggestion` is present, THE customer-resolution panel SHALL show a "new customer" button labelled with `proposed_name` and SHALL send `action` `create_new` only after the shopkeeper presses it; the shopkeeper SHALL be able to type a different name of 1 to 100 characters before pressing, and the button SHALL be disabled while the name is empty.
25. IF a customer link or create request fails, THEN THE customer-resolution panel SHALL stay open, SHALL show the matching Error_Catalog message, and SHALL leave the link unchanged.
26. WHEN `page.arithmetic` shows `mismatch` true, THE Frontend SHALL show the written total, the computed total and the difference in Rupee_Display with a warning icon and text.
27. THE Page Review screen SHALL offer a "confirm all clearly read lines" button that sends `POST /pages/{page_id}/confirm-all` with an empty body, or with `acknowledge_total_mismatch` `true` only after the acknowledgement of Requirement 3, criterion 25.
28. WHEN the shopkeeper presses the confirm-all button, THE Frontend SHALL, before sending the request, show the number of rows with `eligible_for_confirm_all` true and an explicit confirmation step with that number, and SHALL send the request only after the shopkeeper accepts the step.
29. IF the number of rows with `eligible_for_confirm_all` true is 0, THEN THE Frontend SHALL disable the confirm-all button and show text stating that no line is eligible.
30. WHEN confirm-all answers 200, THE Frontend SHALL show how many rows were confirmed and, for every entry in `skipped`, the row and the reason as the Error_Catalog text, and SHALL leave every skipped row as `proposed`.
31. WHEN the Page_Status becomes `reviewed`, THE Page Review screen SHALL show a "page finished" state with the counts of confirmed and rejected rows from `row_counts` and buttons to scan the next page or open the customers screen.
32. THE Page Review screen SHALL show the data the Backend returned for the five fields and SHALL not fill in, default or infer any value that the Backend marked unclear.
33. THE Page Review screen SHALL show, within the same view as each confirm button and the confirm-all button, a text in the active Language stating that undo is not available and that a confirmed line becomes part of the customer's balance.
34. IF a request of this requirement fails, THEN THE Frontend SHALL show the matching Error_Screen inline in the Page_Card, or at the top of the screen for page-level requests, SHALL keep all other Page_Cards usable, and SHALL keep the failed Page_Card data as it was before the request.

### Requirement 11: Lantern Glow for Doubtful Values

**User Story:** As a shopkeeper, I want doubtful digits to glow like a lantern until I have looked at them, so that I do not confirm a number the reader was unsure about by accident.

#### Acceptance Criteria

1. WHEN a Page_Card is rendered with a field of a Page_Row that has Field_Confidence `low` and is not an Acknowledged_Field, THE Page_Card SHALL show that field with Lantern_Glow, a lantern icon and the text "check this" in the active Language.
2. WHEN a Page_Card is rendered with a field that is an Unclear_Field and is not an Acknowledged_Field, THE Page_Card SHALL show the field with Lantern_Glow, the lantern icon and the text "unclear" in the active Language, and SHALL show the field value as "unclear" and not as an empty or guessed value.
3. WHEN a Page_Card is rendered with a field that has Field_Confidence `medium` and is not an Acknowledged_Field, THE Page_Card SHALL show a steady (non-pulsing) amber outline with no animation, an icon and the text "please check" in the active Language, so that `medium` is visibly weaker than `low` (which pulses, as defined for Lantern_Glow).
4. THE Frontend SHALL apply the Lantern_Glow, and the `low` and `medium` markers, to the fields `date`, `amount_paisa` and `type` and to every other field of a Page_Row that has Field_Confidence `low`, `medium` or is unclear.
5. WHEN the field is `amount_paisa`, THE Page_Card SHALL apply the Lantern_Glow to each digit group of the displayed amount, SHALL display the amount in rupees converted from the integer paisa value without rounding error, and SHALL keep every digit fully opaque (opacity 1) and unblurred.
6. WHEN the shopkeeper presses the "this is right" button on a field with Lantern_Glow, THE Frontend SHALL mark that field as an Acknowledged_Field in the state of the current session, remove the glow and the `low`, `medium` or unclear marker from that field within 300 ms, and send 0 requests to the Backend.
7. WHEN the shopkeeper saves a successful edit of a field, THE Frontend SHALL treat that field as an Acknowledged_Field, because the Backend sets its Field_Confidence to `high`.
8. IF an edit of a field fails, THEN THE Frontend SHALL keep the field's Lantern_Glow and marker unchanged, SHALL keep the value the shopkeeper typed available for correction, and SHALL show an error message indicating that the edit was not saved.
9. WHILE a Page_Card has at least one `low` or Unclear_Field that is not an Acknowledged_Field, THE confirm button of that Page_Card SHALL show a lantern badge with the count of such fields, and WHEN the shopkeeper presses it, THE Frontend SHALL show a confirmation step listing those fields, each with its own "this is right" button, and SHALL send no confirm request until the shopkeeper has acknowledged every listed field in that step. An Unclear_Field cannot be acknowledged; it SHALL be edited first (Requirement 10, criterion 20).
10. THE Frontend SHALL keep the Backend Field_Confidence unchanged in its data and SHALL not display a value of `high` for a field that the Backend reported as `low` after an acknowledgement; the acknowledgement SHALL only remove the glow.
11. WHEN the page is loaded again, THE Frontend SHALL show the Lantern_Glow again for every `low` or unclear field of every `proposed` row, because Acknowledged_Fields are not stored.
12. WHERE the browser sets Reduced_Motion, THE Lantern_Glow SHALL be a static amber outline and a static halo with the same icon and text, with 0 animated or pulsing elements.
13. THE Lantern_Glow SHALL keep the text contrast ratio defined in Requirement 5, criterion 6, and SHALL not hide, blur, recolor or change the digits it surrounds.

### Requirement 12: Customers and Balances Screen

**User Story:** As a shopkeeper, I want to see who owes me, how much, and since when, oldest debts first, so that I know whom to follow up.

#### Acceptance Criteria

1. WHEN the Customers screen opens, THE Frontend SHALL load `GET /balances` and show one balance card per customer in the exact order the Backend returned (most overdue first, then name), without re-sorting on the device.
2. THE balance card SHALL show the customer name, the `balance_paisa` in Rupee_Display, the `days_overdue` as a whole number of days with a label, and, only when `oldest_unpaid_date` is not null, the `oldest_unpaid_date` as display text; WHEN `oldest_unpaid_date` is null, THE balance card SHALL omit the date and the days-overdue label.
3. WHEN `is_advance` is true, THE balance card SHALL show the advance label and icon of Requirement 7, criterion 7.
4. WHEN `balance_paisa` is zero, THE balance card SHALL show a "nothing due" label with an icon.
5. WHEN the shopkeeper types in the search box, THE Frontend SHALL filter the loaded cards within 200 ms of each keystroke by a case-insensitive substring match of the trimmed typed text against the customer name, compare only on the device, and send no search text to the Backend; WHEN the search box is cleared, THE Frontend SHALL show all loaded cards again in the original order.
6. WHEN the shopkeeper presses save on the "add customer" button, THE Frontend SHALL send `POST /customers` with the typed `name` trimmed of leading and trailing whitespace; IF the trimmed name is empty or longer than 100 characters, THEN THE Frontend SHALL show an inline message stating the name rule, send no request, and keep the typed text.
7. WHEN the shopkeeper opens a customer, THE Frontend SHALL show the customer detail with `GET /balances/{customer_id}`, the confirmed entries from `GET /entries?customer_id={customer_id}&status=confirmed` as a list (date, type, amount in Rupee_Display, notes) in the order the Backend returned, and a "rename" action that sends `PATCH /customers/{customer_id}`.
8. WHEN the shopkeeper opens the "history" view of the customer detail, THE Frontend SHALL load `GET /customers/{customer_id}/audit` and, for an entry the shopkeeper selects, `GET /entries/{entry_id}/audit`, and SHALL show each audit record read-only with the action, the actor and the time, with no edit or delete control.
9. WHEN the shopkeeper picks a month on the customer detail, THE Frontend SHALL load `GET /summary?year=&month=&customer_id=` and show the udhaar total, jama total, net change and total outstanding in Rupee_Display; THE month picker SHALL default to the current month and SHALL offer only valid calendar months.
10. WHEN the Customers screen opens, THE Frontend SHALL show, above the list, the monthly summary for all customers from `GET /summary` for the current month, and SHALL compute no total on the device.
11. THE customer detail SHALL show the reminder settings (Requirement 13, criterion 2) and a "send reminder" button that opens the reminder draft flow for that customer.
12. IF a request of this requirement fails, THEN THE Frontend SHALL show the matching Error_Screen (for example `CUSTOMER_NOT_FOUND`, `INVALID_MONTH_FORMAT`, `VALIDATION_ERROR`), keep the other loaded cards usable, keep any text the shopkeeper typed, and offer a retry action that repeats the failed request once per press.
13. WHILE the list is loading, THE Frontend SHALL show skeleton cards, and WHEN the list loads with zero customers, THE Frontend SHALL show a friendly empty state with a "scan your first page" button.
14. THE Customers screen SHALL page through `GET /entries` and `GET /balances` results as the Backend returns them; WHILE the loaded count is smaller than `total`, THE Frontend SHALL show a "show more" button that appends the next page to the existing list and is disabled while that page is loading; WHEN the loaded count equals `total`, THE Frontend SHALL hide the button.
15. WHEN the shopkeeper saves a rename, THE Frontend SHALL apply the same trimmed-name rule as criterion 6 (not empty, at most 100 characters) before sending `PATCH /customers/{customer_id}`, and IF the rule fails, THEN THE Frontend SHALL show an inline message, send no request, and keep the current name unchanged.
16. IF the search text of criterion 5 matches no loaded card, THEN THE Frontend SHALL show a "no customer found" message and, WHILE `total` is larger than the loaded count, a hint that more customers can be loaded with "show more".
17. WHEN `POST /customers` or `PATCH /customers/{customer_id}` succeeds, THE Frontend SHALL show the new or changed name on the screen and clear the name input; IF the request fails, THEN THE Frontend SHALL keep the previous name unchanged and show the Error_Screen of criterion 12.

### Requirement 13: Reminders Screen

**User Story:** As a shopkeeper, I want to prepare a polite reminder, read and edit it, approve it myself and send it through WhatsApp with the proof of my own handwriting, so that I stay in control of how I speak to my customers.

#### Acceptance Criteria

1. WHEN the Reminders screen opens, THE Frontend SHALL load `GET /reminders/candidates` and show each customer who owes money with the balance in Rupee_Display, `days_overdue` as a whole number of days, `oldest_unpaid_date` in ISO 8601 form (`YYYY-MM-DD`), a proof icon when `proof_available` is true, a "no phone number" label when `has_phone` is false, and a "do not remind" label when `do_not_remind` is true, in the order the Backend returned (oldest debts first), and SHALL show a loading indicator until the response arrives.
2. THE Frontend SHALL show for each customer the reminder settings from `GET /customers/{customer_id}/reminder-settings`, and SHALL save changes of `do_not_remind` and `phone` with `PUT /customers/{customer_id}/reminder-settings` only after the shopkeeper presses save, sending the Boolean `do_not_remind` and the phone text unchanged (no trimming, no reformatting) for the Backend to validate.
3. IF `PUT .../reminder-settings` answers `INVALID_PHONE`, THEN THE Frontend SHALL show the matching message beside the phone field, keep the typed text, and leave the previously saved settings displayed as the saved values.
4. WHEN a candidate has `open_draft_id` that is not null, THE Frontend SHALL show an "open draft" button that opens that draft, and WHEN the candidate has `do_not_remind` true, THE Frontend SHALL disable the "write reminder" button and show the reason with an icon and text (the icon alone SHALL NOT carry the meaning).
5. WHEN the shopkeeper presses "write reminder", THE Frontend SHALL show a choice of message language (Urdu or Roman Urdu, with no option preselected unless the active Language maps to one of them), an optional shop name field (0 to 100 characters, input beyond 100 characters rejected with a visible counter), and a "mention the proof" checkbox that is checked by default, and SHALL send `POST /reminders/drafts` with `customer_id`, `language`, `shop_name` only when typed, and `include_proof_note` only after the shopkeeper presses "write draft".
6. WHEN the draft is created (201), THE Frontend SHALL show the draft screen with the message text in a multi-line editor whose direction follows the Reminder `direction` field (`rtl` or `ltr`), the balance in Rupee_Display, the oldest unpaid date, the status "draft" with an icon, and the proof image from `GET /reminders/{reminder_id}/proof` when `proof_available` is true.
7. THE draft screen SHALL show the message exactly as the Backend returned it (character for character) and SHALL not change the text on the device before the shopkeeper edits it.
8. WHEN the shopkeeper edits the text and presses save, THE Frontend SHALL send `PATCH /reminders/{reminder_id}` with `message_text` exactly as typed, and IF the Backend answers `MESSAGE_TEXT_INVALID`, THEN THE Frontend SHALL show the matching message, keep the typed text, and leave the last saved text unchanged on the Backend.
9. THE draft screen SHALL show a live character counter in the form "used / 1,000" that updates on every edit, and SHALL show the counter in an over-limit state with an icon and text when the text exceeds 1,000 characters.
10. WHEN the shopkeeper presses "discard draft", THE Frontend SHALL send `POST /reminders/{reminder_id}/discard` and, WHEN the Backend answers 200, return to the candidate list showing that customer without an "open draft" button.
11. WHEN the shopkeeper presses "approve", THE Frontend SHALL first send any unsaved text edit with PATCH, and SHALL then send `POST /reminders/{reminder_id}/approve` for that one reminder only if the PATCH succeeded (or there was no unsaved edit), and SHALL provide no control that approves more than one reminder.
12. THE Frontend SHALL send an approve request only after a tap on the approve button of that one draft, and SHALL send no approve request on page load, on a timer or on any other event.
13. WHEN approve answers 200, THE Frontend SHALL show the approved state ("approved, not sent yet") with the final text, the Share_Object proof image, and two large buttons: "send on WhatsApp" and "save proof image", each with a touch target of at least 48 by 48 CSS pixels.
14. WHEN the shopkeeper presses "send on WhatsApp" AND `navigator.canShare` exists AND `navigator.canShare({files})` is true for the proof file, THE Frontend SHALL fetch the proof image from `share.proof_url` as a Blob, create a `File` named `share.proof_filename` of type `share.proof_content_type`, and call `navigator.share({text: share.share_text, files: [file]})`.
15. WHEN the shopkeeper presses "send on WhatsApp" AND (Web_Share with files is not available OR `share.proof_url` is null), THE Frontend SHALL open `share.share_link` in a new browsing context with `rel="noopener noreferrer"`.
16. IF the `navigator.share` call is cancelled by the shopkeeper (an `AbortError`), THEN THE Frontend SHALL keep the approved screen unchanged, SHALL show no error, and SHALL keep both buttons enabled.
17. IF the proof fetch fails or the `navigator.share` call fails for a reason other than `AbortError`, THEN THE Frontend SHALL show a message in the active Language stating that sharing with the image did not work, and SHALL offer a button that opens `share.share_link` as a fallback, while keeping the approved screen and the final text visible.
18. WHEN the shopkeeper presses "save proof image", THE Frontend SHALL download the proof through `GET /reminders/{reminder_id}/proof?download=true` with the file name from `share.proof_filename`, and IF the download fails, THEN THE Frontend SHALL show a message in the active Language and keep the approved screen unchanged.
19. THE approved screen SHALL say in plain words, in the active Language, that the message has not been sent by the app and that the shopkeeper must press send in WhatsApp (the Backend `delivery` value is `manual_share`).
20. THE Frontend SHALL never display the words or states "sent" or "delivered" for a reminder, because the Backend records only `approved` and the delivery is manual.
21. WHEN approve answers `REMINDER_STALE`, `CUSTOMER_DO_NOT_REMIND`, `REMINDER_NOT_DRAFT`, `CUSTOMER_NOT_FOUND` or `REMINDER_NOT_FOUND`, THE Frontend SHALL show the matching Error_Screen of Requirement 3 and SHALL keep the draft text visible and copyable so that the shopkeeper does not lose an edit.
22. WHEN the shopkeeper opens the history tab, THE Frontend SHALL load `GET /reminders?status=approved` and `GET /reminders?status=draft` with pagination of at most 20 reminders per page, and SHALL show each reminder with its status (icon and text), customer name, balance at the time in Rupee_Display and date in ISO 8601 form.
23. THE Frontend SHALL show a reminder `message_text` and `share_text` in the script and direction in which the Backend returned it, with no transliteration, translation or reordering.
24. THE Frontend SHALL contact no WhatsApp Business API and no messaging service; the only outbound action to WhatsApp SHALL be the shopkeeper opening the `share_link` or completing the Web_Share sheet.
25. IF `GET /reminders/candidates` or a history request fails, THEN THE Frontend SHALL show an error message in the active Language with a "try again" button that repeats the same request, and SHALL show no stale or partial list as if it were current.
26. IF `GET /reminders/candidates` returns an empty list, THEN THE Frontend SHALL show an empty-state message in the active Language stating that no customer currently owes money, instead of a blank screen.
27. WHILE a PUT, POST or PATCH request from this screen is in flight, THE Frontend SHALL disable the button that started it and show a progress indicator, so that one tap sends exactly one request.

### Requirement 14: Question Box (Voice or Text)

**User Story:** As a shopkeeper, I want to ask "Ali ka kitna udhaar hai?" by voice or text and get a clear answer from my real balances, so that I do not have to open the book.

#### Acceptance Criteria

1. THE Question Box screen SHALL show a text field labelled in the active Language, an "ask" button, and exactly three example questions in the active Language as tappable chips, each with a touch target of at least 48 by 48 CSS pixels.
2. WHEN the shopkeeper taps an example chip, THE Question Box SHALL put the chip text into the text field and SHALL not send the question until the shopkeeper presses "ask".
3. WHERE the browser supports Speech_Input, THE Question Box SHALL show a microphone button of at least 48 by 48 CSS pixels that starts listening when pressed and stops listening when pressed again.
4. WHEN the shopkeeper presses the microphone button for the first time and has not accepted the Voice_Notice, THE Frontend SHALL show the Voice_Notice and SHALL start Speech_Input only after the shopkeeper presses the "OK, listen" button.
5. IF the shopkeeper declines the Voice_Notice, THEN THE Frontend SHALL not start Speech_Input, SHALL close the Voice_Notice and SHALL keep the text field usable.
6. WHEN the shopkeeper accepts the Voice_Notice, THE Frontend SHALL store the acceptance in `localStorage`, and WHEN the shopkeeper presses the "voice and privacy" link, THE Frontend SHALL show the Voice_Notice again.
7. WHILE Speech_Input is listening, THE Question Box SHALL show a listening state with an icon and text, and an animated ring that is static while Reduced_Motion is on.
8. WHEN Speech_Input returns a transcript, THE Frontend SHALL put the transcript into the text field for the shopkeeper to read and change, and SHALL not send the question until the shopkeeper presses "ask".
9. WHEN the shopkeeper presses "ask" with text of 1 to 500 characters after trimming, THE Frontend SHALL send `POST /queries` as `application/json` with `text`, `answer_language` for the active Language and, when resolving a choice, `customer_id`, and SHALL disable the "ask" button and show a loading indicator until the response or an error arrives.
10. THE Frontend SHALL send only text to the Backend and SHALL not send audio; the Backend would answer `UNSUPPORTED_MEDIA_TYPE` for any other content type.
11. IF the typed text is empty after trimming or longer than 500 characters, THEN THE Frontend SHALL show the `QUERY_TEXT_INVALID` message inline, SHALL send no request and SHALL keep the typed text.
12. WHEN the answer has `intent.kind` `customer_balance` and `match_status` `exact`, THE Frontend SHALL show a balance card with the customer name, `balance_paisa` in Rupee_Display, `is_advance`, `days_overdue` and `oldest_unpaid_date`, and the `answer_text` in the answer's `direction`.
13. WHEN the answer has `match_status` `probable` or `ambiguous`, THE Frontend SHALL show the `candidates` as buttons of at least 48 by 48 CSS pixels, SHALL select none by itself, and SHALL send a second `POST /queries` with the same `text` and the chosen `customer_id` only after the shopkeeper presses one candidate.
14. WHEN the answer has `match_status` `none`, THE Frontend SHALL show the `answer_text` and SHALL not offer to create a customer from the Question Box.
15. WHEN the answer has `intent.kind` `total_outstanding`, THE Frontend SHALL show `total_outstanding_paisa` in Rupee_Display and `customer_count`.
16. WHEN the answer has `intent.kind` `top_overdue`, THE Frontend SHALL show each item (name, balance in Rupee_Display, days overdue, oldest unpaid date) in the order returned.
17. WHEN the answer has `intent.kind` `unknown`, THE Frontend SHALL show the `answer_text`, which lists example questions, and SHALL not guess an answer.
18. WHEN the answer has `answer_language` other than `urdu`, the active Language is Urdu and `message_ur` is present, THE Frontend SHALL show `message_ur` below the `answer_text`.
19. THE Frontend SHALL show the `answer_text` exactly as returned and SHALL take every figure from the answer fields and none from its own computation.
20. WHERE the browser supports Speech_Output, THE Question Box SHALL offer a "read aloud" button for the answer (Requirement 6).
21. IF a `POST /queries` request fails, THEN THE Frontend SHALL show the Error_Screen matching the returned error code (`QUERY_TEXT_INVALID`, `INVALID_LANGUAGE`, `CUSTOMER_NOT_FOUND`, `UNSUPPORTED_MEDIA_TYPE`) or `NETWORK_ERROR` when no response arrives within 15 seconds, SHALL keep the typed text and SHALL re-enable the "ask" button.
22. IF Speech_Input fails (permission denied, no speech heard within 10 seconds, or no network for the browser's speech service), THEN THE Question Box SHALL stop the listening state, show a message in the active Language naming the cause, and keep the text field usable with its current content.
23. THE Frontend SHALL keep the question text and the answer only in the memory of the screen and SHALL not store them in `localStorage` or any other store.
24. THE Question Box SHALL show `parser_used` only inside a "details" line that is collapsed by default.

### Requirement 15: Old-Register Import and Audit Report Screen

**User Story:** As a shopkeeper with years of paper registers, I want to upload many old pages and see, per page, where the written total disagrees, who has been owing for a long time, and which lines repeat, so that I know where to look first.

#### Acceptance Criteria

1. THE Reports screen SHALL offer an "upload old register" button with a tap target of at least 48 by 48 CSS pixels that accepts several images (`accept="image/jpeg,image/png,image/webp"`, `multiple`) and an optional year field accepting a four-digit year from 1900 to 2100.
2. WHEN the shopkeeper presses "start" with at least one file picked, THE Frontend SHALL send `POST /imports` as `multipart/form-data` with every picked file under the field `files` and the optional `year`, and SHALL send no request to `/imports` before that press.
3. IF the year field holds a value that is not a four-digit year from 1900 to 2100, THEN THE Frontend SHALL show a validation message in the active Language next to the field, SHALL not send `POST /imports`, and SHALL keep the picked files and the typed value.
4. IF the Backend answers `POST /imports` with `TOO_MANY_PAGES` or `IMPORT_TOO_LARGE`, THEN THE Frontend SHALL show the matching Error_Screen and SHALL keep every picked file in memory, so that the shopkeeper can remove files and press "start" again without picking the files again.
5. IF `POST /imports` fails because the network is unavailable or the request does not complete within 60 seconds, THEN THE Frontend SHALL show an error message in the active Language with a "try again" button and SHALL keep every picked file in memory.
6. WHEN `POST /imports` answers 202, THE Frontend SHALL poll `GET /imports/{import_id}` every 3 seconds while `status` is `processing`, show a progress bar and the per-status `counts`, and stop polling when `status` is `completed` or `completed_with_errors`, or when the shopkeeper leaves the screen.
7. IF a poll of `GET /imports/{import_id}` fails, THEN THE Frontend SHALL keep the last shown progress, show a "connection problem" message in the active Language, and retry at the next 3 second interval until a poll succeeds or the shopkeeper leaves the screen.
8. THE Frontend SHALL show each `rejected_files` entry with the file position and the Error_Catalog text for its `error_code`.
9. WHEN a page of the import has `last_error_code` not null and `status` `pending_read`, THE Frontend SHALL show its Error_Catalog text and a "continue" button that sends `POST /imports/{import_id}/resume`, and SHALL disable the button until that request answers.
10. IF `POST /imports/{import_id}/resume` answers `IMPORT_IN_PROGRESS`, THEN THE Frontend SHALL show the matching message in the active Language and continue polling.
11. WHEN a page of the import has `status` `ready_for_review`, THE Reports screen SHALL offer a button that opens that page in the Page Review screen.
12. WHEN the shopkeeper opens the audit report of a page, THE Frontend SHALL load `GET /pages/{page_id}/audit-report` and show: the written total, the computed total and the difference in Rupee_Display with the totals `status` (`match`, `mismatch`, `no_written_total`, `not_read`) as an icon and text; the `suspicious_gaps` (customer `display_name`, `gap_days`, `last_jama_date`, `outstanding_paisa` in Rupee_Display); and the `duplicate_lines` (customer key, amount in Rupee_Display, type, date, and each occurrence as "page, line").
13. IF `GET /pages/{page_id}/audit-report` answers `REPORT_NOT_AVAILABLE`, THEN THE Frontend SHALL show the matching message in the active Language and SHALL show no totals, gaps or duplicates for that page.
14. WHEN the shopkeeper presses "refresh reports", THE Frontend SHALL send `POST /imports/{import_id}/audit-reports` with the optional `reference_date` the shopkeeper picked in ISO 8601 form (`YYYY-MM-DD`), and SHALL replace the shown reports with the returned reports.
15. IF `POST /imports/{import_id}/audit-reports` fails, THEN THE Frontend SHALL show an error message in the active Language and SHALL keep the previously shown reports unchanged.
16. THE Frontend SHALL show each audit-report value exactly as the Backend returned it, SHALL show a null value as "not available" in the active Language, and SHALL not replace a null value with zero.
17. WHEN the shopkeeper opens an occurrence of a duplicate line, THE Frontend SHALL open the Page Review screen on the page named by the occurrence and scroll to the row named by the occurrence.
18. IF no import exists in the current session, THEN THE Reports screen SHALL show an empty state in the active Language with a hint that the report is shown per imported page and with the "upload old register" button.
19. THE Reports screen SHALL be reachable from the bottom navigation in one tap.

### Requirement 16: Privacy and Safe Handling of Data

**User Story:** As a shopkeeper, I want my customers' data to stay private, so that nothing leaves my phone and my server except the one vision call.

#### Acceptance Criteria

1. THE Frontend SHALL contain no analytics, telemetry, tracking pixel, session recording, error-reporting service or advertising code.
2. THE Frontend SHALL send network requests only to the API_Base_URL, and, only after an explicit tap by the shopkeeper, open `https://wa.me` as a link or invoke the device's own share sheet.
3. THE Frontend SHALL load every script, style, font and image from its own origin, and `frontend/README.md` SHALL contain a Content-Security-Policy example (meta tag or header) whose `connect-src` directive lists only the API_Base_URL.
4. THE Frontend SHALL store in `localStorage` only three items: the Language, the "Urdu digits" option and the acceptance of the Voice_Notice.
5. THE Frontend SHALL store no customer name, amount, phone number, message, question, answer, page photo, crop or proof image in `localStorage`, `sessionStorage`, `IndexedDB`, a cache or a service worker.
6. WHEN the screen that created a Blob object URL for a photo, crop or proof image unmounts, THE Frontend SHALL revoke that URL within the same unmount step, so that 0 Blob object URLs created by that screen remain active.
7. THE Frontend SHALL write no customer name, amount, phone number, message, question or answer to `console` at any level (log, info, warn, error, debug).
8. THE Frontend SHALL contain no API key, token or secret of any service in its source, bundle, UI or `console` output.
9. WHEN the shopkeeper taps the control that starts Speech_Input, THE Frontend SHALL show the Voice_Notice first (Requirement 14, criterion 4) unless its acceptance is already stored, and SHALL NOT start listening until the shopkeeper has accepted it.
10. IF the shopkeeper declines the Voice_Notice, THEN THE Frontend SHALL NOT start Speech_Input, SHALL NOT store acceptance, and SHALL keep the typed-text input available.
11. WHEN THE Frontend opens `share_link`, THE Frontend SHALL set `rel="noopener noreferrer"` on the link.
12. THE Frontend SHALL provide a "privacy" page in each of the three Languages that lists exactly these four items as leaving the phone: requests to the Ledger server, the page photo that the server sends to the vision model, the WhatsApp link the shopkeeper chooses to open, and the browser's speech service when the shopkeeper uses voice.
13. WHILE the Language is Urdu, THE Frontend SHALL render the privacy page right-to-left.
14. WHILE Demo_Mode is on, THE Frontend SHALL send no network request to the API_Base_URL or to any other host, as defined in Requirement 20, and the privacy page SHALL state that Demo_Mode sends no data anywhere.

### Requirement 17: Navigation, Loading States and Offline Behaviour

**User Story:** As a shopkeeper with an unreliable mobile connection, I want the app to tell me what is happening and never lose my work, so that I can trust it.

#### Acceptance Criteria

1. THE Frontend SHALL provide the routes `/` (Camera/Upload), `/pages/:pageId` (Page Review), `/customers`, `/customers/:customerId`, `/reminders`, `/reminders/:reminderId`, `/ask`, `/reports` and `/privacy`.
2. WHEN the shopkeeper opens an unknown route, THE Frontend SHALL show a "page not found" screen in the active Language containing a button that navigates to the Camera/Upload screen `/` when pressed.
3. IF a route with a `:pageId`, `:customerId` or `:reminderId` parameter refers to a record that the Backend reports as not existing, THEN THE Frontend SHALL show a "not found" message for that record in the active Language, with a button that navigates back to the parent list screen (`/customers` or `/reminders`) or to `/` for Page Review.
4. WHILE a request has been running for more than 400 milliseconds, THE Frontend SHALL show a loading state (a skeleton or spinner with a text label in the active Language) in the affected area only, and SHALL remove it within 100 milliseconds after the request succeeds or fails.
5. IF a request fails or does not complete within 30 seconds, THEN THE Frontend SHALL stop the loading state, show an error message in the affected area that states the request failed, and show a "Retry" button that re-sends the same request when pressed, while keeping all text the shopkeeper has typed.
6. WHILE the browser reports that it is offline (`navigator.onLine` is false), THE Frontend SHALL show a banner stating that the app cannot reach the server and that nothing has been lost, SHALL still allow the shopkeeper to view the screen state already in memory, and SHALL disable every button that sends a state-changing request.
7. WHEN the browser reports that it is online again (`navigator.onLine` becomes true), THE Frontend SHALL remove the offline banner within 1 second and re-enable the buttons that were disabled by the offline state.
8. WHEN the shopkeeper presses a button that sends a state-changing request, THE Frontend SHALL disable that button until the request succeeds or fails, so that two presses within 1 second send exactly one request.
9. IF the shopkeeper leaves the Page Review screen (by in-app navigation, browser back, or closing the tab) while an inline edit has been typed but not saved, THEN THE Frontend SHALL ask for confirmation before discarding the typed text, and SHALL keep the shopkeeper on the screen with the typed text unchanged if the shopkeeper chooses to stay.
10. THE Frontend SHALL not store API responses in browser storage or any cache that outlives the running page, and SHALL re-request the data every time a screen opens.

### Requirement 18: Component Tests and the End-to-End Test

**User Story:** As a developer, I want fast, repeatable tests for the screens and one end-to-end test of the main journey, so that I can change the Frontend with confidence and never touch the real Backend or Gemini.

#### Acceptance Criteria

1. WHEN `npm test` is run, THE Frontend SHALL execute the Vitest and React Testing Library (with `jsdom`) suite once in a single non-watching run, and SHALL exit with code 0 if all tests pass and a non-zero code if any test fails.
2. THE Frontend tests SHALL replace the API_Client network layer with a fake (a `fetch` mock or a mock server) and SHALL send no request to the real Backend, Gemini, WhatsApp or any other network host.
3. IF a Frontend test attempts a network request to a host that the fake does not handle, THEN THE Frontend test SHALL fail with an error naming the unhandled URL, and SHALL send no request to that host.
4. THE Frontend test suite SHALL contain component tests for: the Language_Switch (text changes, `lang` and `dir` change, choice restored from `localStorage`); Rupee_Display (whole rupees, paisa remainder, thousands separators, negative balance shown as advance); the amount input parser (accepts valid text, rejects values out of range, produces integer Paisa); the Page_Card (unclear field shows "unclear" and no value, low-confidence field shows Lantern_Glow, "this is right" clears the glow and sends no request, an edit sends only the edited field in a PATCH, confirm sends a confirm request only after a tap); the customer-resolution panel (no candidate pre-selected, `link` sent only after a tap, `save_alias` default false); the confirm-all flow (count shown, acknowledgement required for `TOTAL_MISMATCH_UNACKNOWLEDGED`, skipped reasons listed); the Error_Screen (one test per group of codes in Requirement 3, the READER_BUSY countdown and "read again" using the `page_id`); the Ink_Lift_Animation controller (the schedule finishes in under 2000 milliseconds for 40 rows, invalid `bbox` rows are skipped, Reduced_Motion skips the animation); the reminder flow (draft, edit, approve, then Web_Share path with files, `share_link` fallback path, AbortError silent); the Question Box (Voice_Notice before first listening, transcript placed in the field and not sent, candidate buttons send a second request with `customer_id`); and the audit report view (null shown as "not available", empty lists handled).
5. THE Frontend test suite SHALL contain a test for the Error_Catalog that checks that every `error_code` listed in Requirement 3, criteria 1 and 2 has a non-empty text in all three Languages, and that no text contains an unfilled `{placeholder}`.
6. THE Frontend test suite SHALL contain a test that checks that every interface string key has a non-empty text in all three Languages.
7. THE Frontend test suite SHALL contain property-based tests with `fast-check`, each run for at least 100 generated cases, for: Rupee_Display (for any integer Paisa from 0 to 999,999,999,999 the displayed text, with separators and prefix removed, parses back to the same integer Paisa through integer operations); the amount input parser (for any integer Paisa from 0 to 999,999,999,999 the text produced by the Rupee_Display without separators parses back to the same Paisa); and the Ink_Lift_Animation schedule (for any list of 0 to 200 rows the total duration is less than 2000 milliseconds and the rows start in `line_number` order).
8. THE Frontend test suite SHALL contain an accessibility check with `vitest-axe` (or `jest-axe`) on each of the six screens in each of the three Languages (18 checks in total), which reports zero violations of impact `serious` or `critical`.
9. WHEN `npm run test:e2e` is run, THE Frontend SHALL execute exactly one Playwright end-to-end test that runs the happy path against the Mock_Backend in this order: open the app; choose Urdu and check `dir="rtl"`; pick a ledger photo and press "read this page"; see the Page_Cards appear; see a Lantern_Glow field; acknowledge it; confirm one row; confirm all clearly read rows; open the customers screen and see the balance in Rupee_Display; write a reminder draft, edit it and approve it; see the approved screen with the "send on WhatsApp" button; ask a text question and see the answer card.
10. WHEN the Playwright test runs the upload step with `prefers-reduced-motion` set to `no-preference`, THE Playwright test SHALL assert that the Page_Cards are visible and operable within 2500 milliseconds after the response, and WHEN it then runs the same upload step once with `reducedMotion: 'reduce'`, it SHALL assert that the Page_Cards are visible within 100 milliseconds after the response.
11. THE Mock_Backend SHALL use the real Backend response shapes and the real error bodies (including `error_code`, `message`, `message_ur`) so that the end-to-end test fails when the Frontend types and the Backend shapes drift apart, and SHALL be defined in one file of fixtures that the Vitest tests also use.
12. IF the Frontend sends any request during the happy path to a host other than the Mock_Backend origin and the Frontend origin, THEN THE Playwright test SHALL fail and SHALL report the offending URL.
13. WHEN `test:e2e` starts, THE `test:e2e` script SHALL start the Vite preview server on port 3000 and the Mock_Backend, and WHEN the test run ends (pass, fail or interrupt), it SHALL stop both processes and leave no listener on port 3000.
14. IF port 3000 is already in use when `test:e2e` starts, THEN THE `test:e2e` script SHALL exit with a non-zero code and an error message naming port 3000, and SHALL not run the Playwright test.
15. THE Frontend tests SHALL write temporary files only to a temporary directory, and SHALL leave no new files in the project directory after a run, apart from files that Playwright and Vitest write to their configured report directories.
16. ALL test tasks in this requirement are REQUIRED under the Delivery_Rule.
17. THE Frontend test suite SHALL also contain the Demo_Mode tests listed in Requirement 20, criterion 23; the single Playwright happy-path test of criterion 9 SHALL remain unchanged.

### Requirement 19: Accessibility Verification with Lighthouse

**User Story:** As a developer, I want a repeatable check that every screen reaches an accessibility score of 90 or more, so that I know the Frontend is usable by everyone.

#### Acceptance Criteria

1. WHEN the npm script `lighthouse` is run, THE Frontend SHALL build the Frontend, serve the build with the Mock_Backend, run Lighthouse (accessibility category only) once on each of the six screens and on `/privacy` in the Urdu RTL Language and once in English (14 runs in total), and print one line per run containing the screen, the Language and the score as an integer from 0 to 100.
2. IF any score of the `lighthouse` script is below 90, THEN THE script SHALL finish all remaining runs, print for each failing run the screen, the Language and the names of the failed audits, and exit with a non-zero code.
3. WHEN all 14 scores are 90 or higher, THE `lighthouse` script SHALL exit with code 0.
4. IF the build fails, the Mock_Backend does not respond within 30 seconds, or a Lighthouse run does not complete within 120 seconds, THEN THE `lighthouse` script SHALL stop the served processes, print an error indicating which step failed, and exit with a non-zero code without printing any score as a pass.
5. THE `lighthouse` script SHALL use a mobile emulation profile (viewport width 360 pixels, Android user agent) and SHALL make no network requests except to the Mock_Backend and the Frontend origin.
6. THE Frontend SHALL document in `frontend/README.md` the last measured score for each of the 14 runs and the date of the measurement in ISO 8601 format (`YYYY-MM-DD`).
7. THE `lighthouse` script SHALL be a REQUIRED task under the Delivery_Rule and SHALL be run and exit with code 0 before the Frontend is considered done.

### Requirement 20: Demo Mode

**User Story:** As a developer or presenter, I want to replay a recorded real page, review, lantern glow, customers and reminder flow without the Backend or Gemini, so that I can show the Frontend when Gemini is busy or the Backend is unreachable, without any risk to real data.

#### Acceptance Criteria

1. THE Camera/Upload screen SHALL show a secondary button "Try with sample page", with an icon and a touch target of at least 48 by 48 CSS pixels, at all times, whether or not `VITE_DEMO_MODE` is set.
2. WHEN the shopkeeper presses "Try with sample page", THE Frontend SHALL turn Demo_Mode on, navigate to the Page Review screen of the sample page within 1000 ms, and play the Ink_Lift_Animation once under the rules of Requirement 9.
3. WHERE `VITE_DEMO_MODE` equals the text `true` at build time, THE Frontend SHALL start with Demo_Mode on and SHALL run every screen on the Demo_Fixture without a request to the Backend.
4. WHEN `VITE_DEMO_MODE` is unset, empty or any value other than `true` (including `True`, `TRUE`, `1` and `true ` with trailing space), THE Frontend SHALL start with Demo_Mode off.
5. WHILE Demo_Mode is on, THE Frontend SHALL answer every API_Client call through the Demo_Adapter, which SHALL return responses and Api_Errors in the same shapes as the Backend, so that the screens use the same code path as with the live Backend.
6. WHILE Demo_Mode is on, THE Frontend SHALL send 0 requests to the API_Base_URL and 0 requests to any other host, including 0 `POST`, `PATCH`, `PUT` and `GET` requests.
7. WHILE Demo_Mode is on, THE Frontend SHALL show the Demo_Badge on every screen, in the active Language ("Demo", "Demo", "ڈیمو"), with an icon and text, with a contrast ratio under Requirement 5, criterion 6, and without a close control.
8. WHILE Demo_Mode is on, THE Frontend SHALL prefix the document title with the word "Demo" in the active Language and SHALL show on the Page Review, Customers, Reminders and Ask screens a line of text stating that the data is a recorded sample and not the shopkeeper's ledger.
9. WHILE Demo_Mode is on, THE Frontend SHALL keep every change (edit, acknowledgement, confirm, reject, restore, customer link, reminder draft, reminder edit, approve) in the Demo_Store only, and SHALL show each change on the screen within 500 ms of the action.
10. WHEN Demo_Mode ends or the page reloads, THE Frontend SHALL discard the Demo_Store and show the Demo_Fixture in its recorded state, with 0 changes from the earlier session, on the next Demo_Mode start.
11. WHILE Demo_Mode is on, THE Frontend SHALL write nothing from the Demo_Fixture or the Demo_Store to `localStorage`, `sessionStorage`, `IndexedDB`, a cache or a service worker, and SHALL keep the `localStorage` items allowed by Requirement 16, criterion 4.
12. WHILE Demo_Mode is on, THE Frontend SHALL show an "Exit demo" button, with an icon and a touch target of at least 48 by 48 CSS pixels, on every screen.
13. WHEN the shopkeeper presses "Exit demo", THE Frontend SHALL turn Demo_Mode off, discard the Demo_Store, hide the Demo_Badge, and navigate to the Camera/Upload screen, which then uses the live Backend, within 1000 ms.
14. WHERE `VITE_DEMO_MODE` equals `true`, THE "Exit demo" button SHALL be replaced by a text stating that this build is a demo build, and the Demo_Badge SHALL stay visible.
15. THE Demo_Fixture SHALL be recorded by the Fixture_Recorder from a real run of the local Backend, with the output of the reader gateway for the sample page captured, and SHALL contain no hand-written value that the Backend did not return. Amendment: when the live Gemini read fails, the Fixture_Recorder SHALL fall back to a real in-process Backend run (temporary SQLite database) that uses the existing fake reader of the Backend test suite on `test_data/page3_english.png`; the Demo_Fixture then carries `source` `sample_data`, `source_label` "sample data" and the recording date, and the Frontend SHALL show "sample data" wording instead of any live-read claim. A Demo_Fixture with `source` `sample_data` SHALL never be labelled as a live read.
16. THE Fixture_Recorder SHALL run from the repository root with `backend/.venv`, SHALL read `GEMINI_API_KEY` only from the environment, and SHALL write no API key, token, request header or environment value into the Demo_Fixture.
17. THE Demo_Fixture SHALL contain the real responses for: the page (with `arithmetic`), the rows (with `bbox`, per-field Field_Confidence, `unclear` flags, `warnings`, `customer_link` and `match`), the customer matches, the balances, the monthly summary, the reminder candidates, the reminder settings and a reminder draft and approve response with its Share_Object, together with the sample page photo, the line crops and the proof image as local assets under `frontend/src/demo/assets/`.
18. THE Demo_Fixture SHALL contain at least one Page_Row with `customer_link.link_status` `unresolved`, taken from the read itself, so that the customer-resolution panel can be shown. WHEN the Demo_Fixture contains a Page_Row field with Field_Confidence `low` or an Unclear_Field, THE Frontend SHALL show it with the Lantern_Glow; such a field is not required.
19. THE sample page photo SHALL show only fictional customer names and no real phone number.
20. WHILE Demo_Mode is on, THE Demo_Adapter SHALL hold every money value as integer Paisa, SHALL recompute balances only by integer addition of the Demo_Fixture entries and the entries confirmed in the Demo_Store, and SHALL send or store no decimal amount.
21. WHILE Demo_Mode is on, THE Demo_Adapter SHALL give the demo customer the placeholder phone number `0000000000` and a demo `share_link`.
22. WHILE Demo_Mode is on, WHEN the shopkeeper presses "send on WhatsApp", THE Frontend SHALL open an in-app dialog with the share text, the proof image and the words "Demo: nothing was sent" in the active Language, SHALL open 0 `https://wa.me` links, SHALL make 0 calls to `navigator.share`, and SHALL keep the approved screen visible behind the dialog.
23. THE Frontend test suite SHALL contain these REQUIRED tests: a Vitest component test that the "Try with sample page" button is visible with and without `VITE_DEMO_MODE`; a component test that the Demo_Badge shows on each of the six screens in each of the three Languages and has no close control; a component test that "Exit demo" turns Demo_Mode off, empties the Demo_Store and returns to `/`; a component test that a confirm, an edit and a reminder approve in Demo_Mode send 0 `fetch` calls and leave `localStorage` unchanged; a component test that "send on WhatsApp" in Demo_Mode opens the in-app dialog and opens no `wa.me` link; a component test that the Ink_Lift_Animation plays on the sample page and is skipped under Reduced_Motion; a component test that `VITE_DEMO_MODE` values other than `true` start with Demo_Mode off; and a fixture-validity test that parses every Demo_Fixture response with the same TypeScript types and runtime validation as live responses, checks that every `*_paisa` value is a safe integer, checks the content of criterion 18, checks that every referenced asset file exists, and checks that the fixture contains no API key pattern.
24. IF the Demo_Fixture fails the validation of criterion 23 when Demo_Mode starts, THEN THE Frontend SHALL show an Error_Screen in the active Language stating that the sample could not be loaded, SHALL turn Demo_Mode off, SHALL discard any partly loaded Demo_Store, and SHALL keep the take-photo and choose-from-gallery buttons usable.
25. WHILE Demo_Mode is on, THE Frontend SHALL leave the Language, the "Urdu digits" option and all rules of Requirements 3, 4, 5, 6, 7, 10, 11 and 13 unchanged for the demo data.
26. ALL test tasks in this requirement are REQUIRED under the Delivery_Rule.
