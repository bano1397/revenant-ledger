# Implementation Plan: haunted-ui

## Overview

This plan builds the Ghost Khata Frontend in `frontend/` (React + Vite + TypeScript + Tailwind CSS) in this order: scaffold, API layer and Mock_Backend, pure logic with property tests, shell and shared components, the six screens, Demo Mode, cross-cutting tests, Playwright, Lighthouse, README.

Delivery_Rule: every test task below is REQUIRED. No task or sub-task is postfixed with `*`, and the executor SHALL implement every test sub-task. A feature task is done only when its tests are written and pass. Tests use fast-check (at least 100 runs per property, tagged `// Feature: haunted-ui, Property N: <title>`), Vitest + React Testing Library + jsdom, `vitest-axe`, and one Playwright test.

Conventions for every task:
- Frontend commands run in `frontend/`. Backend commands run from the repository root with `backend/.venv` (for example `backend/.venv/bin/python ...`).
- Pin every dependency to an exact version (`npm install --save-exact`, `--save-dev --save-exact`); no `^` or `~` ranges.
- Per-feature i18n: each feature adds its strings in its own namespace module `src/i18n/ns/<feature>.ts` (exporting `en`, `ur`, `roman`), merged by `src/i18n/index.ts` (created in 4.1). This keeps parallel tasks off the same file; the `Record<keyof ..., string>` typing and the key test still apply.
- Screen route files `src/features/*/…Page.tsx` start as stubs created in 6.3; the feature task replaces its own stub.
- Tests never call the real Backend or Gemini. Use the Mock_Backend transport of 2.5 (the global `fetch` stub throws on any unhandled URL).
- No `console.*`, no web storage outside `src/state/storage.ts`, no `fetch(` outside `src/api/fetchTransport.ts`.

## Tasks

- [x] 1. Scaffold the frontend project
  - [x] 1.1 Create the Vite + React + TypeScript + Tailwind project and test tooling
    - Create `frontend/` with Vite, React, TypeScript (strict), Tailwind CSS, PostCSS, `react-router-dom`, `zod`, `lucide-react`
    - Install and pin exact versions of all dev tooling now so later tasks do not touch `package.json`: `vitest`, `jsdom`, `@testing-library/react`, `@testing-library/user-event`, `@testing-library/jest-dom`, `fast-check`, `vitest-axe`, `axe-core`, `@playwright/test`, `lighthouse`, `chrome-launcher`, `tsx`
    - `vite.config.ts`: dev server and preview on port 3000 with `strictPort: true` (SPA fallback is Vite default)
    - `vitest.config.ts` (jsdom, setup file, `vitest run` single pass) and `tests/setup.ts` that replaces `globalThis.fetch` with a function throwing `Unhandled request: <url>` and resets `localStorage` between tests
    - npm scripts: `dev`, `build` (`tsc --noEmit && vite build`), `preview`, `test` (`vitest run`), `test:e2e` (`node scripts/e2e.mjs`), `lighthouse` (`node scripts/lighthouse.mjs`), `check:contract`
    - `frontend/.env.example` listing `VITE_API_URL=` and `VITE_DEMO_MODE=false` (names only); create a minimal `frontend/README.md` placeholder; add `frontend/node_modules`, `frontend/dist`, Playwright and Lighthouse report folders to `.gitignore`
    - Add a smoke test and confirm `npm run build` and `npm test` exit 0
    - _Requirements: 1.1, 1.4, 1.5, 1.6, 1.8, 1.12, 1.13, 1.14, 18.1, 18.2, 18.3_

  - [x] 1.2 Implement env config and route matching, with property tests
    - `src/config/env.ts`: `DEFAULT_API_URL`, `normaliseBaseUrl`, `isDemoBuild`
    - `src/routes.ts`: `matchRoute(path)` for the nine routes and `notFound`
    - [x] 1.2.1 Write property test for base URL normalisation
      - **Property 1: Base URL normalisation**
      - **Validates: Requirements 1.2, 1.3**
    - [x] 1.2.2 Write property test for the strict demo build flag
      - **Property 2: Demo build flag is strict**
      - **Validates: Requirements 1.14, 20.3, 20.4**
    - [x] 1.2.3 Write property test for total route resolution
      - **Property 3: Route resolution is total**
      - **Validates: Requirements 1.9, 1.11, 17.1, 17.2**
    - _Requirements: 1.2, 1.3, 1.9, 1.11, 1.14, 17.1, 20.4_

  - [x] 1.3 Self-host the Noto Nastaliq Urdu font with its OFL licence
    - At dev time (not at runtime) fetch the Google Fonts CSS for Noto Nastaliq Urdu with `curl` (send a modern browser User-Agent so woff2 is served), and download the woff2 from the returned `url(...)`
    - If the CSS lists several `unicode-range` subsets, pick the `arabic` subset file and document that choice; save as `frontend/public/fonts/NotoNastaliqUrdu-Variable.woff2`
    - Download the SIL Open Font License text for the font (from the `google/fonts` or `notofonts` repository) into `frontend/public/fonts/OFL.txt`
    - Append an "Attribution" note to `frontend/README.md`: font name, licence (OFL 1.1), source URL, which subset was chosen, and that nothing is loaded from a third-party host at runtime
    - Add a test that the font file exists, is larger than 10 KB, starts with the `wOF2` magic bytes, and that `OFL.txt` exists and contains "SIL OPEN FONT LICENSE"
    - _Requirements: 4.9, 4.10, 16.3_

- [x] 2. Build the API layer and the Mock_Backend
  - [x] 2.1 Define zod schemas and inferred types for every Backend response
    - `src/api/schemas.ts` as in the design Data Models: Confidence, statuses, `field`, RowFields, BBox, MatchResult, PageRow, Notice, RowEditResponse, Arithmetic, Page, PageWithRows, `paginated`, CustomerActionResponse, ConfirmAllResponse, Customer, Entry, Balance, MonthlySummary, AuditRecord, Import, AuditReport (Totals, Gap, Duplicate, Occurrence), ReminderSettings, Share, Reminder, Candidate, QueryAnswer
    - Every `*_paisa` is `z.number().int().safe()`
    - Read `backend/app/schemas/*.py` to confirm field names and nullability before writing
    - Write schema unit tests with one valid and one drifted sample per schema (a retyped field fails)
    - _Requirements: 2.10, 18.11_

  - [x] 2.2 Implement ApiError normalisation with a property test
    - `src/api/errors.ts`: `ApiError`, `normaliseError`, `networkError`, `clientValidationError`, `retryAfterFrom` (body value first, then header; F3: header may be unreadable cross-origin)
    - [x] 2.2.1 Write property test for error normalisation
      - **Property 4: Error normalisation**
      - **Validates: Requirements 2.2, 2.3, 2.6**
    - _Requirements: 2.2, 2.3, 2.4, 2.6_

  - [x] 2.3 Implement the transport seam, API_Client, paging and URL helpers
    - `src/api/transport.ts`, `fetchTransport.ts` (the only `fetch(` in `src/`, 30 s timeout via AbortController), `client.ts` (`createApiClient({getTransport, baseUrl})` with `get`, `send`, `upload` (60 s), `blob`, `assertPaisa`), `paging.ts` (`buildQuery`, `loadAll`, `windowItems`; F1 bare-array endpoints use `getArray` and a client-side window), `urls.ts` (`resolveApiUrl`, `resolveImageUrl`)
    - A module-level transport registry so Demo Mode can swap the transport later (`setTransportProvider`)
    - No retry, no cookie, no custom header; JSON bodies set only `Content-Type`; FormData sets none
    - Unit tests: timeout produces `NETWORK_ERROR`, caller abort rejects with `AbortError`, zod failure on 2xx produces `HTTP_ERROR`, multipart for uploads, requests only to the base URL
    - [x] 2.3.1 Write property test for the paisa guard
      - **Property 5: Paisa guard**
      - **Validates: Requirements 2.7, 2.8**
    - [x] 2.3.2 Write property test for query building and complete paging
      - **Property 6: Query building and complete paging**
      - **Validates: Requirements 2.11, 10.1**
    - _Requirements: 1.8, 2.1, 2.4, 2.5, 2.7, 2.8, 2.9, 2.11, 2.12, 2.13_

  - [x] 2.4 Implement typed endpoint modules
    - `src/api/endpoints/`: `pages.ts`, `rows.ts`, `imports.ts`, `customers.ts`, `balances.ts`, `entries.ts`, `reminders.ts`, `queries.ts`, `summary.ts`, `audit.ts` covering every endpoint listed in the requirements Introduction, with the schema for each response
    - Unit tests against the Mock_Backend transport: one call per endpoint returns data that parses; 201/200 for the customer action are both accepted (F5)
    - _Requirements: 2.1, 2.9, 2.10, 2.11_

  - [x] 2.5 Build the Mock_Backend data, handler, fixtures module and transport
    - `tests/mock-backend/data/*.json` using real Backend shapes: a page with 4 rows (one `low` amount, one `unclear` field, one unresolved link with two candidates, one clean row), page arithmetic, balances (including an advance and a zero balance), summary, customers, entries, audit records, reminder candidates, settings, draft and approved reminder with `share`, a query answer per intent kind, an import with a rejected file, an audit report with nulls, PNG bytes for the image, crop and proof routes, and real error bodies including `message_ur`
    - `tests/mock-backend/handler.ts`: `handle(req, state) -> MockResponse | undefined` over a mutable `MockState` (confirm, edit, approve change state)
    - `tests/mock-backend/fixtures.ts` (one module of fixtures used by Vitest and Playwright) and `tests/mock-backend/transport.ts` (throws `Unhandled request: METHOD URL`)
    - Write a test that parses every data file with the live zod schemas and a test that the transport throws for an unhandled URL
    - _Requirements: 18.2, 18.3, 18.11_

  - [x] 2.6 Add the Mock_Backend contract check against the real pydantic models
    - `frontend/scripts/check-fixture-contract.py`: from the repository root with `backend/.venv`, load every JSON under `frontend/tests/mock-backend/data/` and `frontend/src/demo/fixtures/` (skip the demo folder if empty) and validate each response object against the real pydantic response models in `backend/app/schemas/`; exit non-zero with the failing file and field
    - npm script `check:contract` runs it (`../backend/.venv/bin/python scripts/check-fixture-contract.py` resolved from the repo root)
    - Add a Vitest test that runs the script with `child_process.spawnSync` and asserts exit code 0
    - Run it now and fix any mock data that drifts from the Backend
    - _Requirements: 18.11, 20.23_

- [x] 3. Checkpoint - API layer
  - Ensure all tests pass, ask the user if questions arise.

- [x] 4. Implement pure logic with property tests
  - [x] 4.1 Build the i18n infrastructure and template renderer
    - `src/i18n/keys.ts`, `en.ts` (key set defined with `as const`), `ur.ts` and `roman.ts` typed `Record<keyof typeof en, string>`, `index.ts` merging `src/i18n/ns/*.ts`, `template.ts` with `{name}` values and `[[ optional clause ]]` handling
    - Seed the base strings: app name, nav labels (Scan, Customers, Reminders, Ask, Reports), Language_Switch labels ("اردو", "Roman Urdu", "English"), entry-type labels (Req 4.17), common buttons, "unclear", "check this", "please check", "not available"
    - Key test: every key non-empty in all three Languages with equal placeholder sets
    - [x] 4.1.1 Write property test for placeholder-free rendering
      - **Property 8: Rendered text never shows a placeholder**
      - **Validates: Requirements 3.7**
    - _Requirements: 3.7, 4.1, 4.8, 4.17, 18.6_

  - [x] 4.2 Build the Error_Catalog and error actions
    - `src/i18n/errorCatalog.ts`: entries for all 56 Backend `ErrorCode` values (Req 3.1), the ledger-core and HTTP-status codes, `NETWORK_ERROR`, `HTTP_ERROR` (Req 3.2), and the notice and skip codes (Req 3.3); 1 to 200 characters per Language (1 to 120 for notice and skip codes); `renderErrorText`
    - `src/i18n/errorActions.ts`: `actionsFor`, `countdownStart` per Requirement 3.9 to 3.25
    - Catalog test, including a plain text scan of `backend/app/services/messages.py` proving every `ErrorCode` member is in the catalog, and no unfilled placeholder
    - [x] 4.2.1 Write property test for Error_Catalog coverage
      - **Property 7: Error_Catalog coverage**
      - **Validates: Requirements 3.1, 3.2, 3.3, 3.4**
    - [x] 4.2.2 Write property test for error actions and countdown
      - **Property 9: Error actions and countdown**
      - **Validates: Requirements 3.9, 3.11, 3.12, 3.13, 3.18, 3.20, 3.22**
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.9, 3.11, 3.12, 3.13, 3.14, 3.15, 3.16, 3.18, 3.19, 3.20, 3.21, 3.22, 3.24, 18.5_

  - [x] 4.3 Implement storage, digits, dates, text helpers and the LanguageProvider
    - `src/state/storage.ts` (the only module touching web storage; keys `gk.lang`, `gk.urduDigits`, `gk.voiceNotice`; all access in try/catch)
    - `src/lib/digits.ts`, `src/lib/dates.ts` (`formatDate` by string position, no `Date`; month name tables), `src/lib/text.ts` (`displayText`, identity)
    - `src/state/LanguageProvider.tsx`: `resolveInitialLanguage`, `lang`/`dir` on `document.documentElement`, `t`, `formatDate`, `urduDigits` option
    - Component tests: text changes within one render, `lang` is `ur`/`ur-Latn`/`en`, `dir` is `rtl` only for Urdu, restore from `localStorage`, invalid stored value falls back, blocked storage does not throw
    - [x] 4.3.1 Write property test for initial Language resolution
      - **Property 10: Initial Language resolution**
      - **Validates: Requirements 4.6, 4.7**
    - [x] 4.3.2 Write property test for unchanged Backend text display
      - **Property 11: Backend text is displayed unchanged**
      - **Validates: Requirements 4.13**
    - [x] 4.3.3 Write property test for digit localisation and date display
      - **Property 12: Digit localisation and date display**
      - **Validates: Requirements 4.14, 4.15, 4.16**
    - _Requirements: 4.2, 4.3, 4.4, 4.5, 4.6, 4.7, 4.13, 4.14, 4.15, 4.16, 16.4, 16.5, 18.4_

  - [x] 4.4 Implement money, amount input and upload validators
    - `src/lib/money.ts` (`splitPaisa`, `rupeeText`, `rupeeDigits`, `describeBalance`; integer arithmetic only), `src/lib/amountInput.ts` (`parseAmountInput`), `src/lib/validators.ts` (`validateDateInput`, `validateYear`, `validatePageNumber`, `validatePhoto`, `validateCustomerName`, `validateShopName`)
    - Example tests: 150050 shows "1,500.50", 150000 shows "1,500", Urdu suffix, advance wording, range message values
    - [x] 4.4.1 Write property test for the Rupee_Display round trip
      - **Property 13: Rupee_Display round trip**
      - **Validates: Requirements 7.1, 7.2, 7.3, 7.4**
    - [x] 4.4.2 Write property test for the amount input parser
      - **Property 14: Amount input parser**
      - **Validates: Requirements 7.5, 7.6**
    - [x] 4.4.3 Write property test for balance classification
      - **Property 15: Balance classification**
      - **Validates: Requirements 7.7**
    - [x] 4.4.4 Write property test for date input validation
      - **Property 16: Date input validation**
      - **Validates: Requirements 7.9, 7.11**
    - [x] 4.4.5 Write property test for upload input validators
      - **Property 17: Upload input validators**
      - **Validates: Requirements 8.3, 8.6, 15.3**
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 7.5, 7.6, 7.7, 7.9, 7.11, 8.3, 8.6, 15.3, 18.4, 18.7_

  - [x] 4.5 Implement request builders and Language mappings
    - `src/lib/requestBuilders.ts`: `buildRowPatch`, `buildLinkBody`, `buildCreateBody`, `buildConfirmAllBody`, `buildDraftBody`, `buildQueryRequest`, `answerLanguageFor`, `reminderLanguageFor`, `countChars` (code points, F9), `eligibleCount`
    - `src/lib/customerPanelState.ts`: initial panel state with `saveAlias: false` and a reducer that returns it to false after each request
    - [x] 4.5.1 Write property test for the single-field row patch
      - **Property 23: Row patch carries one field**
      - **Validates: Requirements 10.11**
    - [x] 4.5.2 Write property test for customer action bodies and the name rule
      - **Property 24: Customer action bodies and name rule**
      - **Validates: Requirements 10.22, 10.23, 10.24, 12.6, 12.15**
    - [x] 4.5.3 Write property test for confirm-all eligibility and body
      - **Property 25: Confirm-all eligibility and body**
      - **Validates: Requirements 3.25, 10.27, 10.28, 10.29**
    - [x] 4.5.4 Write property test for the draft body and character counter
      - **Property 27: Draft body and character counter**
      - **Validates: Requirements 13.5, 13.9**
    - [x] 4.5.5 Write property test for the question request builder and Language mappings
      - **Property 29: Question request builder and language mappings**
      - **Validates: Requirements 4.18, 4.19, 14.9, 14.11**
    - _Requirements: 4.18, 4.19, 10.11, 10.22, 10.23, 10.24, 10.27, 10.28, 10.29, 12.6, 12.15, 13.5, 13.9, 14.9, 14.11_

  - [x] 4.6 Implement lantern state, field display and speech text
    - `src/lib/lantern.ts` (`lanternState`, `confirmGate`), `src/lib/fieldDisplay.ts` (unclear is never a value), `src/lib/speechText.ts` (cards, balances, drafts, answers; unclear spoken as the word, amounts from `splitPaisa`)
    - [x] 4.6.1 Write property test for lantern state
      - **Property 20: Lantern state**
      - **Validates: Requirements 11.1, 11.2, 11.3, 11.4, 11.6, 11.10**
    - [x] 4.6.2 Write property test for the confirm gate
      - **Property 21: Confirm gate**
      - **Validates: Requirements 11.9**
    - [x] 4.6.3 Write property test that unclear fields are never shown or spoken as a value
      - **Property 22: Unclear fields are never shown or spoken as a value**
      - **Validates: Requirements 6.4, 6.5, 10.7, 10.32**
    - _Requirements: 6.4, 6.5, 10.7, 10.32, 11.1, 11.2, 11.3, 11.4, 11.6, 11.9, 11.10_

  - [x] 4.7 Implement the Ink_Lift scheduler
    - `src/lib/inkPlan.ts`: `isValidBox`, `isFullPageBox`, `planInkLift` with the constants of the design (lift 600 ms, card fade 200 ms starting at 360 ms, stagger capped at 80 ms, budget 1800 ms); zero-area boxes are invalid
    - Example tests: 1, 16, 40 and 200 rows, Reduced_Motion returns no entries, invalid row keeps its card slot
    - [x] 4.7.1 Write property test for schedule bounds and order
      - **Property 18: Ink_Lift schedule bounds and order**
      - **Validates: Requirements 9.4, 9.5, 9.6, 9.8**
    - [x] 4.7.2 Write property test for bounding box classification
      - **Property 19: Bounding box classification**
      - **Validates: Requirements 9.9**
    - _Requirements: 9.4, 9.5, 9.6, 9.8, 9.9, 18.4, 18.7_

  - [x] 4.8 Implement share decision, list helpers, single-flight and null formatting
    - `src/lib/shareDecision.ts` (`decideShare`, `classifyShareError`), `src/lib/filterWindow.ts` (`filterByName`, uses `windowItems` from `api/paging.ts`), `src/lib/singleFlight.ts`, `src/lib/fmtNullable.ts` (takes the "not available" text so it never returns zero for null)
    - [x] 4.8.1 Write property test for customer search and the show-more window
      - **Property 26: Customer search and show-more window**
      - **Validates: Requirements 12.5, 12.14, 12.16**
    - [x] 4.8.2 Write property test for the share decision
      - **Property 28: Share decision**
      - **Validates: Requirements 13.14, 13.15, 13.16, 13.17**
    - [x] 4.8.3 Write property test that null report values are never shown as zero
      - **Property 30: Null report values are never shown as zero**
      - **Validates: Requirements 15.16**
    - [x] 4.8.4 Write property test for single flight
      - **Property 31: Single flight**
      - **Validates: Requirements 17.8**
    - _Requirements: 12.5, 12.14, 12.16, 13.14, 13.15, 13.16, 13.17, 15.16, 17.8_

- [x] 5. Checkpoint - Pure logic
  - Ensure all tests pass, ask the user if questions arise.

- [x] 6. Build the theme, shell and shared components
  - [x] 6.1 Add the haunted theme and base components
    - `tailwind.config.ts` and `src/styles/index.css`: dark theme, CSS-only paper texture (or a local image of 100 KB or less), `@font-face` for `/fonts/NotoNastaliqUrdu-Variable.woff2` with `font-display: swap` and a system fallback stack, Urdu line height of at least 1.8, glow and sweep keyframes, a global `prefers-reduced-motion: reduce` rule, logical (`ms-*`/`me-*`/`start-*`) utilities only
    - Components: `Icon` (one icon per action, Requirement 6.1), `Button` (48 px minimum, 64 px primary, icon + label, focus ring of at least 2 px), `Field` (visible label, inline error with icon), `RupeeText`, `IsolatedText` (`dir="auto"` isolate), `Skeleton`
    - Component tests: button sizes via class contract, label required, error text has an icon, `IsolatedText` leaves text unchanged, decorative elements are `aria-hidden` and `pointer-events-none`
    - _Requirements: 4.9, 4.11, 4.12, 5.1, 5.2, 5.4, 5.5, 5.7, 5.8, 5.9, 5.10, 5.11, 5.13, 5.15, 6.1_

  - [x] 6.2 Implement shared hooks
    - `src/state/useRequest.ts` (400 ms delayed loading flag, `retry`), `useObjectUrl.ts` (create and revoke in cleanup), `useReducedMotion.ts`, `useAckStore.ts` (in-memory Set), `useSpeechOutput.ts` (voice lookup per Language, cancel within 500 ms, unavailable message, no cross-language fallback), `useSpeechInput.ts` (feature detection, 10 s no-speech timer, error mapping)
    - Hook tests with mocked `matchMedia`, `speechSynthesis`, `SpeechRecognition`, and `URL.createObjectURL` (revoked on unmount)
    - _Requirements: 5.13, 6.2, 6.3, 6.7, 6.9, 6.10, 11.6, 11.11, 14.22, 16.6, 17.4, 17.5_

  - [x] 6.3 Build the app shell, providers and route stubs
    - `OnlineProvider` and `OfflineBanner` (`navigator.onLine`, banner removed within 1 s, `canMutate`), `NoticeProvider`, minimal `state/DemoProvider.tsx` (context with `on=false`, completed in 15.6), `LanguageSwitch`, `BottomNav` (five items, `aria-current="page"`, mirrored in Urdu, shown at 767 px or less), `AppShell` (renders the Demo_Badge slot, single `h1` per screen, skip link), `ErrorBoundary` (static three-language panel, logs nothing)
    - `src/App.tsx` and `src/main.tsx` with `BrowserRouter` and the nine routes, rendering stub components in `src/features/*` (CapturePage, ReviewPage, CustomersPage, CustomerDetail, RemindersPage, ReminderPage, AskPage, ReportsPage, PrivacyPage, NotFoundPage) that later tasks replace
    - Component tests: Language_Switch changes text, `lang` and `dir`; bottom navigation shows the current item; offline banner appears and mutating buttons are disabled, then clears within 1 s; unknown route shows not-found; direct open of a deep link renders the screen
    - _Requirements: 1.9, 1.10, 1.11, 4.1, 4.2, 5.16, 5.17, 17.1, 17.2, 17.6, 17.7, 19.5_

  - [x] 6.4 Build the ErrorScreen, notices and ReadAloudButton
    - `ErrorScreen` (catalog text, `role="alert"`, ghost or lantern art with empty alt, closed `<details>` for the English message, `message_ur` only for unknown codes in Urdu, countdown that keeps "read again" enabled, actions from `actionsFor` wired through callbacks), `NoticeBanner` (`role="status"`, dismissible, stays until dismissed), `ReadAloudButton` (hidden if unsupported)
    - Component tests, one per code group of Requirement 3: reader codes with countdown and `read again` using the error's `page_id`, `READER_TOO_MANY_ROWS` without "read again", `PAGE_ALREADY_UPLOADED`, image codes, `REMINDER_STALE` with balance, `DRAFT_ALREADY_OPEN`, block-only codes, `NETWORK_ERROR`, 5xx, unknown code with and without `message_ur`, no `{...}` visible, notice announcement
    - _Requirements: 3.5, 3.6, 3.8, 3.9, 3.10, 3.11, 3.12, 3.13, 3.14, 3.15, 3.16, 3.19, 3.20, 3.21, 3.22, 3.23, 3.24, 3.26, 3.27, 3.28, 6.2, 6.7, 6.10, 18.4_

- [x] 7. Camera/Upload screen
  - [x] 7.1 Build the capture flow with the reading state
    - Replace `CapturePage` stub: take-photo and gallery buttons on one hidden input (`accept` JPEG/PNG/WebP; `capture="environment"` for take photo), optional year and page number with validators, preview via `useObjectUrl`, "read this page" button, `POST /pages` with 60 s limit, progress with Cancel (abort returns to the preview with inputs unchanged), disabled while uploading, navigation to `/pages/{id}` with `{playInk: true}` on 201, retry through `POST /pages/{id}/read` when the error carries `page_id`, retry of the upload only on "try again" otherwise, file kept in memory only
    - `ReadingState` (lantern sweep every 3 s, "up to 60 seconds" hint, "photo is safe" message after 20 s, static under Reduced_Motion)
    - Namespace strings in `src/i18n/ns/capture.ts`
    - Component tests: invalid file rejected before any request and inputs untouched, preview within 1 s, nothing sent until the button press, only filled fields in the form, cancel keeps the preview, failure with `page_id` calls `/read` not `/pages`, failure without `page_id` keeps the file, double press sends one request, no web storage written
    - _Requirements: 8.1, 8.2, 8.3, 8.4, 8.5, 8.6, 8.7, 8.8, 8.12, 8.13, 8.14, 8.15, 9.1, 9.2, 9.8, 17.8_

  - [x] 7.2 Add waiting pages and the multi-file hand-off
    - `PendingPages` (`GET /pages?status=pending_read&limit=50`, 15 s timeout, thumbnails from `resolveImageUrl`, page number, "read again", list-failure message with retry while the capture buttons stay usable)
    - When two or more files are chosen in the gallery, store them in the in-memory holder `state/pendingImportFiles.ts` (created in 12.1) and offer the Old-Register flow at `/reports`
    - Component tests: waiting pages shown newest first, failure keeps buttons usable, "read again" calls `/read`, multi-file selection offers the Old-Register flow and uploads nothing
    - _Requirements: 8.9, 8.10, 8.11_

- [x] 8. Page Review screen
  - [x] 8.1 Load the page and render Page_Cards
    - Replace `ReviewPage` stub: `GET /pages/{id}` and `loadAll` rows with `limit=200`; partial rows stay visible on failure and no final count until all rows load; `PAGE_NOT_FOUND` shows `RecordNotFound` (component created here in `features/RecordNotFound.tsx`, button to `/`); row reducer context (replace row from response, errors per row, pending per kind through `singleFlight`) and an ack-store context for later tasks; `location.state.scrollToRowId` scrolls to the card
    - `PhotoZoom` (100 to 400 percent in steps of 100), `PageCard` display only: crop image with text placeholder on error, five fields via `fieldDisplay`, Rupee_Display, date text, type icon and label, status chip, warnings and the duplicate warning, missing-field markers, read-aloud button; cards sorted by `line_number`
    - Namespace strings in `src/i18n/ns/review.ts`
    - Component tests: ordering, unclear field shows "unclear" and no value, crop failure placeholder, partial load failure, no request except GETs on load, page not found
    - _Requirements: 10.1, 10.2, 10.3, 10.4, 10.5, 10.6, 10.7, 10.8, 10.9, 10.19, 10.32, 6.2, 6.4, 6.5, 15.17, 17.3_

  - [x] 8.2 Add editing, acknowledgement, confirm, reject and restore with the Lantern_Glow
    - `LanternField` (pulsing glow for `low` and unclear, steady outline for `medium`, lantern icon and text, digits at full opacity and unblurred, static under Reduced_Motion), `FieldEditor` (amount through `parseAmountInput`, date and text passed through unchanged, udhaar/jama choice), "this is right" (client-side only, no request), `AckStep` (lists blocking fields, unclear ones can only be edited, no confirm request until none remain), confirm / reject / restore buttons by status, in-flight disabling, undo-not-available text, notices shown through `NoticeBanner`, `ROW_INCOMPLETE` opens the editors of `missing_fields`, validation errors keep the typed text and the stored row
    - Component tests: low shows glow, "this is right" clears glow with 0 requests, PATCH carries only the edited field, failed edit keeps glow and typed text, confirm sends only after the tap, confirm with a glowing field opens the ack step and sends nothing, `ROW_INCOMPLETE` opens editors, `DUPLICATE_ENTRY` offers only reject, `CORRECTION_LOG_FAILED` notice, reload brings the glow back, Reduced_Motion has no animation class
    - _Requirements: 10.10, 10.11, 10.12, 10.13, 10.14, 10.15, 10.16, 10.17, 10.18, 10.20, 10.33, 10.34, 11.1, 11.2, 11.3, 11.4, 11.5, 11.6, 11.7, 11.8, 11.9, 11.10, 11.11, 11.12, 11.13, 3.17, 3.18, 3.26_

  - [x] 8.3 Add the customer-resolution panel
    - `CustomerPanel` embedded in `PageCard`: candidates as 48 px buttons with name, score and name/alias source, none pre-selected; `link` only after a tap; "remember this spelling" unchecked by default and reset after each request; create-new input (1 to 100 characters, disabled while empty) prefilled from `proposed_name`; linked state with "change" that uses `GET /customer-matches?name=`; failures keep the panel open with the catalog message
    - Component tests: nothing pre-selected, `link` sent only after a tap, `save_alias` false by default and after a request, create-new rules, change flow, failure keeps the link unchanged
    - _Requirements: 10.21, 10.22, 10.23, 10.24, 10.25_

  - [x] 8.4 Add confirm-all, page arithmetic and the finished state
    - `ConfirmAll`: eligible count, disabled with text at zero, explicit confirmation step with the count, `{}` body or `acknowledge_total_mismatch: true` only after the checkbox and confirm press on `TOTAL_MISMATCH_UNACKNOWLEDGED`, result with confirmed count and each skipped row's reason text
    - Arithmetic panel (written total, computed total, difference, warning icon and text), finished state at `reviewed` with `row_counts` and buttons to scan next and open customers, unsaved-edit guard (`useBlocker` and `beforeunload`) through a dirty flag in the row context
    - Component tests: count shown, zero disables, mismatch flow, skipped reasons, finished state, leaving with a typed edit asks first and staying keeps the text
    - _Requirements: 3.25, 10.26, 10.27, 10.28, 10.29, 10.30, 10.31, 17.9_

  - [x] 8.5 Implement the Ink_Lift_Animation
    - `useInkLift` (plan from `planInkLift`, one measurement pass for `--dx/--dy/--s`, capture-phase passive `pointerdown`/`keydown`/`touchstart` cancel that never stops the event, end timer), `InkLayer` (band positioned by bbox, real handwriting pixels via background position, `transform` and `opacity` only, no third-party library), card fade-in class, play once from `location.state.playInk` then clear it, "replay" button for pages already `ready_for_review` or later (does nothing under Reduced_Motion), cards focusable from the first frame
    - Component tests: plays once, skipped under Reduced_Motion with cards at rest, cancel on pointer or key within one frame and the event still reaches its target, invalid bbox row still gets a card, no row value changes, replay plays once
    - _Requirements: 9.3, 9.4, 9.5, 9.6, 9.7, 9.8, 9.9, 9.10, 9.11, 9.12, 9.13, 9.14, 5.13, 5.15_

- [x] 9. Customers screen
  - [x] 9.1 Build the balances list, search, add and month summary
    - Replace `CustomersPage` stub: `GET /balances` bare array shown in Backend order with client-side `windowItems` ("show more", F1), `BalanceCard` (name, Rupee_Display, advance label, "nothing due", days overdue and date only when `oldest_unpaid_date` is not null, read-aloud), device-side search with "no customer found" and the more-loaded hint, add customer (trimmed 1 to 100), `MonthSummary` from `GET /summary` for the current month (no totals computed on device), skeleton and empty state with "scan your first page", failure keeps loaded cards and typed text with retry
    - Namespace strings in `src/i18n/ns/customers.ts`
    - Component tests: Backend order kept, search filters in place and never calls the Backend, advance and zero displays, null overdue omitted, validation of the name, add success clears input, failure keeps input, show more appends
    - _Requirements: 12.1, 12.2, 12.3, 12.4, 12.5, 12.6, 12.10, 12.12, 12.13, 12.14, 12.16, 12.17, 7.7, 7.8, 6.2_

  - [x] 9.2 Build the customer detail
    - Replace `CustomerDetail` stub: `GET /balances/{id}`, confirmed entries from `GET /entries?customer_id=&status=confirmed` (bare array, windowed), rename with the same name rule, read-only history from `GET /customers/{id}/audit` and `GET /entries/{id}/audit` (no edit or delete control), month picker (12 valid months, default current) with `GET /summary?year=&month=&customer_id=`, embed `ReminderSettingsForm` (from 10.1) and a "send reminder" button that navigates to `/reminders` with the customer id in router state, `CUSTOMER_NOT_FOUND` shows `RecordNotFound` back to `/customers`
    - Component tests: entries in Backend order, rename validation and failure keeps previous name, history is read-only, month totals come from `/summary`, not-found
    - _Requirements: 12.7, 12.8, 12.9, 12.11, 12.12, 12.15, 12.17, 17.3_

- [x] 10. Reminders screen
  - [x] 10.1 Build candidates, reminder settings and the draft options form
    - Replace `RemindersPage` stub: `GET /reminders/candidates` (paged, Backend order), each candidate with balance, days overdue, ISO date, proof icon, "no phone number", "do not remind" (icon plus text), "open draft"; `ReminderSettingsForm` (`GET` and `PUT /customers/{id}/reminder-settings`, phone sent unchanged, `INVALID_PHONE` shown beside the field with the saved values kept); options form (message language urdu or roman_urdu with preselection only from the active Language, shop name 0 to 100 with counter, "mention the proof" checked) and `POST /reminders/drafts` via `buildDraftBody`; accepts a customer id from router state; empty state; failure with retry and no stale list
    - Namespace strings in `src/i18n/ns/reminders.ts`
    - Component tests: do-not-remind disables writing, open draft button, English Language leaves language unselected, draft body fields, settings save only after the button, invalid phone keeps typed text, empty and error states
    - _Requirements: 13.1, 13.2, 13.3, 13.4, 13.5, 13.25, 13.26, 13.27, 4.19_

  - [x] 10.2 Build the draft screen
    - Replace `ReminderPage` stub (route chooses draft or approved by status): `DraftScreen` with the message in a `<textarea dir={direction}>` exactly as returned, balance, oldest unpaid date, status "draft", proof image, code-point counter `used / 1,000` with an over-limit state, save (`PATCH`, `MESSAGE_TEXT_INVALID` keeps typed text), discard (returns to the list without "open draft"), approve (saves an unsaved edit first, then one `POST .../approve`, no bulk control, no automatic approve), error screens for `REMINDER_STALE`, `CUSTOMER_DO_NOT_REMIND`, `REMINDER_NOT_DRAFT`, `CUSTOMER_NOT_FOUND`, `REMINDER_NOT_FOUND` that keep the draft text visible and copyable, read-aloud
    - Component tests: text unchanged until edited, counter counts code points, PATCH then approve order with a single approve, approve never fires on load, stale shows balance and re-draft, discard
    - _Requirements: 13.6, 13.7, 13.8, 13.9, 13.10, 13.11, 13.12, 13.21, 13.23, 13.27, 3.19, 3.20, 6.2, 17.3_

  - [x] 10.3 Build the approved screen, sharing and history
    - `ApprovedScreen`: final text, proof image, plain wording that the app did not send anything (never "sent" or "delivered"), "send on WhatsApp" and "save proof image" (48 px or more); prefetch the proof Blob into a `File` on mount (design: keeps `navigator.share` inside the tap), then `decideShare`: Web Share with files, else open `share_link` with `rel="noopener noreferrer"`; `AbortError` silent; other failures show a message plus a fallback button; download via `GET .../proof?download=true` named from `proof_filename` with the object URL revoked; `HistoryTab` (`status=approved` and `status=draft`, 20 per page)
    - Component tests: Web Share path, `share_link` fallback path, AbortError silent with buttons enabled, share failure shows fallback, proof fetch failure shows fallback, download failure message, no "sent"/"delivered" wording, history lists with ISO dates
    - _Requirements: 13.13, 13.14, 13.15, 13.16, 13.17, 13.18, 13.19, 13.20, 13.22, 13.24, 16.2, 16.6, 16.11_

- [x] 11. Question Box
  - [x] 11.1 Build the text question flow and answer cards
    - Replace `AskPage` stub: text field, three example chips per Language (fill the field only), "ask" with `buildQueryRequest`, loading state, inline `QUERY_TEXT_INVALID` with typed text kept, 15 s limit to `NETWORK_ERROR`, error screens, `AnswerCard` per `intent.kind` (exact balance card, candidates as 48 px buttons with none selected and a second `POST /queries` with the same text and `customer_id`, none, total outstanding, top overdue in order, unknown), `answer_text` verbatim in its `direction`, `message_ur` rule, `parser_used` in a closed `<details>`, read-aloud, text and answer in memory only
    - Namespace strings in `src/i18n/ns/ask.ts`
    - Component tests: one per intent kind, chip does not send, candidate button sends second request with `customer_id`, `message_ur` shown only in Urdu with non-urdu answer language, nothing stored
    - _Requirements: 14.1, 14.2, 14.9, 14.10, 14.11, 14.12, 14.13, 14.14, 14.15, 14.16, 14.17, 14.18, 14.19, 14.20, 14.21, 14.23, 14.24, 6.2_

  - [x] 11.2 Add voice input and the Voice_Notice
    - `VoiceNotice` dialog (first press shows it; "OK, listen" stores acceptance and starts listening; declining starts nothing and stores nothing; the "voice and privacy" link reopens it), microphone button (48 px, hidden when unsupported), listening state with icon, text and a ring that is static under Reduced_Motion, transcript fills the text field and is never sent, failure messages naming the cause (denied, no speech in 10 s, no network) with the field kept
    - Component tests: notice before first listening, decline path, acceptance stored in the `gk.voiceNotice` key only, transcript placed but not sent, each failure cause, mic hidden without the API
    - _Requirements: 14.3, 14.4, 14.5, 14.6, 14.7, 14.8, 14.22, 6.6, 6.7, 16.9, 16.10_

- [x] 12. Old-Register import and Audit Report
  - [x] 12.1 Build the import flow with polling
    - Replace `ReportsPage` stub: multi-file picker and optional year (`validateYear`), `state/pendingImportFiles.ts` in-memory holder (consumed from 7.2), "start" sends one `POST /imports` (60 s) only after the press, `TOO_MANY_PAGES`, `IMPORT_TOO_LARGE` and network failures keep the files, `useImportPolling` (`setTimeout` chain every 3 s while `processing`, keeps last progress with a "connection problem" message, clears on unmount), progress bar and counts, `rejected_files` with catalog text, "continue" (`POST .../resume`, disabled until answered, `IMPORT_IN_PROGRESS` message and polling continues), open a `ready_for_review` page, empty state with the upload button, import id kept for the session only
    - Namespace strings in `src/i18n/ns/reports.ts`
    - Component tests with fake timers: no request before "start", invalid year blocks the request, files kept after errors, polling stops on completion and on unmount, failed poll keeps progress, resume flow
    - _Requirements: 15.1, 15.2, 15.3, 15.4, 15.5, 15.6, 15.7, 15.8, 15.9, 15.10, 15.11, 15.18, 15.19_

  - [x] 12.2 Build the audit report view
    - `AuditReportView`: `GET /pages/{id}/audit-report` with totals status (icon and text), written/computed/difference in Rupee_Display, `suspicious_gaps`, `duplicate_lines` with occurrences linking to `/pages/{page_id}` with `scrollToRowId` state; `REPORT_NOT_AVAILABLE` shows its message and no figures; null values shown through `fmtNullable` as "not available"; "refresh reports" sends `POST /imports/{id}/audit-reports` with the optional ISO `reference_date`, failure keeps the old reports
    - Component tests: null shown as "not available" and never zero, empty lists handled, not-available state, refresh success replaces, refresh failure keeps, occurrence opens the review on the row
    - _Requirements: 15.12, 15.13, 15.14, 15.15, 15.16, 15.17_

- [x] 13. Privacy and not-found screens
  - [x] 13.1 Build the privacy page and finish the not-found screens
    - Replace `PrivacyPage` stub: exactly four items leaving the phone (Ledger server, page photo to the vision model, the WhatsApp link the shopkeeper opens, the browser speech service for voice) and a Demo Mode sends-nothing line, in three Languages, right-to-left for Urdu; replace `NotFoundPage` stub with a button to `/`
    - Namespace strings in `src/i18n/ns/privacy.ts`
    - Component tests: four list items in each Language, `dir` rtl for Urdu, not-found button navigates to `/`
    - _Requirements: 16.12, 16.13, 16.14, 17.2_

- [x] 14. Checkpoint - All screens
  - Ensure all tests pass, ask the user if questions arise.

- [ ] 15. Demo Mode
  - [x] 15.1 Write the Fixture_Recorder script with live and sample-data modes
    - `frontend/scripts/record-demo-fixture.py`, run from the repository root with `backend/.venv/bin/python frontend/scripts/record-demo-fixture.py --photo test_data/page3_english.png --yes-fictional`
    - Isolation: set `DATABASE_URL`, `PAGE_IMAGE_DIR`, `CORRECTIONS_DIR` to a fresh temp directory before importing `app`; use `fastapi.testclient.TestClient(app)`; never touch the real database
    - Mode 1, live: read `GEMINI_API_KEY` from the environment only (never written to any file, header or log); drive the real endpoints as in the design (`POST /pages`, rows, customer-matches, crops, customers, reminder settings with the placeholder phone `0000000000`, entries, balances, summary, reminder candidates, draft, proof, approve, and deliberate error calls whose real bodies go into `errors`). Treat `READER_BUSY`, `READER_RATE_LIMITED`, `READER_TIMEOUT`, `READER_MODEL_UNAVAILABLE`, `READER_UNREACHABLE`, `READER_NOT_CONFIGURED` and a missing key as "live failed"
    - Mode 2, fallback: when live fails, run the same real Backend in-process with the existing `ghost_reader.readers.fake.FakeReader` and `FakeReaderFactory` from `backend/tests/helpers` (put `backend/` on `sys.path`; override `get_reader_factory` / `get_gateway` and `get_sleeper` as `backend/tests/conftest.py` does) on `test_data/page3_english.png`. Do not create a new reader. Choose only among states that already exist in the repository (recorded outputs in `test_data/day1_results*.json` for `page3_english`, scenario builders in `backend/tests/helpers`), and never hand-write a value. If no available state yields at least one `low` field, one `unclear` field and one `unresolved` customer link, exit non-zero with a message that names what was tried and what is missing
    - Metadata written to the fixture: `source` (`live_gemini` or `sample_data`), `source_label` ("sample data" for the fallback, "live Gemini read" for live), `recorded_on` (ISO date), `reader_model`, and `reference_date`. A fallback is never labelled live
    - Check the Requirement 20.18 content and that every `*_paisa` is a safe integer before writing; write `frontend/src/demo/fixtures/demo-fixture.json` and assets under `frontend/src/demo/assets/` (page photo, line crops, proof image); print which source was used and what the fallback did
    - Write a pytest-free self-check in the script (`--dry-check` option that validates an existing fixture file) and a Vitest test that spawns `--help` with `backend/.venv` and asserts exit code 0
    - _Requirements: 20.15, 20.16, 20.17, 20.18, 20.19, 20.21_

  - [x] 15.2 Run the Fixture_Recorder and record the source used
    - From the repository root, run the recorder as in 15.1 and accept whichever source results (live Gemini or sample data); do not retry with invented data
    - Run `npm run check:contract` and fix nothing by hand in the fixture; if the recorder fails loudly, report its message to the user instead of editing values
    - Fill in the "Fixture source used" line in the Notes section of this file: source, source label, recording date, reader model, and what the fallback did if it ran
    - _Requirements: 20.15, 20.17, 20.18_

  - [x] 15.3 Implement fixture validation and the fixture-validity test
    - `src/demo/validateFixture.ts`: parse every response with the live zod schemas, check every `*_paisa` is a safe integer, check the Requirement 20.18 content, check every referenced asset exists (Vite glob import), check no API key pattern, and check metadata honesty
    - Fixture-validity test (REQUIRED): all of the above, plus: `source` is `live_gemini` or `sample_data`; when `source` is `sample_data` then `source_label` is "sample data" and no field anywhere (labels, notes, metadata) claims a live read; `recorded_on` is an ISO date; the sample photo is the fictional-names sample; the phone is `0000000000`
    - Negative tests: a copy of the fixture with `source` `sample_data` and a live label fails validation; a float `amount_paisa` fails
    - _Requirements: 20.15, 20.17, 20.18, 20.19, 20.21, 20.23, 20.24_

  - [x] 15.4 Implement the Demo_Store and integer FIFO balances
    - `src/demo/demoFifo.ts` (mirror of `backend/app/services/balance.py`: udhaar sorted by date, amount descending, notes, source; integer addition only; days overdue from `reference_date`), `src/demo/demoStore.ts` (reducer for patch, confirm, reject, restore, link, create, confirm-all, draft, edit, discard, approve, reset; in-memory only; reset returns a deep copy of the fixture state)
    - [x] 15.4.1 Write property test for demo balances using integer FIFO addition
      - **Property 32: Demo balances use integer FIFO addition**
      - **Validates: Requirements 20.20**
    - [x] 15.4.2 Write property test that store reset restores the recorded state
      - **Property 33: Demo store reset restores the recorded state**
      - **Validates: Requirements 20.10**
    - _Requirements: 20.9, 20.10, 20.20_

  - [x] 15.5 Implement the Demo_Adapter transport
    - `src/demo/demoTransport.ts`: route table over the Demo_Store returning Backend-shaped `Response` objects and Backend-shaped errors (`ROW_ALREADY_CONFIRMED`, `ROW_INCOMPLETE` with `missing_fields`, `REMINDER_NOT_DRAFT`, ...) copied from the fixture's recorded `errors`; image paths resolve to bundled assets; edits validated like the Backend (integer paisa, entry type, ISO date)
    - Unit tests: every endpoint the screens use is handled, unhandled routes throw, no network call is made
    - [x] 15.5.1 Write property test that demo responses keep the live shapes
      - **Property 34: Demo responses keep the live shapes**
      - **Validates: Requirements 20.5, 20.20**
    - _Requirements: 20.5, 20.6, 20.9, 20.20_

  - [x] 15.6 Wire Demo Mode into the app
    - Complete `DemoProvider` (`on`, `build`, store in a ref, `enter` runs `validateFixture`, `exit` drops the store), register the demo transport via `setTransportProvider`, "Try with sample page" button on the capture screen (always visible, 48 px, navigates to the sample page with `{playInk: true}` within 1000 ms), `DemoBadge` on every screen without a close control, "Demo" title prefix, "recorded sample" line on Review, Customers, Reminders and Ask, "Exit demo" button (replaced by the demo-build text when `VITE_DEMO_MODE=true`), `DemoShareDialog` (share text, proof image, "Demo: nothing was sent"; no `window.open`, no `navigator.share`)
    - Provenance wording: when the fixture `source` is `sample_data` the Demo_Badge and the recorded-sample line say "sample data" (three Languages) and never mention a live read; only a `live_gemini` fixture may say "recorded from a live read"
    - Invalid fixture: show the "sample could not be loaded" Error_Screen, keep Demo Mode off and the capture buttons usable
    - Component tests (REQUIRED): sample button visible with and without `VITE_DEMO_MODE`; Demo_Badge on each of the six screens in each of the three Languages with no close control; "Exit demo" turns Demo Mode off, empties the store and returns to `/`; confirm, edit and reminder approve send 0 `fetch` calls and leave `localStorage` unchanged; "send on WhatsApp" opens the dialog, opens no `wa.me` link and calls no `navigator.share`; Ink_Lift plays on the sample page and is skipped under Reduced_Motion; `VITE_DEMO_MODE` values other than `true` start with Demo Mode off; a `sample_data` fixture shows "sample data" wording; invalid fixture path
    - _Requirements: 20.1, 20.2, 20.3, 20.4, 20.5, 20.6, 20.7, 20.8, 20.9, 20.10, 20.11, 20.12, 20.13, 20.14, 20.20, 20.21, 20.22, 20.23, 20.24, 20.25, 16.14_

  - [x] 15.7 Make the Fixture_Recorder live-read timeout honour READER_TIMEOUT_SECONDS
    - In `frontend/scripts/record-demo-fixture.py` (recorder only, no Backend change): read `READER_TIMEOUT_SECONDS`; unset or blank gives 90 seconds; a set value that is not a finite number > 0 stops the run with a `RecorderError` naming the variable (the Backend would otherwise silently use its 60 s default)
    - Live mode only: set the chosen value in the recorder process environment before the sandbox starts, so `backend/app/config.py` (read per request) passes it to `GeminiReader(timeout_s=...)`
    - Print `live timeout: <N>s (from READER_TIMEOUT_SECONDS or the default)` next to the existing live-model line; mention the variable and its 90 s default in the module docstring and `--help`
    - Tests (no Gemini call): unset, blank, valid and invalid values; the `--help` Vitest test still passes
    - _Requirements: 20.15, 20.16_

  - [x] 15.8 Find and fix "the earlier-history page produced no confirmed entry" with real Gemini output
    - Symptom: with `READER_TIMEOUT_SECONDS=120` the live read of `test_data/page3_english.png` succeeds, then `record()` stops with "the earlier-history page produced no confirmed entry" after `POST /pages/{id}/confirm-all`
    - Find the root cause from the Backend rules (`backend/app/services/row_rules.py`: confirm-all skips rows with ROW_INCOMPLETE, CUSTOMER_UNRESOLVED, UNCLEAR_FIELD, or LOW_CONFIDENCE when amount, type or date is not `high`); a live read can give `medium`/`low` confidence or unclear fields that the recorded sample outputs never had
    - Fix the recorder so it works with real Gemini output through the real endpoints only, never inventing or editing a value: e.g. confirm each complete history row with `POST /pages/{id}/rows/{row_id}/confirm` (the per-row confirm a shopkeeper does after review) instead of relying on confirm-all eligibility; rows that are incomplete or unclear stay unconfirmed
    - When a step fails, the error names the step and gives details without any secret or customer value beyond what the fixture already holds: for the history page, per row the line number, `missing_fields`, unclear field names, confidences, link status and the confirm-all skip reason or confirm error code
    - Test (REQUIRED, no Gemini call, runs in an existing suite such as `backend/tests` with `backend/.venv`): drive the recorder's `record()` against the in-process Backend with the existing `FakeReaderFactory` and a reader output shaped like a real live read (e.g. `medium` confidence on amount/type/date, one unclear field, all built with the existing `backend/tests/helpers` builders) and assert the history page now gives confirmed entries; also assert that a page with no confirmable row fails with a message naming the step and the per-row reasons
    - _Requirements: 20.15, 20.17, 20.18_
  - [-] 15.9 Re-record the Demo_Fixture with a live read after the entry-type word mapping
    - Depends on ghost-reader task 16.1
    - From the repository root, load the operator's environment from `.env` without printing it (`set -a; . ./.env; set +a`), set `READER_TIMEOUT_SECONDS=120` if it is not already set, and run `backend/.venv/bin/python frontend/scripts/record-demo-fixture.py --photo test_data/page3_english.png --yes-fictional`; never print, log or copy the key
    - Accept whichever result the recorder gives. If it fails loudly, report its full message (step and per-row reasons) to the user and do not edit any value or the fixture by hand
    - If it writes a fixture: run `npm run check:contract`, then the full frontend suite and `tsc`. Where frontend tests hard-code values from the old fixture (customer names, balances, dates, row counts, missing fields), change them to read the values from the fixture. Do not change the fixture to fit the tests
    - Update the "Fixture source used" line in the Notes section of this file: source, label, recording date, reader model
    - Outcome: re-record stopped (no 'unclear' field); the committed live_gemini fixture (gemini-3.8-flash, 2026-11-11) was kept by the operator's decision
    - _Requirements: 20.15, 20.17, 20.18_

- [x] 16. Checkpoint - Demo Mode
  - Ensure all tests pass, ask the user if questions arise.

- [x] 17. Cross-cutting tests
  - [x] 17.1 Write the source guard tests
    - `tests/guards/sourceScan.test.ts` scanning `frontend/src` as text: `fetch(`, `XMLHttpRequest`, `sendBeacon`, `WebSocket` only in `src/api/fetchTransport.ts`; `localStorage`, `sessionStorage`, `indexedDB`, `caches`, `serviceWorker` only in `src/state/storage.ts`, and that file touches only the three keys; no `console.`; no `http://` or `https://` literal except the default API URL in `src/config/env.ts` and the `https://wa.me` prefix constant; no analytics or telemetry package names in `package.json`; every dependency version in `package.json` is exact (no `^`, `~`, `*`, `latest`); no key-like strings (`AIza`, `sk-`, `GEMINI_API_KEY`) in `src/`, fixtures or `.env.example`; every `createObjectURL` is paired with a `revokeObjectURL` in the same module
    - _Requirements: 1.8, 16.1, 16.2, 16.3, 16.4, 16.5, 16.6, 16.7, 16.8, 20.11_

  - [x] 17.2 Write the accessibility checks
    - `tests/a11y/screens.axe.test.tsx` with `vitest-axe`: the six screens (Camera/Upload, Page Review, Customers, Reminders, Question Box, Reports) in each of the three Languages (18 checks) against the Mock_Backend transport, zero violations of impact `serious` or `critical`; fix any violation found in the screens
    - _Requirements: 5.6, 5.7, 5.8, 5.10, 5.11, 18.8_

- [x] 18. Mock server, Playwright and Lighthouse
  - [x] 18.1 Build the Mock_Backend HTTP server
    - `tests/mock-backend/server.ts` run with `tsx` on port 8787: Node `http` server using the same `handle` and `MockState`, JSON and multipart parsing for `file`, `year`, `page_number`, `files`, CORS (`Access-Control-Allow-Origin: http://localhost:3000`, methods, `Allow-Headers: Content-Type`, `Expose-Headers: Content-Disposition, Content-Type`), PNG routes for image, crop and proof, `Retry-After` is not exposed (F3)
    - Unit test starting the server on an ephemeral port: a GET, a multipart POST, the CORS preflight, and shutdown leaves no listener
    - _Requirements: 18.9, 18.11, 18.13, 19.1_

  - [x] 18.2 Write the e2e runner and the single Playwright happy-path test
    - `frontend/scripts/e2e.mjs`: check port 3000 is free first (if in use, print an error naming port 3000 and exit non-zero without running Playwright), run `vite build` with `VITE_API_URL=http://localhost:8787` and `VITE_DEMO_MODE=false`, start the Mock_Backend and `vite preview --port 3000 --strictPort`, wait for both, run `playwright test`, and in `finally` and on `SIGINT`/`SIGTERM`/`exit` kill both children (process group) and verify nothing listens on port 3000 afterward; exit with Playwright's code. Install the Playwright Chromium browser if missing
    - `playwright.config.ts` and `e2e/happy-path.spec.ts` with exactly one test: open the app; choose Urdu and check `dir="rtl"`; pick a ledger photo and press "read this page"; Page_Cards visible and operable within 2500 ms after the response; see a Lantern_Glow field; acknowledge it; confirm one row; confirm all clearly read rows through the confirmation step; open Customers and see the balance in Rupee_Display; write a reminder draft, edit it, approve it; see the approved screen with "send on WhatsApp"; ask a text question and see the answer card; repeat the upload step in a second context with `reducedMotion: "reduce"` and assert the Page_Cards are visible within 100 ms after the response
    - Request-host guard: record every request URL and fail with the offending URL for any host other than the Frontend origin and the Mock_Backend origin
    - Run `npm run test:e2e` and confirm it passes; start it again with port 3000 occupied by a dummy listener and confirm the non-zero exit and message; confirm no listener remains after both runs
    - _Requirements: 18.9, 18.10, 18.11, 18.12, 18.13, 18.14, 18.15, 18.17_

  - [x] 18.3 Write the Lighthouse script
    - `frontend/scripts/lighthouse.mjs`: build with the Mock_Backend URL, start the mock server and `vite preview` on 3000, poll readiness for up to 30 s, launch Chrome with `chrome-launcher` (`--lang=ur-PK` for Urdu runs, `--lang=en-US` for English runs; use the Playwright Chromium path if no system Chrome), run Lighthouse with `onlyCategories: ["accessibility"]`, mobile profile (`screenEmulation` 360 by 640, Android user agent) and a 120 s limit per run on 7 routes (`/`, the fixture page route, `/customers`, `/reminders`, `/ask`, `/reports`, `/privacy`) times 2 Languages (14 runs)
    - Print one line per run `screen | language | score` and the Markdown rows for the README; after all runs, print failed audit names for scores below 90 and exit non-zero; on a build failure, a mock server silent for 30 s, or a run over 120 s, stop the child processes, print which step failed and exit non-zero without printing any score as a pass; make no network request except to the Mock_Backend and the Frontend origin
    - Unit tests for the pure parts (route/language matrix has 14 entries, score formatting, failure aggregation)
    - _Requirements: 19.1, 19.2, 19.3, 19.4, 19.5_

  - [x] 18.4 Run Lighthouse and fix accessibility findings until all 14 runs score 90 or higher
    - Run `npm run lighthouse` in `frontend/`; for every score below 90 fix the failing audits in the affected screens and run again until the script exits 0 with all 14 scores at 90 or higher
    - Record the 14 scores and the run date (ISO 8601) in the Notes section of this file for use by task 19.1
    - Re-run `npm test` and `npm run build` after the fixes
    - _Requirements: 5.14, 19.1, 19.3, 19.7_

- [x] 19. Documentation
  - [x] 19.1 Write the README with the measured Lighthouse scores
    - Rewrite `frontend/README.md`: what the Frontend is; the Next.js-to-Vite deviation (Requirement 1.7); requirements (Node, backend venv); run, build, test, `test:e2e`, `lighthouse`, `check:contract` commands; `VITE_API_URL` and `VITE_DEMO_MODE` (documented Demo Mode, "Try with sample page", the `sample_data` vs `live_gemini` fixture labels, how to re-record with `backend/.venv/bin/python frontend/scripts/record-demo-fixture.py ...` and its fallback behaviour); Content-Security-Policy example whose `connect-src` lists only the API base URL; SPA fallback note for static hosts (serve `index.html` for unknown paths; Vercel `rewrites` example); CORS note (Backend allows `http://localhost:3000` and header `Content-Type` only); font attribution (keep the section from 1.3); privacy summary
    - Add the "Lighthouse accessibility scores" table with the 14 measured scores from the Notes section of this file and the measurement date in `YYYY-MM-DD`
    - Add a test that README contains the deviation note, a CSP example with `connect-src`, the SPA fallback note, and 14 score rows with an ISO date
    - Run `npm run build`, `npm test`, `npm run test:e2e`, `npm run lighthouse` one last time and confirm all exit 0
    - _Requirements: 1.7, 1.14, 16.3, 19.6, 20.15_

- [x] 20. Final checkpoint - Everything green
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Delivery_Rule: no test task is optional. Do not skip any sub-task named "Write ... test" or any "Component tests" bullet.
- Fixture source used: source `live_gemini`, source label "live Gemini read", recorded on 2026-11-11, reader model `gemini-3.8-flash`; no fallback ran. A re-record with `gemini-3.5-flash-lite` (after the entry-type word mapping, ghost-reader task 16.1) read the page but gave no unclear field, so the recorder wrote nothing and this fixture was kept (task 15.9).
- Lighthouse scores and date: measured on 2026-11-11 with `npm run lighthouse` (accessibility only, mobile 360x640, Mock_Backend on 8787, preview on 3000); the script exited 0 and no fixes were needed. Copied into the README by task 19.1.

  | Screen | Language | Score |
  | --- | --- | --- |
  | Scan | Urdu | 100 |
  | Page Review | Urdu | 100 |
  | Customers | Urdu | 100 |
  | Reminders | Urdu | 100 |
  | Ask | Urdu | 100 |
  | Reports | Urdu | 100 |
  | Privacy | Urdu | 100 |
  | Scan | English | 100 |
  | Page Review | English | 100 |
  | Customers | English | 100 |
  | Reminders | English | 100 |
  | Ask | English | 100 |
  | Reports | English | 100 |
  | Privacy | English | 100 |
- Requirement 20.15 and the design Fixture_Recorder section carry an amendment: when the live Gemini read fails, the recorder uses a real in-process Backend run with the existing fake reader and labels the fixture `sample_data` / "sample data". A `sample_data` fixture is never labelled live.
- Spec deviations carried by this plan: F1 (bare-array endpoints use a client-side window), F3 (`retry_after_seconds` read from the body because `Retry-After` is not exposed by CORS), F9 (reminder counter counts code points), and the share prefetch (proof Blob fetched on mount so `navigator.share` stays inside the tap).
- Each property test file is named `tests/property/pNN-<name>.test.ts` and tagged `// Feature: haunted-ui, Property N: <title>` with at least 100 runs.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1"] },
    { "id": 1, "tasks": ["1.2", "1.3", "2.1", "2.2", "15.1"] },
    { "id": 2, "tasks": ["2.3", "2.5", "4.1", "4.4", "4.7", "4.8", "15.2"] },
    { "id": 3, "tasks": ["2.4", "2.6", "4.2", "4.3", "4.5", "4.6", "15.3", "15.4", "18.1"] },
    { "id": 4, "tasks": ["6.1", "6.2", "15.5"] },
    { "id": 5, "tasks": ["6.3", "6.4"] },
    { "id": 6, "tasks": ["7.1", "8.1", "9.1", "10.1", "11.1", "12.1", "13.1"] },
    { "id": 7, "tasks": ["7.2", "8.2", "8.4", "9.2", "10.2", "11.2", "12.2"] },
    { "id": 8, "tasks": ["8.3", "10.3"] },
    { "id": 9, "tasks": ["8.5"] },
    { "id": 10, "tasks": ["15.6"] },
    { "id": 11, "tasks": ["17.1", "17.2"] },
    { "id": 12, "tasks": ["18.2", "18.3"] },
    { "id": 13, "tasks": ["18.4"] },
    { "id": 14, "tasks": ["19.1"] }
  ]
}
```
