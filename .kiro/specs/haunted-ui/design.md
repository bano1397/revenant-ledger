# Design Document: haunted-ui

## Overview

haunted-ui is the mobile-first web Frontend of Revenant Ledger. It is a React + Vite + TypeScript + Tailwind CSS single-page application in a new top-level `frontend/` folder. It talks only to the existing FastAPI Backend (ledger-core, ghost-reader, page-review, reminders-and-voice) and adds no Backend endpoint.

Six screens carry the product: Camera/Upload, Page Review, Customers & Balances, Reminders, Question Box and Old-Register Audit Report. A privacy page, a not-found page and a Demo Mode complete the app.

### Design goals

1. Nothing is saved silently. Every state-changing request starts from a tap on a button that names the action.
2. Never invent a value. The UI renders what the Backend returned; unclear fields show "unclear", never a guess.
3. Money is an integer number of paisa everywhere in data; rupees exist only as display text.
4. Urdu first. Three Languages (`ur`, `roman`, `en`), right-to-left layout for Urdu, local fonts only.
5. One code path for live and demo data. Demo Mode swaps the transport under the API_Client; screens do not know the difference.
6. Spooky decoration (Ink_Lift_Animation, Lantern_Glow) only ever adds information and is replaced by static equivalents under Reduced_Motion.

### Findings from reading the real Backend

These facts come from `backend/app/main.py`, `routers/*.py`, `schemas/*.py`, `services/messages.py`, `services/balance.py`, `dependencies.py` and `reminders/share.py`. Where a finding differs from an assumption in requirements.md, the design decision is stated.

| # | Finding | Design consequence |
|---|---------|--------------------|
| F1 | `GET /customers`, `GET /entries` and `GET /balances` return a bare JSON array, not `Paginated`. They accept no `limit` or `offset`. | Requirements 2.11 and 12.14 assume `Paginated` for every list. The API_Client has two list helpers: `getPage` for the endpoints that really return `Paginated` (`/pages`, `/pages/{id}/rows`, `/reminders/candidates`, `/reminders`) and `getArray` for the bare-array endpoints. "Show more" on Customers and entries is a client-side window over the loaded array (`windowItems`, 50 per step). `total` equals `items.length`. No `limit`/`offset` is sent to bare-array endpoints. |
| F2 | `crop_url` is a path (`/pages/{page_id}/rows/{row_id}/crop`). `share.proof_url` is a path (`/reminders/{id}/proof`). | `resolveApiUrl(path)` prepends the API_Base_URL. In Demo Mode the same paths resolve to bundled assets. |
| F3 | CORS `allow_headers=["Content-Type"]` and `expose_headers=["Content-Disposition","Content-Type"]`. `Retry-After` is not exposed. | A browser cannot read `Retry-After` cross-origin. The body field `retry_after_seconds` is the reliable source; the header is read best effort (Requirement 2.6). The Frontend sends no custom request header. |
| F4 | `POST /pages` stores the photo and reads it in one request. A read failure after storing returns an error body with `page_id`. | The capture screen keeps `page_id` from the error and retries with `POST /pages/{id}/read`, never re-uploading (Requirement 8.8). |
| F5 | `POST /pages/{id}/rows/{row_id}/customer` answers 200 for `link` and 201 for `create_new`. | The client accepts any 2xx. |
| F6 | `FieldState` is `{current, ai, confidence, unclear, edited, raw_text}`. `bbox` is four floats. The Backend's full-page fallback is exactly `(0.0, 0.0, 1.0, 1.0)`. | `isFullPageBox` tests that exact tuple. `Notice` is `{code, message, message_ur}`. |
| F7 | Pagination accepts `limit` 1..200 (default 50) and `offset` >= 0, as raw digit strings; anything else is `INVALID_PAGINATION` (422). | `buildQuery` only emits non-negative whole numbers; rows are loaded with `limit=200`. |
| F8 | `ShareObject.proof_content_type` is only `"image/png"` or null. A draft already has `proof_url` and `proof_filename`; `share_link` and `share_text` are null until approved. | The draft screen shows the proof from `proof_url`; the approved screen reads the `share` object. |
| F9 | The Backend reminder text limit is 1000 characters measured with Python `len` (code points). | The counter counts code points (`[...text].length`), not UTF-16 units (Requirement 13.9). |
| F10 | Balance order is `days_overdue` descending, then name, then id. FIFO decides `oldest_unpaid_date` (`services/balance.py`). | The Frontend never re-sorts. The Demo_Adapter mirrors the FIFO rule with integer arithmetic only. |
| F11 | `GET /entries` has no month filter and orders by `entry_date`, `created_at`, `id`. `GET /summary` takes `year`, `month`, `customer_id` as strings. | The customer detail lists entries as returned and gets month totals only from `/summary`. |
| F12 | Backend error codes in `ErrorCode` match Requirement 3.1, 3.3 exactly. Unstructured errors use `HTTPStatus` names (`NOT_FOUND`, `METHOD_NOT_ALLOWED`, ...). Validation errors map to `MISSING_REQUIRED_FIELD`, `FLOAT_MONEY_VALUE`, `INVALID_AMOUNT`, `INVALID_DATE_FORMAT`, `INVALID_MONTH_FORMAT`, `VALIDATION_ERROR`. | The Error_Catalog is keyed by those strings; a unit test reads `backend/app/services/messages.py` (text scan, no Python needed) to prove no `ErrorCode` is missing. |

### Research notes and decisions

- **Router:** `react-router-dom` (data-less `BrowserRouter`) gives the nine client routes of Requirement 17.1, and `useBlocker` implements the unsaved-edit prompt (Requirement 17.9). Vite's dev and preview servers already fall back to `index.html` for unknown paths, so direct opens and reloads work (Requirements 1.9, 1.10). A static host needs the same SPA fallback; the README documents it.
- **State:** plain React state, reducers and context. No server-state cache library, because Requirement 17.10 forbids caches that outlive the page and every screen re-requests on open.
- **Runtime validation:** `zod` schemas are the single source of the response types (`z.infer`). The API_Client validates every 2xx JSON body, the Mock_Backend fixtures and the Demo_Fixture with the same schemas (Requirements 2.10, 18.11, 20.23).
- **Icons:** `lucide-react`, bundled and tree-shaken, so no icon is fetched from a third party.
- **Tests:** Vitest + React Testing Library + jsdom, `fast-check`, `vitest-axe`, Playwright, `lighthouse` + `chrome-launcher`, `tsx` to run TypeScript scripts. Versions are pinned exactly in `package.json` when the tasks phase installs them.
- **Deviation from the workspace `tech` rule:** React + Vite replaces Next.js on the user's explicit choice (recorded in the requirements Introduction and in `frontend/README.md`).

## Architecture

### Layers

```mermaid
flowchart TD
  subgraph UI["Screens and components"]
    CAP[Capture]
    REV[Page Review]
    CUS[Customers]
    REM[Reminders]
    ASK[Question Box]
    REP[Reports]
    PRI[Privacy / NotFound]
  end
  subgraph STATE["State and hooks"]
    LANG[LanguageProvider]
    DEMO[DemoProvider]
    NET[OnlineProvider]
    NOTE[NoticeProvider]
    HOOKS[useRequest / useSingleFlight / useAckStore]
  end
  subgraph CORE["Pure logic (no React, no DOM)"]
    MONEY[money.ts]
    DATES[dates.ts + digits.ts]
    INK[inkPlan.ts]
    LANT[lantern.ts]
    CAT[errorCatalog.ts + errorActions.ts]
    BUILD[request builders + validators]
    SHARE[shareDecision.ts]
  end
  subgraph API["API seam"]
    CLIENT[ApiClient]
    ZOD[zod schemas]
    TR{{Transport}}
  end
  FETCH[fetchTransport]
  DT[demoTransport]
  BE[(FastAPI Backend)]
  FIX[(Demo_Fixture + Demo_Store)]
  UI --> STATE --> CORE
  UI --> CLIENT
  CLIENT --> ZOD
  CLIENT --> TR
  TR -->|Demo off| FETCH --> BE
  TR -->|Demo on| DT --> FIX
```

Rules that keep the layers honest, each enforced by a guard test (see Testing Strategy):

- `fetch(` appears only in `src/api/fetchTransport.ts`. Nothing else in `src/` calls `fetch`, `XMLHttpRequest`, `sendBeacon` or `WebSocket`.
- `localStorage`, `sessionStorage`, `indexedDB`, `caches` and `serviceWorker` appear only in `src/state/storage.ts`, and that file touches only three keys.
- `console.` never appears in `src/` (Requirement 16.7).
- No `http://` or `https://` literal in `src/` except `https://wa.me` in a comment-free constant used for the Demo_Adapter's `share_link` prefix and the default `http://localhost:8000` in `src/config/env.ts`.

### The Transport seam (API_Client and Demo_Adapter)

`Transport` has the same signature as `fetch`:

```ts
// src/api/transport.ts
export type Transport = (url: string, init: RequestInit) => Promise<Response>;
```

- `fetchTransport` calls `globalThis.fetch` with an `AbortSignal` for the timeout.
- `demoTransport` (Demo_Adapter) parses the URL and method, runs a route table over the Demo_Store, and returns a standard `Response` (JSON body or an image `Blob`). It returns Backend-shaped error bodies with `new Response(JSON.stringify({error_code, message, message_ur}), {status})`.
- The Mock_Backend (tests) is a third transport with the same shape, so the API_Client's error handling is exercised identically in all three modes.

Because the transport returns a real `Response`, the API_Client's one parsing and error-normalising path serves live, demo and test traffic (Requirement 20.5).

`ApiClient` receives a `getTransport()` function, not a transport. `DemoProvider` flips an in-memory flag and `getTransport()` returns `demoTransport` or `fetchTransport` on the next call. Turning Demo Mode on or off therefore needs no re-render of the client and cannot leak a live request into demo mode.

Images are not fetched through the client. `<img src>` uses `resolveImageUrl(path)`:

- live: `API_Base_URL + path` (a plain GET, no custom header, no CORS preflight);
- demo: the bundled asset URL for that path (the page photo, a line crop by `row_id`, the proof image). These are same-origin static files from the app bundle, not requests to the Backend or another host.

### Request lifecycle

```mermaid
sequenceDiagram
  participant S as Screen
  participant C as ApiClient
  participant T as Transport
  participant Z as zod
  S->>C: call(endpoint, input)
  C->>C: validate input (paisa safe int, paging ints)
  C->>T: url, init (JSON or FormData, Content-Type only)
  alt no response / timeout / abort
    T-->>C: reject
    C-->>S: throw ApiError(NETWORK_ERROR)
  else non-2xx
    T-->>C: Response
    C->>C: normalise body -> ApiError (pass-through fields, retry_after)
    C-->>S: throw ApiError
  else 2xx
    T-->>C: Response
    C->>Z: parse(schema)
    alt parse fails
      C-->>S: throw ApiError(HTTP_ERROR, http_status)
    else ok
      C-->>S: typed value
    end
  end
```

The client never retries (Requirement 2.12) and never sets a cookie, token or custom header (Requirements 1.8, 2.13).

### Routing

```
/                    Capture (Camera/Upload)
/pages/:pageId       Page Review
/customers           Customers & Balances
/customers/:customerId  Customer detail (balance, entries, history, summary, reminder settings)
/reminders           Candidates, history
/reminders/:reminderId  Draft or approved reminder
/ask                 Question Box
/reports             Old-Register import and Audit Report
/privacy             Privacy page
*                    NotFound
```

`matchRoute(path)` in `src/routes.ts` is a pure function used by the router table and by a property test: every path resolves to exactly one of the nine known routes or to `notFound`. A route with an id parameter whose record the Backend reports missing (`PAGE_NOT_FOUND`, `CUSTOMER_NOT_FOUND`, `REMINDER_NOT_FOUND`) renders `RecordNotFound` with a button to the parent list (`/` for Page Review).

The bottom navigation (mobile, width <= 767 px) shows Scan `/`, Customers `/customers`, Reminders `/reminders`, Ask `/ask`, Reports `/reports`, mirrored in Urdu, with `aria-current="page"` on the current item.

### Folder layout

```
frontend/
  index.html                  lang/dir set by LanguageProvider at runtime
  package.json                scripts: dev build preview test test:e2e lighthouse
  vite.config.ts              server.port 3000, strictPort true; preview.port 3000, strictPort true
  vitest.config.ts            jsdom, setup file, single run
  playwright.config.ts        one project, one spec
  tailwind.config.ts  postcss.config.js  tsconfig*.json
  .env.example                VITE_API_URL=  VITE_DEMO_MODE=false
  README.md                   Vite deviation, run/test/build, Demo Mode, CSP example, SPA fallback, Lighthouse table
  public/
    fonts/NotoNastaliqUrdu-Variable.woff2     self-hosted, font-display: swap
    textures/paper.webp                       <= 100 KB, or CSS-only
  scripts/
    e2e.mjs                   port-3000 check, build, start mock + preview, run Playwright, always clean up
    lighthouse.mjs            14 runs, mobile profile, Mock_Backend only
    record-demo-fixture.py    Fixture_Recorder (repo root, backend/.venv)
    check-fixture-contract.py validates fixtures against the real pydantic models (repo root, backend/.venv)
  src/
    main.tsx  App.tsx  routes.ts
    config/env.ts             apiBaseUrl(), isDemoBuild()
    api/
      schemas.ts              zod schemas = response types
      errors.ts               ApiError, normaliseErrorBody, retryAfterFrom
      transport.ts            Transport type
      fetchTransport.ts       the only fetch( in src/
      client.ts               createApiClient({getTransport, baseUrl})
      paging.ts               loadAll, buildQuery, windowItems
      endpoints/              pages.ts imports.ts customers.ts balances.ts entries.ts reminders.ts queries.ts summary.ts audit.ts
      urls.ts                 resolveApiUrl, resolveImageUrl
    demo/
      fixtures/demo-fixture.json
      assets/                 sample page photo, line crops, proof image
      validateFixture.ts      zod + content checks (Requirement 20.18 unresolved link, 20.23)
      demoStore.ts            reducer + selectors, in-memory only
      demoFifo.ts             integer FIFO balance (mirror of services/balance.py)
      demoTransport.ts        route table -> Response
    i18n/
      keys.ts  en.ts  ur.ts  roman.ts  index.ts  template.ts
      errorCatalog.ts  errorActions.ts
    lib/
      money.ts  amountInput.ts  dates.ts  digits.ts  text.ts
      validators.ts           year, page number, file, name, message, query
      requestBuilders.ts      row patch, customer action, confirm-all, draft, query
      lantern.ts  inkPlan.ts  fieldDisplay.ts  shareDecision.ts
      speechText.ts  filterWindow.ts  singleFlight.ts
    state/
      storage.ts              the only module that touches web storage (3 keys)
      LanguageProvider.tsx  DemoProvider.tsx  OnlineProvider.tsx  NoticeProvider.tsx
      useRequest.ts  useAckStore.ts  useReducedMotion.ts  useSpeechOutput.ts  useSpeechInput.ts
    components/
      AppShell.tsx  BottomNav.tsx  LanguageSwitch.tsx  DemoBadge.tsx  OfflineBanner.tsx
      ErrorScreen.tsx  Notice.tsx  Button.tsx  Field.tsx  ReadAloudButton.tsx  Skeleton.tsx
      RupeeText.tsx  IsolatedText.tsx  Icon.tsx
    features/
      capture/   CapturePage.tsx  PendingPages.tsx  ReadingState.tsx
      review/    ReviewPage.tsx  PageCard.tsx  FieldEditor.tsx  LanternField.tsx  AckStep.tsx
                 CustomerPanel.tsx  ConfirmAll.tsx  PhotoZoom.tsx  InkLayer.tsx  useInkLift.ts
      customers/ CustomersPage.tsx  CustomerDetail.tsx  BalanceCard.tsx  HistoryView.tsx  MonthSummary.tsx
      reminders/ RemindersPage.tsx  DraftScreen.tsx  ApprovedScreen.tsx  HistoryTab.tsx  shareReminder.ts
      ask/       AskPage.tsx  AnswerCard.tsx  VoiceNotice.tsx
      reports/   ReportsPage.tsx  ImportProgress.tsx  AuditReportView.tsx  useImportPolling.ts
      privacy/   PrivacyPage.tsx
      NotFoundPage.tsx  RecordNotFound.tsx
    styles/ index.css (Tailwind layers, paper texture, glow keyframes, @font-face)
  tests/
    mock-backend/
      fixtures.ts             shared JSON fixtures, validated by api/schemas.ts
      handler.ts              handle({method,path,query,body}) -> {status,headers,json|bytes}
      transport.ts            Transport used by Vitest
      server.ts               Node http server used by Playwright and Lighthouse (tsx)
    unit/  component/  property/  guards/
  e2e/
    happy-path.spec.ts
```

## Components and Interfaces

### Configuration (`config/env.ts`)

```ts
export const DEFAULT_API_URL = "http://localhost:8000";
export function normaliseBaseUrl(raw: string | undefined): string; // blank/whitespace -> default; strip exactly one trailing "/"
export function isDemoBuild(raw: string | undefined): boolean;      // raw === "true" exactly
```

`normaliseBaseUrl("http://x/") === "http://x"` and `normaliseBaseUrl("http://x//") === "http://x/"` (Requirement 1.3). `isDemoBuild` is strict string equality, so `True`, `TRUE`, `1` and `"true "` are false (Requirement 20.4).

### ApiError and error normalisation (`api/errors.ts`)

```ts
export interface ApiError extends Error {
  error_code: string;            // backend code, or NETWORK_ERROR / HTTP_ERROR / VALIDATION_ERROR (client)
  http_status?: number;          // absent for NETWORK_ERROR and client-side VALIDATION_ERROR
  message: string;               // English backend message (shown only in <details>)
  message_ur?: string;
  page_id?: string;
  retry_after_seconds?: number;
  missing_fields?: string[];
  rejected_files?: { position: number; error_code: string; page_id?: string | null }[];
  reminder_id?: string;
  balance_paisa?: number;
}
export function normaliseError(status: number, bodyText: string, retryAfterHeader: string | null): ApiError;
export function networkError(): ApiError;
export function clientValidationError(field: string): ApiError;
export function retryAfterFrom(body: unknown, header: string | null): number | undefined;
```

`normaliseError`:

1. Parse `bodyText` as JSON. If it is an object with string `error_code` and string `message`, copy those and every pass-through field that has the right type (`message_ur`, `page_id`, `retry_after_seconds`, `missing_fields`, `rejected_files`, `reminder_id`, `balance_paisa`).
2. Otherwise `error_code = "HTTP_ERROR"`, `http_status = status`, `message = "HTTP " + status`.
3. `retry_after_seconds` = the body value if it is a non-negative whole number; else the header if it parses as a non-negative whole number of seconds; else undefined (Requirement 2.6).

A 2xx body that fails zod parsing becomes `HTTP_ERROR` with the response `http_status`. This is a drift signal, not a user-facing case; the Error_Catalog's generic text covers it.

### ApiClient (`api/client.ts`)

```ts
export interface ApiClient {
  get<T>(path: string, schema: ZodType<T>, opts?: { query?: Query; timeoutMs?: number; signal?: AbortSignal }): Promise<T>;
  send<T>(method: "POST"|"PATCH"|"PUT", path: string, body: unknown | undefined, schema: ZodType<T>, opts?: ...): Promise<T>;
  upload<T>(path: string, form: FormData, schema: ZodType<T>, opts?: { signal?: AbortSignal }): Promise<T>; // 60 s
  blob(path: string, opts?: { query?: Query; signal?: AbortSignal }): Promise<Blob>;                       // proof share/download
}
```

- Default timeout 30 s; `upload` uses 60 s (Requirements 2.5, 8.15, 15.5). The timeout is an `AbortController` that produces `NETWORK_ERROR`; a caller abort (cancel button) rejects with `AbortError` that the caller handles (Requirement 8.14).
- Before sending, `assertPaisa(body)` walks the body; any key ending in `_paisa` whose value is not a safe integer raises `clientValidationError(key)` with no request (Requirements 2.7, 2.8).
- `Content-Type: application/json` is set for JSON bodies only; for `FormData` no header is set so the browser adds the multipart boundary.
- Endpoint modules are thin typed wrappers, for example `confirmRow(pageId, rowId)`, `patchRow(pageId, rowId, patch)`, `createDraft(body)`. They are the only place URLs are assembled.

`api/paging.ts`:

```ts
export function buildQuery(params: Record<string, string | number | undefined>): string;
// number values must be non-negative safe integers or buildQuery throws; undefined skipped; strings URL-encoded
export async function loadAll<T>(fetchPage: (limit: number, offset: number) => Promise<Paginated<T>>, limit?: number): Promise<{ items: T[]; total: number }>;
// loops offset += limit until items.length >= total; stops on an empty page; throws the page error and exposes partial items via error.partial
export function windowItems<T>(items: readonly T[], shown: number, step?: number): { visible: T[]; hasMore: boolean };
```

### Language, i18n and RTL

```ts
export type Language = "ur" | "roman" | "en";
export type DocLang = "ur" | "ur-Latn" | "en";
export function resolveInitialLanguage(stored: string | null | undefined, browserLang: string | undefined): Language;
// stored in {ur, roman, en} -> stored; else browserLang starts with "ur" -> "ur"; else "en"; never throws
```

`LanguageProvider`:

- keeps the Language in state, writes the `localStorage` key `gk.lang` through `storage.ts` (failures are swallowed: Requirement 4.7), sets `document.documentElement.lang` and `dir` in one effect (`ur` -> `rtl`, others `ltr`), within one render pass (< 200 ms, Requirement 4.2);
- exposes `t(key, params?)`, `formatRupees`, `formatDate`, `formatNumber`, `urduDigits` (the second `localStorage` key `gk.urduDigits`).

Translations: `en.ts` defines the key set with `as const`. `ur.ts` and `roman.ts` are typed `Record<keyof typeof en, string>`, so a missing key is a compile error; a runtime test also checks non-empty values and equal placeholder sets across languages (Requirements 4.8, 18.6). Texts use `{name}` placeholders. Optional clauses use `[[ ... {name} ... ]]` (see Error_Catalog).

Layout: Tailwind logical utilities (`ms-*`, `me-*`, `ps-*`, `pe-*`, `text-start`, `start-0`) are used everywhere, never `ml-*`/`left-*`, so `dir="rtl"` mirrors without extra rules. Directional icons use a `rtl:-scale-x-100` class. The bottom navigation order follows `dir` because it is a flex row.

Font: `@font-face` for Noto Nastaliq Urdu from `/fonts/` (same origin, `font-display: swap`), applied with `:lang(ur)` and `[dir=rtl]` rules, `line-height >= 1.8`. If the file fails, the `font-family` stack continues to `"Noto Naskh Arabic", "Jameel Noori Nastaleeq", serif`, so text stays visible (Requirement 4.11). Values (names, items, messages) are rendered in `<IsolatedText>` which sets `dir="auto"` plus `unicode-bidi: isolate` and never alters the string (Requirements 4.12, 4.13).

Urdu digits: `digits.ts` has `toUrduDigits(s)` mapping `0-9` to `۰-۹` and `fromUrduDigits(s)` the inverse, both on digits only. They are applied at display time in `formatNumber`, `formatRupees` and `formatDate` only when Language is `ur` and the option is on (Requirements 4.14, 4.15).

### Money and date utilities

```ts
// lib/money.ts  (integer arithmetic only; no Number division, no toFixed, no parseFloat)
export const MIN_PAISA = 1;
export const MAX_PAISA = 999_999_999_999;
export function splitPaisa(p: number): { rupees: number; paisa: number }; // Math.trunc via integer ops on safe integers
export function rupeeText(p: number, lang: Language, opts?: { urduDigits?: boolean }): string;
// 150050 -> "Rs. 1,500.50", 150000 -> "Rs. 1,500", ur -> "1,500 روپے"
export function rupeeDigits(p: number): string; // no prefix, no thousands separators: "1500.50" | "1500"
export function describeBalance(p: number): { kind: "due" | "advance" | "clear"; absPaisa: number };
```

`splitPaisa` uses `rupees = (p - p % 100) / 100` on integers (exact for safe integers), so no floating-point division is involved. Thousands grouping works on the string of `rupees`.

```ts
// lib/amountInput.ts
export type AmountParse = { ok: true; paisa: number } | { ok: false; reason: "invalid" | "range" };
export function parseAmountInput(text: string): AmountParse;
// /^\d+(\.\d{1,2})?$/ only; builds paisa from the digit strings: BigInt-free integer ops, e.g. "12.5" -> 1250
// rejects "", "abc", "1.2.3", "1.234", "-5" as invalid; accepts 1..MAX_PAISA, else reason "range"
```

Display text without separators (`rupeeDigits`) is exactly the language `parseAmountInput` accepts, which is what makes the round-trip property meaningful.

```ts
// lib/dates.ts
export function formatDate(iso: string, lang: Language, opts?): string; // "2024-11-05" -> "5 نومبر 2024" | "5 November 2024" | "5 Nov 2024" (roman)
export function validateDateInput(text: string): { ok: true } | { ok: false; reason: "empty" | "too_long" };
// ok iff 1..50 chars after no trimming of content sent; the text is sent to the Backend unchanged (Requirement 7.9)
```

`formatDate` receives an ISO `YYYY-MM-DD` string and splits it by position (no `Date` object, so no timezone shift). If the input is not a valid ISO date it returns the string unchanged (Backend text is never hidden). Month names are tables for the three Languages.

### Error_Catalog and error actions

```ts
// i18n/errorCatalog.ts
export type IconName = "ghost" | "lantern" | "wifi-off" | "camera" | "alert" | "lock" | "clock" | ...;
export interface CatalogEntry { icon: IconName; text: Record<Language, string>; }
export const ERROR_CATALOG: Record<string, CatalogEntry>;
export function catalogEntry(code: string): CatalogEntry | undefined;
export function renderErrorText(code: string, lang: Language, err: Partial<ApiError> & { max_mb?: number }): string;
```

Coverage:

- every `ErrorCode` of `backend/app/services/messages.py` (the 56 codes of Requirement 3.1);
- ledger-core and handler codes: `ENTRY_NOT_FOUND`, `ALREADY_CONFIRMED`, `ALREADY_PROPOSED`, `MANUAL_UNCONFIRM`, `NON_ZERO_BALANCE`, `MERGE_SOURCE_MISMATCH`, `SELF_MERGE`, `INVALID_MONTH_FORMAT`, the `HTTPStatus` names the handler emits (`BAD_REQUEST`, `NOT_FOUND`, `METHOD_NOT_ALLOWED`, `CONFLICT`, `UNPROCESSABLE_ENTITY`, `REQUEST_ENTITY_TOO_LARGE`, `UNSUPPORTED_MEDIA_TYPE`, `INTERNAL_SERVER_ERROR`, `TOO_MANY_REQUESTS`, `SERVICE_UNAVAILABLE`, `BAD_GATEWAY`, `GATEWAY_TIMEOUT`), and `NETWORK_ERROR`, `HTTP_ERROR`;
- notice and skip codes `CORRECTION_LOG_FAILED`, `CUSTOMER_UNRESOLVED`, `UNCLEAR_FIELD`, `LOW_CONFIDENCE`, `READ_INTERRUPTED` (<= 120 characters per Language).

Each text is 1 to 200 characters per Language. The Urdu texts are written by the Frontend, so the screen never depends on the Backend `message_ur` for known codes; `message_ur` is used only as the detail line of an unknown code when Language is `ur` (Requirement 3.6).

Placeholder rendering (`i18n/template.ts`):

```ts
export function renderTemplate(tpl: string, params: Record<string, string | number | undefined>): string;
```

Syntax: `{name}` is a value; `[[ ... ]]` is an optional clause. A clause is dropped, with its surrounding spaces collapsed, if any `{name}` inside it has no value. A `{name}` outside a clause with no value is dropped with the nearest whitespace. After rendering, no `{` or `}` remains (Requirement 3.7). Example: `"This photo was already uploaded[[ (page {page_id})]]"`.

Error actions (`i18n/errorActions.ts`):

```ts
export type ErrorAction =
  | { kind: "read_again"; pageId: string }
  | { kind: "new_photo"; variant: "any" | "half_page" }
  | { kind: "open_page"; pageId: string }
  | { kind: "upload_duplicate" }              // PAGE_ALREADY_UPLOADED, only after the shopkeeper presses it
  | { kind: "check_again" } | { kind: "open_review"; pageId?: string }
  | { kind: "discard_and_redraft" } | { kind: "open_draft"; reminderId: string }
  | { kind: "retry" } | { kind: "back" } | { kind: "reject_row" } | { kind: "ack_total_mismatch" };
export function actionsFor(err: ApiError, ctx: { screen: Screen }): ErrorAction[];
```

Mapping (Requirement 3.9 to 3.25): `READER_BUSY|RATE_LIMITED|TIMEOUT|UNREACHABLE` -> `read_again` when `page_id` is present, with the countdown; `READER_MODEL_UNAVAILABLE|INVALID_RESPONSE|NOT_CONFIGURED` -> `read_again`; `READER_TOO_MANY_ROWS` -> `new_photo(half_page)` and never `read_again`; `PAGE_ALREADY_UPLOADED` with `page_id` -> `open_page` and `upload_duplicate`; `PAGE_READ_IN_PROGRESS` -> `check_again`; `PAGE_ALREADY_READ` -> `open_review`; `IMAGE_*` -> `new_photo(any)`; `DUPLICATE_ENTRY` -> `reject_row` only; `REMINDER_STALE` -> `discard_and_redraft`; `DRAFT_ALREADY_OPEN` with `reminder_id` -> `open_draft`; `CUSTOMER_DO_NOT_REMIND|NO_BALANCE_DUE|REMINDER_NOT_DRAFT|PROOF_NOT_AVAILABLE` -> `back`; `NETWORK_ERROR`, `INTERNAL_ERROR`, `HTTP_ERROR` 5xx and unknown codes -> `retry`.

`countdownStart(err)` returns `retry_after_seconds` when it is an integer from 1 to 3600, else `undefined`. The `ErrorScreen` ticks once per second to zero, keeps "read again" enabled throughout (Requirement 3.10), puts the backend English `message` inside a closed `<details>` (Requirement 3.8) and uses `role="alert"`. Notices use `role="status"`. The ghost or lantern art has `alt=""` and `aria-hidden`.

### Request state hooks

- `useRequest(fn, deps)` returns `{status: "idle"|"loading"|"success"|"error", data, error, run, retry}`. Loading UI appears only after 400 ms (`useDelayedFlag`) and is removed within 100 ms of completion (Requirement 17.4). `retry` re-sends the same closure.
- `singleFlight(fn)` (in `lib/singleFlight.ts`) wraps an async action so repeated calls while one is pending return the same promise and send no second request (Requirement 17.8). Buttons also set `disabled` from the pending flag.
- `OnlineProvider` tracks `navigator.onLine` with `online`/`offline` events, shows the banner, and exposes `canMutate`. Every mutating button reads `canMutate && !pending` (Requirement 17.6, 17.7).
- Unsaved-edit guard: the review screen registers a dirty flag; `useBlocker` plus a `beforeunload` handler ask for confirmation (Requirement 17.9).

### Capture screen

State machine: `idle -> picked -> uploading -> (navigate | error)`.

- Two buttons, both opening the same hidden `<input type="file" accept="image/jpeg,image/png,image/webp">`; "take photo" adds `capture="environment"` (Requirements 8.1, 8.2). Selecting 2 or more files in the gallery choice routes to the Old-Register flow (Requirement 8.11).
- `validatePhoto(file)` returns `IMAGE_EMPTY` (size 0), `IMAGE_TOO_LARGE` (> 10,485,760 bytes) or `IMAGE_UNSUPPORTED_FORMAT` (type not JPEG/PNG/WebP) before any request; the file is discarded, year and page number are untouched (Requirement 8.6).
- `validateYear(text)` accepts blank or an integer 1900..2100; `validatePageNumber(text)` accepts blank or an integer 1..9999. Only filled values are appended to the `FormData` (Requirement 8.3).
- The preview uses `URL.createObjectURL(file)` and revokes it in the effect cleanup (Requirements 8.12, 16.6). The `File` stays in component state only.
- "Read this page" calls `uploadPage(form, signal)`. While running: button disabled, progress with Cancel. Cancel aborts and returns to the preview (Requirements 8.13, 8.14). A failure with `page_id` is stored as `retryPageId`; "read again" then calls `readPage(retryPageId)` (Requirement 8.8). A failure without `page_id` shows the Error_Screen and keeps the file (Requirement 8.15).
- Success (201) navigates to `/pages/{page_id}` with router state `{ playInk: true }`.
- Waiting pages: `GET /pages?status=pending_read&limit=50` on open, with a 15 s timeout and its own retry (Requirements 8.9, 8.10), thumbnails from `resolveImageUrl("/pages/{id}/image")`.
- "Try with sample page" is always visible (Requirement 20.1).

`ReadingState` shows the photo with a lantern sweep (3 s loop, static under Reduced_Motion), the "up to 60 seconds" hint, and after 20 s the "photo is safe" message (Requirements 9.1, 9.2).

### Ink_Lift_Animation scheduler (`lib/inkPlan.ts`)

The scheduler is a pure function so the 2000 ms bound is testable without a browser.

```ts
export interface InkRowInput { rowId: string; lineNumber: number; bbox: { x_min: number; y_min: number; x_max: number; y_max: number } }
export interface InkEntry {
  rowId: string; lineNumber: number; order: number;
  startMs: number;          // when the lift starts
  liftMs: number;           // ink moves from the photo band to the card
  cardFadeStartMs: number;  // card opacity 0 -> 1 starts
  cardFadeMs: number;
  liftable: boolean;        // false -> no ink layer, card only fades in
}
export interface InkPlan { entries: InkEntry[]; totalMs: number }
export const INK_BUDGET_MS = 1800;   // design budget; hard requirement is < 2000
export function isValidBox(b): boolean;      // all four finite, each in [0,1], x_min < x_max, y_min < y_max
export function isFullPageBox(b): boolean;   // exactly (0, 0, 1, 1)
export function planInkLift(rows: readonly InkRowInput[], reducedMotion: boolean): InkPlan;
```

Algorithm:

1. If `reducedMotion` or `rows.length === 0`, return `{ entries: [], totalMs: 0 }` for reduced motion (no motion at all) and an empty plan for no rows. Cards render at rest.
2. Sort a copy by `lineNumber` ascending (stable), assign `order = 0..n-1`.
3. Fixed per-row cost: `liftMs = 600`, `cardFadeMs = 200`, and the card fade starts when the lift is 60 % done (`cardFadeStartMs = startMs + 360`). One row therefore takes `360 + 200 = 560 ms` to rest.
4. Stagger: `staggerMs = floor((INK_BUDGET_MS - 560) / max(n - 1, 1))`, then `min(staggerMs, 80)`. For 1..16 rows the stagger is 80 ms; for 40 rows it is 31 ms; for 200 rows it is 6 ms.
5. `startMs = order * staggerMs`. `totalMs = max(startMs + 560)` over rows = `(n-1) * staggerMs + 560`, which is <= `1800` for every `n >= 1`, so `totalMs < 2000` for any list.
6. `liftable = isValidBox(bbox) && !isFullPageBox(bbox)`. A non-liftable row keeps its slot (start and card fade times) but gets no ink layer. A bad box never stops the remaining rows (Requirement 9.9). The design treats `x_min === x_max` as invalid too, because a zero-area band cannot be highlighted; the requirement text only names "minimum greater than maximum", and this is a strict superset that changes no valid box.

Rendering (`InkLayer.tsx`, `useInkLift.ts`):

- The photo sits in a `position: relative` box. For each liftable entry an absolutely positioned band is placed with percentage `left/top/width/height` from the bbox. The band shows a lantern highlight and a clone of the band's pixels (CSS `background-image` of the same photo with `background-position` and `background-size` computed from the bbox), so the "ink" is the real handwriting.
- At play start the hook measures each target card with `getBoundingClientRect()` once and sets CSS custom properties `--dx`, `--dy`, `--s` on the band. The band animates `transform: translate(var(--dx), var(--dy)) scale(var(--s))` and `opacity: 1 -> 0` over `liftMs` using a CSS keyframe with `animation-delay: startMs`. Only `transform` and `opacity` change (Requirement 9.7). No library is loaded.
- Each Page_Card has `animation: card-in <cardFadeMs> <cardFadeStartMs> both` from opacity 0 to 1 at its final position. Cards are real, focusable elements from the first frame; there is no `visibility:hidden`, `inert` or `pointer-events:none` (Requirement 9.10, 5.15).
- Cancel: while playing, the hook adds capture-phase `pointerdown`, `keydown` and `touchstart` listeners on `document` (passive, never `preventDefault`, never `stopPropagation`), so the event still reaches its target. On the first event it sets state `done`, which removes the animation classes; all cards are at rest within one frame (< 100 ms, Requirement 9.11). An `animationend` of the last entry or a timer at `totalMs + 50` also ends play and removes the listeners.
- Plays once: `ReviewPage` reads `location.state.playInk` and `page.status === "ready_for_review"`, plays, then clears the state with `navigate(..., {replace: true, state: null})`. Opening a page that is already `ready_for_review` or `reviewed` without that state shows cards at rest and a "replay" button, which calls `play()` unless Reduced_Motion (Requirements 9.3, 9.13, 9.14).
- The animation reads rows and never writes them (Requirement 9.12).
- `useReducedMotion()` subscribes to `matchMedia("(prefers-reduced-motion: reduce)")`. Under it, the reading-state sweep, glow pulse, floating ghosts and transitions are removed by a `motion-reduce:` Tailwind variant and a global `@media (prefers-reduced-motion: reduce)` rule.

### Page Review and Lantern_Glow

`ReviewPage` loads `GET /pages/{id}` and all rows with `loadAll(limit=200)`. On a page-load failure it shows the Error_Screen with retry and keeps the rows already loaded, without presenting a final count until `total` rows have arrived (Requirement 10.2). Rows are shown sorted by `line_number` ascending by `sortRows` (stable, by number).

Row state is a reducer: `{ rows: Map<rowId, PageRowRead>, pending: Map<rowId, Set<Action>>, errors: Map<rowId, ApiError>, editors: Map<rowId, field[]> }`. Every successful PATCH, confirm, reject, restore or customer action replaces the row with the response. A failure leaves the row as it was and stores the error for inline display (Requirement 10.34). One in-flight request per kind per card comes from `singleFlight` keyed by `rowId + kind`.

Lantern_Glow logic is pure (`lib/lantern.ts`):

```ts
export type LanternLevel = "none" | "check" | "glow";   // check = medium (steady), glow = low (pulse)
export interface LanternState { level: LanternLevel; reason: "low" | "medium" | "unclear" | null; canAcknowledge: boolean }
export function lanternState(f: { confidence: Confidence; unclear: boolean }, acknowledged: boolean): LanternState;
```

- `unclear` -> `{ level: "glow", reason: "unclear", canAcknowledge: false }` always. Acknowledging cannot clear it; only an edit does, because the Backend then returns `unclear: false` and confidence `high` (Requirements 11.2, 11.9).
- `confidence === "low"` -> `glow` unless acknowledged -> `none`.
- `confidence === "medium"` -> `check` unless acknowledged -> `none`.
- `high` -> `none`.
- An acknowledgement never changes the stored `confidence` (Requirement 11.10); it is a separate `Set<string>` of `${rowId}:${field}` in `useAckStore`, held in memory only, so a reload shows the glow again (Requirement 11.11).

```ts
export function confirmGate(row: PageRowRead, acked: ReadonlySet<string>): { blocking: FieldKey[]; badgeCount: number };
// blocking = fields whose lanternState is glow (low not acked, or unclear); badgeCount = blocking.length
```

Pressing confirm on a card with `badgeCount > 0` opens `AckStep`. It lists each blocking field: low fields get "this is right" (adds to the ack set), unclear fields get an "edit" button that opens the editor. The step sends no request until `blocking` is empty and the shopkeeper then presses confirm in the step. Medium fields never block. With `badgeCount === 0` the confirm tap sends `POST .../confirm` straight away. A row with `missing_fields` and no glow still sends the request so the Backend decides, and a `ROW_INCOMPLETE` answer opens the editors for the named fields (Requirements 10.19, 10.20).

Visual rules (`LanternField.tsx`): glow = pulsing amber outline and halo with lantern icon and the text "check this" or "unclear"; check = steady amber outline with icon and "please check". The amount's digit groups are wrapped in spans with the glow; digits keep `opacity: 1`, no blur, and a text-shadow only on the wrapper's halo layer behind the text (`::before` with `z-index:-1`). Under Reduced_Motion the pulse keyframe is not applied and the halo is static.

`fieldDisplay(field, kind, lang)` returns `{ kind: "unclear" } | { kind: "value", text }`. If `unclear` is true it returns `unclear` even when `current` is non-null, and never a default. This function feeds both the card and `speechText`.

`PageCard` shows: crop image (`resolveImageUrl(crop_url)`, text placeholder on error), the five fields, the status chip, `warnings` as catalog/i18n text plus the duplicate warning, the missing-field markers, and buttons by status: `proposed` -> edit, confirm, reject; `rejected` -> restore; `confirmed` -> none (Requirement 10.17). The undo-not-available text sits next to the confirm buttons (Requirement 10.33). The edit field builds its PATCH with `buildRowPatch(field, rawInput)`, which returns an object with exactly one key (Requirement 10.11). Amount input goes through `parseAmountInput`; the date and text fields pass the text through unchanged.

Customer resolution (`CustomerPanel.tsx`):

- `customer_link.link_status === "unresolved"` -> panel open. `match.status` of `probable`, `ambiguous` (and, defensively, `exact` while unresolved) -> candidate buttons (name, score, name or alias source), none selected, each at least 48x48 px. A tap sends `{action:"link", customer_id, save_alias}`.
- `match.status === "none"` with `suggestion` -> a name input prefilled with `proposed_name` (1..100 characters after trimming; the button is disabled when empty) and "new customer" sends `{action:"create_new", name, save_alias}`.
- linked (`auto_exact`, `shopkeeper`) -> the linked name and a "change" button, which opens a search box that calls `GET /customer-matches?name=` and shows candidates as above.
- "remember this spelling" is unchecked by default and resets to unchecked after every request (Requirement 10.23). Failure keeps the panel open and shows the catalog message (Requirement 10.25).

Confirm-all (`ConfirmAll.tsx`): `eligibleCount(rows)` counts `eligible_for_confirm_all`. Zero disables the button and shows "no line is eligible". Otherwise the button opens a confirmation step stating the number; accepting sends `POST /pages/{id}/confirm-all` with body `{}` or `{ acknowledge_total_mismatch: true }`. `TOTAL_MISMATCH_UNACKNOWLEDGED` shows the difference from `page.arithmetic.difference_paisa` with an unticked checkbox; the repeat request carries `acknowledge_total_mismatch: true` only after it is ticked and confirm is pressed (Requirements 3.25, 10.27, 10.28). The 200 response lists `confirmed_count` and each `skipped` entry as `row line` plus the catalog text of `reason` (`CUSTOMER_UNRESOLVED`, `UNCLEAR_FIELD`, `LOW_CONFIDENCE`). The page `status` becoming `reviewed` shows the finished state with `row_counts` (Requirement 10.31). The request body builder is `buildConfirmAllBody(acknowledged: boolean)`.

`page.arithmetic.mismatch` shows written total, computed total and difference with a warning icon and text. The photo has a zoom control (100 % to 400 %, steps of 100 %) implemented with a CSS `transform: scale()` in a scroll container.

### Customers screen

- Balances: `getArray("/balances")`; cards render in the returned order. `describeBalance` decides due, advance or "nothing due"; `days_overdue` and `oldest_unpaid_date` are shown only when `oldest_unpaid_date` is not null (Requirement 12.2).
- Search: `filterByName(cards, query)` is a pure case-insensitive substring filter of the trimmed query over `customer_name`, keeping order; empty query returns the input list. It runs on the device only (Requirement 12.5). If nothing matches and `visible < total`, a hint explains "show more".
- Window: `windowItems(items, shown, 50)` and a "show more" button (F1). The month summary at the top comes from `GET /summary?year=&month=` for the current month; on a customer, `&customer_id=`. The month picker offers 12 valid months (Requirement 12.9).
- Add and rename: `validateCustomerName(text)` trims and accepts 1..100 characters, and the request sends the trimmed name (Requirements 12.6, 12.15).
- Customer detail: balance, confirmed entries (`GET /entries?customer_id=&status=confirmed`, bare array, windowed), history (`GET /customers/{id}/audit`, `GET /entries/{id}/audit`, read-only, no edit control), the reminder settings and a "send reminder" button.
- Skeleton cards while loading; an empty state with a "scan your first page" button when there are no customers.

### Reminders screen

Candidates come from `loadAll`-style paging of `GET /reminders/candidates`, in Backend order. Each card shows balance, `days_overdue`, `oldest_unpaid_date` (ISO), proof icon, "no phone number", "do not remind" (icon plus text) and `open_draft_id` -> "open draft". "Write reminder" opens the options form: message language `urdu` or `roman_urdu` (preselected only if the active Language is `ur` or `roman`; `en` leaves it unselected and the button disabled), optional `shop_name` (0..100 characters with a visible counter; typing beyond 100 is rejected), and "mention the proof" (checked). `buildDraftBody(opts)` omits `shop_name` unless typed and always sends `include_proof_note`.

Draft screen: message in a `<textarea dir={reminder.direction}>`, balance, oldest unpaid date, status chip "draft", proof image, counter `used / 1,000` over code points (`countChars(text)`) with an over-limit state, save (PATCH), discard, approve. "Approve" runs `saveIfDirty()` then `POST .../approve`, one reminder at a time, with no bulk control (Requirements 13.11, 13.12). On approval failure the typed text stays visible and copyable (Requirement 13.21).

Approved screen: final text, the proof image, the sentence that the app has not sent anything and the shopkeeper must press send in WhatsApp, and two 64 px buttons. The words "sent" and "delivered" are never used for a reminder status (Requirement 13.20); the status chip shows "approved".

Share flow (`features/reminders/shareReminder.ts`, logic in `lib/shareDecision.ts`):

```mermaid
flowchart TD
  A[Tap send on WhatsApp] --> B{proof_url set AND blob ready AND navigator.canShare files true?}
  B -- yes --> C[navigator.share text + files]
  C -->|resolved| D[stay on approved screen]
  C -->|AbortError| E[silent, buttons stay enabled]
  C -->|other error| F[message + fallback button -> open share_link]
  B -- no --> G[window.open share_link, noopener noreferrer]
  H[proof fetch failed] --> F
```

```ts
export interface ShareEnv { canShare?: (d: {files: File[]}) => boolean; share?: (d: {text: string; files: File[]}) => Promise<void>; }
export function decideShare(share: ShareObject, env: ShareEnv, file: File | null): "web_share" | "wa_link";
// "web_share" iff share.proof_url != null AND file != null AND env.canShare?.({files:[file]}) === true AND env.share != null
export function classifyShareError(e: unknown): "cancelled" | "failed";   // DOMException name AbortError -> cancelled
```

To keep `navigator.share` inside the user gesture (browsers require transient activation, and a blob fetch on tap can outlive it), the approved screen starts `client.blob(proof_url)` on mount, builds the `File` (`proof_filename`, `proof_content_type`) when it arrives and keeps it in component state. On tap, if the file is ready it calls `decideShare` and shares synchronously. If it is not ready yet, the tap awaits the same promise first (the behaviour of Requirement 13.14). If the fetch fails, the tap shows the failure message with the `share_link` fallback button (Requirement 13.17). The file is memory-only and released on unmount.

"Save proof image" fetches `GET /reminders/{id}/proof?download=true` as a Blob, then triggers a download of a temporary object URL named `proof_filename`, and revokes the URL. A failure shows a message and leaves the screen unchanged (Requirement 13.18). The Backend `Content-Disposition` header is exposed by CORS, but the client names the file from `proof_filename` as the requirement states.

History tab: `GET /reminders?status=approved` and `?status=draft`, 20 per page, each item with status icon and text, customer name, `balance_paisa` and the ISO date.

### Question Box

- `buildQueryRequest(text, lang, customerId?)` trims, requires 1..500 characters (else `QUERY_TEXT_INVALID` inline, no request) and sets `answer_language` through `answerLanguageFor(lang)`: `ur -> "urdu"`, `roman -> "roman_urdu"`, `en -> "english"`. `reminderLanguageFor(lang)` maps only to `urdu` or `roman_urdu` and returns `undefined` for `en` (Requirements 4.18, 4.19).
- Three example chips per Language put their text in the field and send nothing.
- `AnswerCard` renders by `intent.kind`: `customer_balance` + `exact` -> balance card; `probable|ambiguous` -> candidate buttons, none preselected, and a second `POST /queries` with the same `text` and the chosen `customer_id`; `none` -> `answer_text` only; `total_outstanding` -> `total_outstanding_paisa` and `customer_count`; `top_overdue` -> items in order; `unknown` -> `answer_text`. `answer_text` is shown verbatim in its `direction`; `message_ur` appears below it when Language is `ur`, `answer_language` is not `urdu` and `message_ur` exists. `parser_used` is inside a closed `<details>`.
- Voice: `useSpeechInput` wraps `SpeechRecognition || webkitSpeechRecognition` with `lang = "ur-PK"` for `ur` and `roman`, `"en-US"` for `en`, a 10 s no-speech timer and `onerror` mapping (`not-allowed`, `no-speech`, `network`) to messages. The first press shows `VoiceNotice`; "OK, listen" stores acceptance (key `gk.voiceNotice`) and starts; declining starts nothing and stores nothing. A transcript only fills the text field. The "voice and privacy" link reopens the notice. When the API is missing the mic button is not rendered.
- Text and answer live in component state only (Requirement 14.23).

### Read aloud (Speech_Output)

`useSpeechOutput` finds a voice for `ur` (`voice.lang` starting `ur`) or `en` (starting `en`). `roman` uses the English voice (Requirement 6.3). If no voice exists or `onerror` fires, it shows the "reading aloud is unavailable for this item" message and speaks nothing in another language (Requirement 6.10). Pressing the same button cancels within 500 ms (`speechSynthesis.cancel()`); pressing another cancels first, then starts the new item. If `speechSynthesis` is absent the buttons are not rendered.

`speechText.ts` builds the spoken string for a Page_Card, balance card, draft and answer. For a card, each field comes from `fieldDisplay`; an unclear field is spoken as the word for "unclear" in the item's language, never a value. Amounts are spoken from `splitPaisa` as rupees and, if non-zero, paisa, with no rounding.

### Old-Register import and Audit Report

- File picker: `multiple`, same `accept`; optional year via `validateYear`. "Start" sends one `POST /imports` (`files` repeated, `year` if valid) with a 60 s timeout. `TOO_MANY_PAGES`, `IMPORT_TOO_LARGE` and a network failure keep the chosen files in state (Requirements 15.4, 15.5).
- `useImportPolling(importId)` polls `GET /imports/{id}` every 3 s while `status === "processing"`, uses `setTimeout` chaining (no overlapping requests), keeps the last progress on a failed poll with a "connection problem" message, and clears its timer on unmount (Requirements 15.6, 15.7). The `import_id` is held in a React context for the session only.
- `rejected_files` rows show the position and the catalog text. A page with `last_error_code` set and `status` `pending_read` shows its catalog text and "continue" (`POST /imports/{id}/resume`, button disabled until the answer; `IMPORT_IN_PROGRESS` shows its message and polling continues). A page `ready_for_review` links to Page Review.
- `AuditReportView` loads `GET /pages/{id}/audit-report` and shows `totals.status` as icon and text, the three totals, `suspicious_gaps` and `duplicate_lines` with occurrences linking to `/pages/{page_id}` with the `row_id` in router state so the review scrolls to that card (Requirement 15.17). `fmtNullable(value, fmt)` returns "not available" in the active Language for null and never `0` (Requirement 15.16). "Refresh reports" sends `POST /imports/{id}/audit-reports?reference_date=YYYY-MM-DD`; on failure the old reports stay.

### Privacy

- `PrivacyPage` lists exactly four items leaving the phone (Ledger server requests, page photo to the vision model via the server, the WhatsApp link the shopkeeper opens, the browser speech service when voice is used), in the three Languages, RTL for Urdu, and a line that Demo Mode sends nothing anywhere (Requirements 16.12 to 16.14).
- `storage.ts` exposes `getLanguage/setLanguage`, `getUrduDigits/setUrduDigits`, `getVoiceAccepted/setVoiceAccepted` for keys `gk.lang`, `gk.urduDigits`, `gk.voiceNotice`. All reads and writes are wrapped in try/catch.
- README CSP example: `default-src 'self'; connect-src 'self' <API_Base_URL>; img-src 'self' <API_Base_URL> blob: data:; font-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; base-uri 'self'; form-action 'self'`. `https://wa.me` is opened as a navigation and needs no CSP entry.
- Object URLs: every component that calls `URL.createObjectURL` revokes in its cleanup. A helper `useObjectUrl(blobOrFile)` owns creation and revocation so no screen does it by hand.

### Demo Mode and Demo_Adapter

**Entry and exit.** `DemoProvider` holds `{ on: boolean, build: boolean, store }`. At start `on = build = isDemoBuild(import.meta.env.VITE_DEMO_MODE)`. "Try with sample page" runs `validateFixture(fixture)`. If valid it creates a fresh Demo_Store, sets `on = true` and navigates to `/pages/{fixture.page.page_id}` with `{playInk: true}` (within 1000 ms, all in memory). If invalid it shows the "sample could not be loaded" Error_Screen, keeps `on = false`, discards the half-built store and leaves the capture buttons usable (Requirement 20.24). "Exit demo" sets `on = false`, drops the store, hides the badge and navigates to `/`. In a demo build the button is replaced by the text "this build is a demo build" and the badge stays (Requirement 20.14).

**Chrome.** `DemoBadge` ("Demo" / "Demo" / "ڈیمو", icon, no close control) is rendered by `AppShell` whenever `on`. The document title is prefixed with "Demo". Page Review, Customers, Reminders and Ask show a "recorded sample" line.

**Store.** `demoStore.ts` is a reducer over `{ rows, page, customers, entries, reminders, acknowledged? }` with actions `patchRow`, `confirmRow`, `rejectRow`, `restoreRow`, `linkCustomer`, `createCustomer`, `confirmAll`, `draftReminder`, `editReminder`, `discardReminder`, `approveReminder`, `reset`. It lives in a `useRef` inside `DemoProvider`, never in web storage, and `reset()` returns a deep copy of the fixture's initial state (Requirement 20.10). Lantern acknowledgements are not in the store (they are client state in `useAckStore`).

**Transport.** `demoTransport(store)` has the same route table shape as the Backend for the endpoints the screens use. Writes dispatch to the store and return the Backend shape (`PageRowRead`, `RowEditResponse` with `notices: []`, `ConfirmAllResponse`, `ReminderRead`, ...). Invalid operations answer with the Backend's real codes (for example `ROW_ALREADY_CONFIRMED` 409, `ROW_INCOMPLETE` 422 with `missing_fields`, `REMINDER_NOT_DRAFT`), copying `message` and `message_ur` from the fixture's recorded error catalog entries, so the screens exercise the same error paths. Row edits apply the same validation as the Backend parser for amount (integer paisa) and type; a date edit is accepted if it already matches `YYYY-MM-DD`, otherwise `INVALID_DATE_FORMAT`.

**Balances.** `demoFifo.ts` mirrors `fifo_summary`: sort udhaar by (date, amount desc, notes, source), balance = udhaar total - jama total (integer addition), oldest unpaid = first udhaar not covered by total jama, and `days_overdue` = whole days between `oldest_unpaid_date` and `fixture.reference_date` (the recorded date, so the demo is stable over time). Entries confirmed in the store are added to the fixture's entries and balances are recomputed (Requirement 20.20). The order of `/balances` follows the Backend rule.

**Reminders.** The demo customer's phone is the placeholder `0000000000` and `share_link` is `https://wa.me/920000000000?text=<encoded message>`. "Send on WhatsApp" in Demo Mode opens `DemoShareDialog` with the share text, the proof image and "Demo: nothing was sent"; it calls neither `window.open` nor `navigator.share`, and the approved screen stays behind it (Requirement 20.22). The `ApprovedScreen` reads `useDemo().on` to choose the dialog.

**Language and digits** work unchanged for demo data (Requirement 20.25).

### Demo_Fixture and Fixture_Recorder

`frontend/src/demo/fixtures/demo-fixture.json`:

```ts
interface DemoFixture {
  recorded_at: string;            // ISO date; also reference_date for days_overdue
  reference_date: string;
  source: "live_gemini" | "sample_data";   // amendment: honest provenance
  source_label: string;           // "sample data" when source is sample_data
  reader_model: string | null;
  recorded_on: string;            // ISO date of the recording
  page: PageWithRows;             // real POST /pages response (status ready_for_review) incl. arithmetic
  rows: PageRowRead[];            // real GET /pages/{id}/rows items
  customer_matches: Record<string, MatchResult>;   // by row_id, real GET .../customer-matches
  customers: CustomerRead[];
  entries: EntryRead[];           // confirmed entries recorded from the Backend
  balances: BalanceRecord[];
  summary: MonthlySummary;
  reminder_candidates: Paginated<CandidateRead>;
  reminder_settings: Record<string, ReminderSettingsRead>;
  reminder_draft: ReminderRead;
  reminder_approved: ReminderRead;
  errors: Record<string, { status: number; body: ErrorBody }>;  // real error bodies the adapter replays
  assets: { page_photo: string; crops: Record<string, string>; proof: string };  // file names in assets/
}
```

`scripts/record-demo-fixture.py` (run from the repository root as `backend/.venv/bin/python frontend/scripts/record-demo-fixture.py --photo <path>`):

0. **Amendment (fallback).** The recorder first tries a live Gemini read. If it fails (busy, unavailable, not configured, timeout), it runs the same real Backend in-process (TestClient, temp SQLite in a temp dir) with the existing `ghost_reader.readers.fake.FakeReader` through `ReaderGateway` (the dependency-override pattern of `backend/tests/conftest.py`) on `test_data/page3_english.png`, and writes `source: "sample_data"`, `source_label: "sample data"`. It may only choose among real states that already exist in the repository (recorded outputs in `test_data/day1_results*.json`, scenario builders in `backend/tests/helpers`); it never hand-writes a value, and fails loudly if no such state gives an unresolved customer link. The Demo_Badge note says "sample data" for such a fixture.
1. Sets `DATABASE_URL`, `PAGE_IMAGE_DIR` and `CORRECTIONS_DIR` to a fresh temp directory before importing `app`, so the real database is never touched. Reads `GEMINI_API_KEY` only from the environment; exits with a clear message if it is unset. Never writes environment values, headers or keys to the output.
2. Creates `fastapi.testclient.TestClient(app)` and calls the real endpoints: `POST /pages` with the photo, `GET /pages/{id}/rows`, `GET .../customer-matches` per row, `GET .../crop` per row (saved as PNG assets), `POST /customers` and `PUT /customers/{id}/reminder-settings` (placeholder phone `0000000000`) for the fictional customers the photo names, `POST /entries` with `source="manual"` and `initial_status="confirmed"` for earlier history, then `GET /balances`, `GET /summary`, `GET /reminders/candidates`, `POST /reminders/drafts`, `GET /reminders/{id}/proof` (saved as PNG), `POST /reminders/{id}/approve`, plus deliberate error calls whose bodies go into `errors`.
3. Checks the content rules of Requirement 20.18 (at least one row with an `unresolved` customer link, taken from the read itself; `low` and `unclear` fields are shown with the Lantern_Glow when present but are not required) and that every `*_paisa` is a safe integer, and exits non-zero without writing if they fail, telling the operator to try another photo. Because rows come from a live read, a given photo cannot be guaranteed to meet the rule; the script says so and accepts `--photo` several times, using the first that passes.
4. Confirms before writing that the sample photo shows fictional names only (an interactive `--yes-fictional` flag, since a script cannot judge a photo; Requirement 20.19).
5. Writes `demo-fixture.json` and the assets, then prints a summary. It writes no value that did not come from a Backend response, except the placeholder phone from Requirement 20.21.

`scripts/check-fixture-contract.py` (also from the repository root with `backend/.venv`) loads every JSON file under `frontend/tests/mock-backend/` and `frontend/src/demo/fixtures/` and validates each response object against the real pydantic models (`PageWithRows`, `PageRowRead`, `ReminderRead`, `QueryAnswer`, `BalanceRecord`, `AuditReportRead`, ...). It is how drift between the TypeScript schemas and the Backend is caught without a live server. The fixtures for the Mock_Backend are kept as `.json` files for this reason; `fixtures.ts` imports them.

### Mock_Backend (shared by Vitest and Playwright)

One JSON file set in `tests/mock-backend/data/*.json` plus one handler:

```ts
export interface MockRequest { method: string; path: string; query: Record<string,string>; body: unknown; bodyKind: "json" | "form" | "none" }
export interface MockResponse { status: number; headers?: Record<string,string>; json?: unknown; bytes?: Uint8Array; contentType?: string }
export function handle(req: MockRequest, state: MockState): MockResponse | undefined; // undefined = unhandled
```

- `transport.ts` wraps `handle` as a `Transport` for Vitest. An unhandled URL throws `Error("Unhandled request: METHOD URL")`, which fails the test and sends nothing anywhere (Requirement 18.3). Vitest's global setup also replaces `globalThis.fetch` with a function that throws for any URL, as a net under code that bypasses the client.
- `server.ts` runs a Node `http` server on port 8787 that parses JSON and multipart (a small hand-written multipart reader is enough for `file`, `year`, `page_number`, `files`), calls the same `handle`, and adds CORS headers (`Access-Control-Allow-Origin: http://localhost:3000`, methods, `Allow-Headers: Content-Type`, expose `Content-Disposition`). It is started by `tsx tests/mock-backend/server.ts`.
- `MockState` is a mutable copy of the data so the happy path progresses (confirm changes a row, approve changes a reminder). The Playwright run starts the server fresh.
- The data cover: a page with 4 rows (one `low` amount, one `unclear` field, one `unresolved` link with two candidates, one clean row), balances, a summary, candidates, a draft and approved reminder with `share`, a `POST /queries` answer, an import, an audit report, and the real error bodies including `message_ur`.
- The Playwright test records every request URL and fails if any host other than the Mock_Backend origin and the Frontend origin appears (Requirement 18.12).

### Scripts

`scripts/e2e.mjs` (npm `test:e2e`):

1. Checks port 3000 is free by trying to listen on it; if it is in use, prints "port 3000 is already in use" and exits 1 without running Playwright (Requirement 18.14).
2. Runs `vite build` with `VITE_API_URL=http://localhost:8787` and `VITE_DEMO_MODE=false`.
3. Spawns `tsx tests/mock-backend/server.ts` and `vite preview --port 3000 --strictPort`, waits for both to answer.
4. Runs `playwright test`.
5. In a `finally` block and on `SIGINT`, `SIGTERM` and `exit`, kills both children (process group) and verifies port 3000 no longer accepts a connection (Requirement 18.13). Exit code is Playwright's.

`scripts/lighthouse.mjs` (npm `lighthouse`):

1. Builds with the Mock_Backend URL, starts the mock server and `vite preview` on 3000, polls readiness for up to 30 s.
2. Launches Chrome with `chrome-launcher` using `--lang=ur-PK` for Urdu runs and `--lang=en-US` for English runs, so the app's own browser-language rule picks the Language without a special URL parameter.
3. For the 7 routes (`/`, `/pages/{fixture page id}`, `/customers`, `/reminders`, `/ask`, `/reports`, `/privacy`) times 2 Languages = 14 runs, calls Lighthouse with `onlyCategories: ["accessibility"]`, `formFactor: "mobile"`, `screenEmulation: {mobile: true, width: 360, height: 640, deviceScaleFactor: 2, disabled: false}`, an Android `emulatedUserAgent`, and a per-run timeout of 120 s.
4. Prints `screen | language | score` per run, collects failing audit ids for scores below 90, finishes all runs, then exits 1 if any score < 90 or any step failed (build failure, mock not answering in 30 s, a run timing out print which step failed and no score is printed as a pass). It always stops the child processes.
5. The README table of 14 scores with an ISO date is updated by hand after a passing run; the script prints the Markdown rows to paste.

## Data Models

All response types are `z.infer` of the schemas in `src/api/schemas.ts`. They mirror the Backend pydantic models listed below. Money schema: `z.number().int().safe()`. Unknown extra keys are ignored (`z.object(...)` strips), so a Backend that adds a field does not break the app; a removed or retyped field fails parsing.

```ts
export const Confidence = z.enum(["high", "medium", "low"]);
export const PageStatus = z.enum(["queued","reading","pending_read","ready_for_review","reviewed"]);
export const RowStatus  = z.enum(["proposed","confirmed","rejected"]);
export const LinkStatus = z.enum(["unresolved","auto_exact","shopkeeper"]);
export const EntryType  = z.enum(["udhaar","jama"]);
export const Paisa = z.number().int().safe();

const field = <T extends ZodTypeAny>(v: T) => z.object({
  current: v.nullable(), ai: v.nullable(), confidence: Confidence,
  unclear: z.boolean(), edited: z.boolean(), raw_text: z.string().nullable(),
});
export const RowFields = z.object({
  date: field(z.string()), customer: field(z.string()), item: field(z.string()),
  amount_paisa: field(Paisa), type: field(EntryType),
});
export const BBox = z.object({ x_min: z.number(), y_min: z.number(), x_max: z.number(), y_max: z.number() });
export const MatchCandidate = z.object({ customer_id: z.string(), customer_name: z.string(), score: z.number().int(),
  matched_string: z.string(), matched_via: z.enum(["name","alias"]) });
export const MatchResult = z.object({ status: z.enum(["exact","probable","ambiguous","none"]),
  candidates: z.array(MatchCandidate),
  suggestion: z.object({ suggestion: z.literal("new_customer"), proposed_name: z.string() }).nullish() });
export const PageRow = z.object({
  row_id: z.string(), page_id: z.string(), line_number: z.number().int(), status: RowStatus,
  fields: RowFields, bbox: BBox, crop_url: z.string(), warnings: z.array(z.string()),
  missing_fields: z.array(z.string()), complete: z.boolean(), eligible_for_confirm_all: z.boolean(),
  customer_link: z.object({ customer_id: z.string().nullable(), customer_name: z.string().nullable(), link_status: LinkStatus }),
  match: MatchResult.nullable(), entry_id: z.string().nullable(),
  entry_status: z.enum(["proposed","confirmed"]).nullable(), duplicate_of_entry_ids: z.array(z.string()),
});
export const Notice = z.object({ code: z.string(), message: z.string(), message_ur: z.string() });
export const RowEditResponse = PageRow.extend({ notices: z.array(Notice).default([]) });
export const Arithmetic = z.object({ written_total_paisa: Paisa, computed_total_paisa: Paisa,
  difference_paisa: Paisa, mismatch: z.boolean(), excluded_row_count: z.number().int() });
export const Page = z.object({ page_id: z.string(), status: PageStatus, page_number: z.number().int().nullable(),
  year: z.number().int().nullable(), import_batch_id: z.string().nullable(), schema_name: z.string().nullable(),
  model_used: z.string().nullable(), fallback_used: z.boolean(), models_tried: z.array(z.string()),
  arithmetic: Arithmetic.nullable(), warnings: z.array(z.string()), last_error_code: z.string().nullable(),
  read_attempts: z.number().int(), row_counts: z.record(z.number().int()), created_at: z.string() });
export const PageWithRows = Page.extend({ rows: z.array(PageRow) });
export const paginated = <T extends ZodTypeAny>(i: T) => z.object({ items: z.array(i), total: z.number().int(),
  limit: z.number().int(), offset: z.number().int() });
export const CustomerActionResponse = z.object({ row: PageRow, customer_id: z.string(),
  customer_created: z.boolean(), alias_saved: z.boolean() });
export const ConfirmAllResponse = z.object({ confirmed: z.array(z.string()),
  skipped: z.array(z.object({ row_id: z.string(), reason: z.string() })),
  confirmed_count: z.number().int(), skipped_count: z.number().int() });
```

Other schemas follow the Backend in the same way: `Customer` (`id`, `name`, `created_at`, `deleted`), `Entry` (`id`, `customer_id`, `amount_paisa`, `entry_type`, `entry_date`, `source`, `status`, `notes`, `deleted`, `created_at`, `confidence_*`), `Balance` (`customer_id`, `customer_name`, `balance_paisa`, `is_advance`, `days_overdue`, `oldest_unpaid_date`), `MonthlySummary`, `AuditRecord`, `Import` (`import_id`, `status`, `year`, `created_at`, `counts`, `pages[]`, `rejected_files[]`), `AuditReport` with `Totals`, `Gap`, `Duplicate`, `Occurrence`, `RegenerateReports`, `ReminderSettings`, `Share`, `Reminder`, `Candidate`, `QueryAnswer` (`intent`, `parser_used`, `match_status`, `answer_language`, `direction`, `answer_text`, `message_ur`, `candidates`, `customer_id`, `customer_name`, `balance_paisa`, `is_advance`, `days_overdue`, `oldest_unpaid_date`, `total_outstanding_paisa`, `customer_count`, `items[]`).

Request bodies built by `lib/requestBuilders.ts`:

```ts
export type RowPatch = Partial<{ date: string; customer: string; item: string; amount_paisa: number; type: "udhaar" | "jama" }>;
export function buildRowPatch<K extends keyof RowPatch>(field: K, value: RowPatch[K]): Pick<RowPatch, K>; // exactly one key
export type CustomerActionBody =
  | { action: "link"; customer_id: string; save_alias: boolean }
  | { action: "create_new"; name: string; save_alias: boolean };
export function buildLinkBody(customerId: string, saveAlias: boolean): CustomerActionBody;
export function buildCreateBody(name: string, saveAlias: boolean): CustomerActionBody | { error: "name" }; // trimmed 1..100
export function buildConfirmAllBody(acknowledged: boolean): {} | { acknowledge_total_mismatch: true };
export function buildDraftBody(o: { customerId: string; language: "urdu"|"roman_urdu"; shopName?: string; includeProofNote: boolean }): DraftBody;
export function buildQueryRequest(text: string, lang: Language, customerId?: string): QueryBody | { error: "QUERY_TEXT_INVALID" };
```

Frontend-only types: `Language`, `LanternState`, `InkPlan`, `ErrorAction`, `CatalogEntry`, `DemoFixture`, `DemoStoreState`, `ShareEnv`. Persisted data: three `localStorage` strings (`gk.lang`: `ur|roman|en`, `gk.urduDigits`: `"1"|"0"`, `gk.voiceNotice`: `"1"`), and nothing else anywhere.

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

Where this applies: the pure logic layer of this Frontend, meaning parsers, formatters, validators, request builders, the animation scheduler, the lantern state function, the share decision, and the Demo_Adapter's balance and store logic. It does not fit rendering, layout, motion, browser APIs, Lighthouse scores or the Playwright journey; those use example, integration and smoke tests (see Testing Strategy).

### Reflection on redundancy

The prework classified about forty criteria as PROPERTY. Redundancy review:

- 2.11 (query integers) and 10.1 (load all rows) both reduce to "`buildQuery` emits only non-negative integers and `loadAll` returns every item in order". They are one property (Property 6).
- 4.18 and 4.19 (language mappings) are total functions of the three Languages and are validated together with the request builders of 14.9 and 14.11 (Property 29), not as separate properties.
- 8.3, 8.6 and 15.3 (year, page number, file checks) are one family of validators (Property 17).
- 6.4, 6.5 and 10.7 and 10.32 all state "an unclear field never shows or speaks a value". `fieldDisplay` is the single function that feeds both the card and the speech text, so one property covers them (Property 22).
- 12.6 and 12.15 (customer name rule) are the same validator, grouped into Property 24 with the customer-action builders of 10.22 to 10.24.
- 11.1 to 11.4 and 11.10 are one total function over confidence, unclear and acknowledged (Property 20). 11.9 builds on it but adds the count, so it stays separate (Property 21).
- 20.3 and 20.4 are the same `isDemoBuild` function as 1.14 (Property 2).
- 3.9 to 3.24 (actions per code) and the countdown rule are one mapping function (Property 9).
- 7.1 to 7.4 (display) and 7.5 to 7.6 (parser) stay separate because they test different functions, but Property 14 includes the round trip with Property 13's `rupeeDigits`.

Result: 34 properties.

### Property 1: Base URL normalisation

*For any* string or undefined value of `VITE_API_URL`, `normaliseBaseUrl` returns `http://localhost:8000` when the value is undefined, empty or whitespace only, and otherwise returns the value with exactly one trailing `/` removed when it ends with `/` (so `http://x/` gives `http://x` and `http://x//` gives `http://x/`) and unchanged when it does not.

**Validates: Requirements 1.2, 1.3**

### Property 2: Demo build flag is strict

*For any* string or undefined value of `VITE_DEMO_MODE`, `isDemoBuild` returns true if and only if the value is exactly the four characters `true`.

**Validates: Requirements 1.14, 20.3, 20.4**

### Property 3: Route resolution is total

*For any* URL path string, `matchRoute` returns exactly one of the nine defined routes (`/`, `/pages/:pageId`, `/customers`, `/customers/:customerId`, `/reminders`, `/reminders/:reminderId`, `/ask`, `/reports`, `/privacy`) with its parameter values, or `notFound`; and for any path that is not one of those patterns the result is `notFound`.

**Validates: Requirements 1.9, 1.11, 17.1, 17.2**

### Property 4: Error normalisation

*For any* HTTP status, response body text and `Retry-After` header value, `normaliseError` returns an Api_Error such that: if the body is a JSON object with string `error_code` and string `message`, those fields and every well-typed pass-through field are copied and `http_status` equals the status; otherwise `error_code` is `HTTP_ERROR` and `http_status` equals the status; and `retry_after_seconds` equals the body value when it is a non-negative whole number, else the header value when it is a non-negative whole number of seconds, else it is undefined.

**Validates: Requirements 2.2, 2.3, 2.6**

### Property 5: Paisa guard

*For any* request body object containing keys that end in `_paisa`, the API_Client sends the request if and only if every such value is a safe integer; otherwise it throws an Api_Error with `error_code` `VALIDATION_ERROR` before the transport is called, and any value it does send is serialised as a JSON integer.

**Validates: Requirements 2.7, 2.8**

### Property 6: Query building and complete paging

*For any* parameter map, `buildQuery` accepts a numeric value if and only if it is a non-negative safe integer, and *for any* `total` between 0 and 1000 and any positive `limit` up to 200, `loadAll` over a fake paginated source returns exactly `total` items in source order, makes no more than `ceil(total / limit) + 1` requests, and never requests a negative offset.

**Validates: Requirements 2.11, 10.1**

### Property 7: Error_Catalog coverage

*For any* error code in the required set (the Backend `ErrorCode` values, the ledger-core and HTTP-status codes, `NETWORK_ERROR`, `HTTP_ERROR`) and *for any* of the three Languages, the Error_Catalog has a text of 1 to 200 characters; and *for any* notice or skip code (`CORRECTION_LOG_FAILED`, `CUSTOMER_UNRESOLVED`, `UNCLEAR_FIELD`, `LOW_CONFIDENCE`, `READ_INTERRUPTED`) and Language the text is 1 to 120 characters.

**Validates: Requirements 3.1, 3.2, 3.3, 3.4**

### Property 8: Rendered text never shows a placeholder

*For any* Error_Catalog or i18n template and *for any* subset of its parameters supplied (including none), `renderTemplate` returns a string that contains no `{` and no `}`, and when every parameter is supplied the output contains each supplied value.

**Validates: Requirements 3.7**

### Property 9: Error actions and countdown

*For any* Api_Error, `actionsFor` offers `read_again` if and only if the code is one of the seven reader codes other than `READER_TOO_MANY_ROWS` and the error carries a `page_id`; never offers `read_again` for `READER_TOO_MANY_ROWS`; offers `reject_row` and no other action for `DUPLICATE_ENTRY`; offers `upload_duplicate` only for `PAGE_ALREADY_UPLOADED`; and `countdownStart` returns the value of `retry_after_seconds` if it is an integer from 1 to 3600 and `undefined` otherwise.

**Validates: Requirements 3.9, 3.11, 3.12, 3.13, 3.18, 3.20, 3.22**

### Property 10: Initial Language resolution

*For any* stored value (any string, null or undefined) and *for any* browser language string, `resolveInitialLanguage` returns the stored value when it is one of `ur`, `roman`, `en`; otherwise `ur` when the browser language starts with `ur`; otherwise `en`; and it never throws.

**Validates: Requirements 4.6, 4.7**

### Property 11: Backend text is displayed unchanged

*For any* Unicode string used as a customer name, item, reminder message or answer text, the display helper `displayText` returns a string equal to its input (same characters, no trimming, no case change, no transliteration).

**Validates: Requirements 4.13**

### Property 12: Digit localisation and date display

*For any* string, `fromUrduDigits(toUrduDigits(s))` equals `s`; *for any* valid ISO date `YYYY-MM-DD` and Language, `formatDate` contains the day number and the year of the input and the month name of that Language, with digits rendered in Latin or Extended Arabic-Indic form according to the Urdu-digits option and never mixed; and *for any* string that is not a valid ISO date, `formatDate` returns it unchanged.

**Validates: Requirements 4.14, 4.15, 4.16**

### Property 13: Rupee_Display round trip

*For any* integer paisa from 0 to 999,999,999,999, `rupeeText` contains the thousands-separated whole rupees and exactly two decimal digits if and only if the paisa remainder is not zero, carries the `Rs.` prefix (Roman Urdu, English) or the `روپے` suffix (Urdu), and the digit string of `rupeeDigits(p)` parsed with integer operations gives back `p`.

**Validates: Requirements 7.1, 7.2, 7.3, 7.4**

### Property 14: Amount input parser

*For any* integer paisa from 1 to 999,999,999,999, `parseAmountInput(rupeeDigits(p))` returns `{ ok: true, paisa: p }`; *for any* text of digits with an optional dot and 1 or 2 decimals whose value is outside 1 to 999,999,999,999 paisa the result is `{ ok: false, reason: "range" }`; and *for any* text that is empty, contains a letter, a minus sign, more than one dot or more than two decimals, the result is `{ ok: false, reason: "invalid" }`.

**Validates: Requirements 7.5, 7.6**

### Property 15: Balance classification

*For any* integer balance, `describeBalance` returns `advance` with `absPaisa` equal to the absolute value when the balance is negative, `clear` when it is zero and `due` with `absPaisa` equal to the balance when it is positive, and the displayed text for an advance never contains a minus sign.

**Validates: Requirements 7.7**

### Property 16: Date input validation

*For any* text, `validateDateInput` accepts it if and only if its length is from 1 to 50 characters, and for accepted text the value passed to the request builder equals the typed text exactly.

**Validates: Requirements 7.9, 7.11**

### Property 17: Upload input validators

*For any* text, `validateYear` accepts blank or a whole number from 1900 to 2100 and rejects everything else, `validatePageNumber` accepts blank or a whole number from 1 to 9999 and rejects everything else, and *for any* file size and MIME type, `validatePhoto` returns `IMAGE_EMPTY` when the size is 0, `IMAGE_TOO_LARGE` when it exceeds 10,485,760 bytes, `IMAGE_UNSUPPORTED_FORMAT` when the type is not `image/jpeg`, `image/png` or `image/webp`, and no error otherwise.

**Validates: Requirements 8.3, 8.6, 15.3**

### Property 18: Ink_Lift schedule bounds and order

*For any* list of 0 to 200 rows with distinct line numbers in any input order, `planInkLift` returns entries sorted by `lineNumber` ascending whose `startMs` values are non-decreasing in that order, whose `totalMs` is strictly less than 2000, and where every entry's `cardFadeStartMs + cardFadeMs` is no more than `totalMs`; and when Reduced_Motion is on it returns no entries and `totalMs` 0.

**Validates: Requirements 9.4, 9.5, 9.6, 9.8**

### Property 19: Bounding box classification

*For any* four numbers (including NaN, infinities, negatives and values above 1), `isValidBox` is true if and only if all four are finite and within 0 to 1 and `x_min < x_max` and `y_min < y_max`, and *for any* row list, a row with an invalid box or the exact box `(0, 0, 1, 1)` has `liftable` false but still has a card slot, and the number of entries equals the number of input rows.

**Validates: Requirements 9.9**

### Property 20: Lantern state

*For any* confidence in `high|medium|low`, any `unclear` flag and any acknowledged flag, `lanternState` returns `glow` with reason `unclear` and `canAcknowledge` false whenever `unclear` is true (acknowledged or not); otherwise `glow` for unacknowledged `low`, `check` for unacknowledged `medium`, and `none` for `high` or any acknowledged field; and the input confidence value is never changed by the call.

**Validates: Requirements 11.1, 11.2, 11.3, 11.4, 11.6, 11.10**

### Property 21: Confirm gate

*For any* Page_Row and any set of acknowledged fields, `confirmGate` lists as blocking exactly the fields whose `lanternState` is `glow`, `badgeCount` equals the length of that list, medium fields are never blocking, and acknowledging every `low` field that is not unclear reduces `badgeCount` to the number of unclear fields.

**Validates: Requirements 11.9**

### Property 22: Unclear fields are never shown or spoken as a value

*For any* Page_Row field with `unclear` true and any `current` value (null or not), `fieldDisplay` returns the unclear marker and no value, and the spoken text built for a card contains the Language's word for "unclear" at that field and does not contain the `current` or `ai` value; *for any* integer paisa amount of a non-unclear field, the spoken amount derives from `splitPaisa` and equals the displayed rupees and paisa.

**Validates: Requirements 6.4, 6.5, 10.7, 10.32**

### Property 23: Row patch carries one field

*For any* field name among `date`, `customer`, `item`, `amount_paisa`, `type` and any valid value, `buildRowPatch` returns an object with exactly one key, that field, holding the value unchanged, and an integer value for `amount_paisa`.

**Validates: Requirements 10.11**

### Property 24: Customer action bodies and name rule

*For any* customer id and `save_alias` flag, `buildLinkBody` returns `action: "link"` with the id and the flag; *for any* text, `buildCreateBody` and `validateCustomerName` accept it if and only if its trimmed form has 1 to 100 characters, and the body then carries the trimmed name with `action: "create_new"`; and the default `save_alias` of a new panel state is false and returns to false after every request.

**Validates: Requirements 10.22, 10.23, 10.24, 12.6, 12.15**

### Property 25: Confirm-all eligibility and body

*For any* list of rows, `eligibleCount` equals the number of rows with `eligible_for_confirm_all` true, the confirm-all control is disabled if and only if that count is 0, and `buildConfirmAllBody(false)` has no `acknowledge_total_mismatch` key while `buildConfirmAllBody(true)` has it set to true.

**Validates: Requirements 3.25, 10.27, 10.28, 10.29**

### Property 26: Customer search and show-more window

*For any* list of balance cards and any query, `filterByName` returns exactly the cards whose name contains the trimmed query as a case-insensitive substring, in the original relative order, returns the whole list when the trimmed query is empty, and *for any* list and `shown` count `windowItems` returns a prefix of the list with at most `shown` items and `hasMore` true if and only if `shown` is less than the list length.

**Validates: Requirements 12.5, 12.14, 12.16**

### Property 27: Draft body and character counter

*For any* draft options, `buildDraftBody` includes `shop_name` only when it is non-empty text of at most 100 characters and always includes the Boolean `include_proof_note`; and *for any* Unicode string, `countChars` equals the number of Unicode code points and the over-limit state is true if and only if that count is greater than 1000.

**Validates: Requirements 13.5, 13.9**

### Property 28: Share decision

*For any* Share_Object and environment, `decideShare` returns `web_share` if and only if `proof_url` is not null, a proof file is available, `canShare` exists and returns true for that file, and `share` exists; otherwise it returns `wa_link`; and `classifyShareError` returns `cancelled` for an error named `AbortError` and `failed` for every other error.

**Validates: Requirements 13.14, 13.15, 13.16, 13.17**

### Property 29: Question request builder and language mappings

*For any* text, `buildQueryRequest` returns a request body if and only if the trimmed text has 1 to 500 characters, otherwise `QUERY_TEXT_INVALID` and no body; *for any* Language `answerLanguageFor` returns `urdu`, `roman_urdu` or `english` for `ur`, `roman`, `en`; `reminderLanguageFor` returns `urdu` or `roman_urdu` for `ur` and `roman` and `undefined` for `en`; and the `customer_id` appears in the body if and only if one was supplied.

**Validates: Requirements 4.18, 4.19, 14.9, 14.11**

### Property 30: Null report values are never shown as zero

*For any* audit-report object in which any nullable field (`written_total_paisa`, `computed_total_paisa`, `difference_paisa`, `excluded_row_count`, `last_jama_date`, `model_used`, `page_number`) is null, the formatted text for that field is the "not available" text of the active Language and does not equal the formatted text of zero.

**Validates: Requirements 15.16**

### Property 31: Single flight

*For any* number n of calls (n >= 1) to a single-flight wrapped action made while its first call is still pending, the underlying action runs exactly once and all n calls resolve to the same result; after it settles, a new call runs the action again.

**Validates: Requirements 17.8**

### Property 32: Demo balances use integer FIFO addition

*For any* list of confirmed entries with integer paisa amounts, `demoFifo` returns a balance equal to the sum of udhaar amounts minus the sum of jama amounts, returns the same result for any permutation of the input, returns an `oldest_unpaid_date` of null if and only if the balance is not positive, and every returned amount is a safe integer.

**Validates: Requirements 20.20**

### Property 33: Demo store reset restores the recorded state

*For any* sequence of Demo_Store actions (patch, confirm, reject, restore, link, create, confirm-all, draft, edit, discard, approve), applying `reset` returns a state deeply equal to the initial state built from the Demo_Fixture, and building a new store from the fixture never reflects an earlier sequence.

**Validates: Requirements 20.10**

### Property 34: Demo responses keep the live shapes

*For any* valid sequence of Demo_Store actions sent through `demoTransport`, every 2xx response parses with the same zod schema the live API_Client uses for that endpoint, every `*_paisa` value in it is a safe integer, and every non-2xx response has string `error_code` and `message` fields.

**Validates: Requirements 20.5, 20.20**

## Error Handling

Every failure becomes an `ApiError` at the API_Client boundary, so screens handle one type.

| Failure | Detection | User-facing result | Data kept |
|---------|-----------|--------------------|-----------|
| No network, DNS, CORS block, connection refused | transport rejects | `NETWORK_ERROR` screen: phone cannot reach the ledger server, nothing was lost, "try again" | typed text, picked file, loaded rows |
| No response within 30 s (60 s for uploads) | `AbortController` timer | `NETWORK_ERROR` | same |
| Non-2xx with Backend body | `normaliseError` | catalog entry for `error_code`, actions from `actionsFor` | previous row or list data |
| Non-2xx without Backend body | same | `HTTP_ERROR` (5xx: "the server had a problem") | same |
| 2xx body fails zod parse | `schema.safeParse` | `HTTP_ERROR` generic text | same; this signals drift |
| Reader errors after the page was stored | `page_id` in body | "the photo is safe", countdown, "read again" (`POST /pages/{id}/read`) | `retryPageId`; no re-upload |
| Validation 422 on a field edit | code in `INVALID_AMOUNT`, `FLOAT_MONEY_VALUE`, `INVALID_DATE_FORMAT`, `INVALID_ENTRY_TYPE`, `VALIDATION_ERROR`, `NO_FIELDS_TO_UPDATE` | inline message beside the field | the typed text; the stored row unchanged |
| `ROW_INCOMPLETE` | `missing_fields` | editors open on the named fields | row stays `proposed` |
| `DUPLICATE_ENTRY` | code | "same entry already exists", only "reject this line" | row |
| `TOTAL_MISMATCH_UNACKNOWLEDGED` | code | difference and an unticked checkbox | the pending confirm-all |
| `REMINDER_STALE` | code with `balance_paisa` | current balance and "discard and write a new draft" | the draft text visible and copyable |
| Share failure other than `AbortError` | `classifyShareError` | message plus a "open WhatsApp link" button | approved screen and text |
| `CORRECTION_LOG_FAILED` notice in a 200 | `notices[]` | dismissible `role="status"` message | the saved change |
| Zod/fixture failure on Demo start | `validateFixture` | "sample could not be loaded" Error_Screen, Demo Mode stays off | capture buttons usable |
| Browser storage blocked | `storage.ts` try/catch | silent; defaults apply | none needed |
| Missing browser API (speech, share) | feature detection | the matching button is not rendered; text paths remain | none |
| Font fails to load | CSS fallback stack | system Urdu font | layout |
| Crop image fails to load | `onError` | text placeholder; fields and buttons usable | none |

Rules that apply to all rows of the table:

- A failed request never clears user input and never marks a row as changed. State is replaced only from a successful response.
- Unknown error codes use the generic Error_Screen with a "try again" that repeats the last user action once per press, and show `message_ur` as the detail line when Language is `ur`.
- Error text is rendered with `renderTemplate`, so a missing parameter drops its clause instead of printing a token.
- Live regions: blocking errors use `role="alert"`, notices use `role="status"`.
- Offline: while `navigator.onLine` is false every state-changing button is disabled and the banner says nothing was lost.
- A global React error boundary shows a static "something went wrong, reload" panel in all three Languages and logs nothing (Requirement 16.7).

## Testing Strategy

### Delivery_Rule

Every test described here is a required deliverable. The tasks phase must not mark any test sub-task optional (no `*` postfix), and a feature task is complete only when its tests are written and passing. Backend commands (running the real API for manual checks, `check-fixture-contract.py`, `record-demo-fixture.py`) run from the repository root with `backend/.venv`.

### Dual approach

- **Property tests** (`fast-check`, Vitest) cover Properties 1 to 34. Each property is one test, runs at least 100 cases (`{ numRuns: 100 }` or higher), and carries the tag comment `// Feature: haunted-ui, Property N: <title>`. No property-based testing is built from scratch.
- **Component tests** (Vitest + React Testing Library + jsdom) cover rendering, flows and wiring with the Mock_Backend transport.
- **Accessibility tests** (`vitest-axe`): each of the six screens in each of the three Languages, 18 checks, zero violations of impact `serious` or `critical`.
- **Guard tests** scan `src/` as text: no `fetch(` outside `fetchTransport.ts`; no web-storage identifier outside `storage.ts`; no `console.`; no `http(s)://` literal outside the two allowed constants; no analytics or telemetry package names in `package.json`; no key-like strings (`AIza`, `sk-`, `GEMINI_API_KEY`) in `src/` or the fixtures.
- **E2E**: exactly one Playwright test, plus the Lighthouse script.

Property tests are not used for: layout and contrast (axe, Lighthouse), animation motion (Playwright timing), browser speech and share APIs (mocked examples), the recorder script (integration run by the operator), and the Playwright journey.

### Test layout

```
frontend/tests/
  property/      p01-baseUrl.test.ts ... p34-demoResponses.test.ts   (one file per property)
  unit/          errorCatalog.test.ts  i18nKeys.test.ts  routes.test.ts  fixtureValidity.test.ts
  component/     languageSwitch  pageCard  customerPanel  confirmAll  errorScreen  inkLift
                 reminderFlow  questionBox  auditReport  capture  customers  demoMode  offline
  a11y/          screens.axe.test.tsx   (6 screens x 3 Languages)
  guards/        sourceScan.test.ts
  mock-backend/  data/*.json  fixtures.ts  handler.ts  transport.ts  server.ts
frontend/e2e/happy-path.spec.ts
```

### Component test checklist (Requirements 18.4, 20.23)

- Language_Switch: text changes, `lang` and `dir` change, choice restored from `localStorage`, invalid stored value falls back.
- Rupee_Display and the amount parser: examples from Requirement 7 (150050 -> "1,500.50", 150000 -> "1,500"), advance display.
- Page_Card: unclear shows "unclear" and no value; low shows Lantern_Glow; "this is right" clears the glow and the fake transport records 0 requests; an edit sends a PATCH with only the edited field; confirm sends a request only after the tap; confirm with a glowing field opens the ack step and sends nothing until acknowledged; `ROW_INCOMPLETE` opens editors.
- Customer-resolution panel: no candidate pre-selected, `link` sent only after a tap, `save_alias` false by default and after each request, create-new name rules.
- Confirm-all: count shown in the confirmation step, acknowledgement needed for `TOTAL_MISMATCH_UNACKNOWLEDGED`, skipped reasons listed, zero eligible disables the button.
- Error_Screen: one test per group of codes in Requirement 3, the `READER_BUSY` countdown, "read again" calling `POST /pages/{page_id}/read` with the error's `page_id`, `READER_TOO_MANY_ROWS` without "read again", details closed by default.
- Ink_Lift controller: cancel on pointer or key within one frame and the event still reaches its target, Reduced_Motion skips, an invalid box row still gets a card, replay button, plays once.
- Reminder flow: draft, edit, approve (PATCH then approve, one approve only), Web Share path with files, `share_link` fallback path, `AbortError` silent, share failure shows the fallback button, no "sent" or "delivered" wording, approved text says the app did not send.
- Question Box: Voice_Notice before first listening, decline starts nothing and stores nothing, transcript fills the field and does not send, candidate buttons send a second request with `customer_id`, one test per intent kind, `parser_used` collapsed.
- Audit report view: null shown as "not available", empty lists, duplicate occurrence navigates and scrolls.
- Capture: invalid file rejected before any request, cancel aborts and keeps the preview, failure with `page_id` retries via `/read`, failure without `page_id` keeps the file, waiting-pages list failure keeps the buttons usable.
- Customers: order as returned, search filter, show more, rename and add validation, error keeps typed text.
- Offline banner appears and disables mutating buttons, then clears within 1 second.
- Demo Mode (all REQUIRED): "Try with sample page" visible with and without `VITE_DEMO_MODE`; Demo_Badge on each of the six screens in each of the three Languages with no close control; "Exit demo" turns Demo Mode off, empties the Demo_Store and returns to `/`; confirm, edit and reminder approve send 0 `fetch` calls and leave `localStorage` unchanged; "send on WhatsApp" opens the in-app dialog and no `wa.me` link, with `navigator.share` not called; the Ink_Lift plays on the sample page and is skipped under Reduced_Motion; `VITE_DEMO_MODE` values other than `true` start with Demo Mode off; invalid fixture shows the sample-failed Error_Screen and Demo Mode stays off.
- Unit tests: the Error_Catalog test (every code in Requirement 3.1 and 3.2, all Languages, no unfilled placeholder, and a text scan of `backend/app/services/messages.py` proving every `ErrorCode` member is in the catalog); the i18n key test (every key non-empty in all three Languages, equal placeholder sets); the fixture-validity test (parse every Demo_Fixture response with the live zod schemas, every `*_paisa` a safe integer, the Requirement 20.18 content (an unresolved customer link), every referenced asset exists, no API-key pattern).

### Test infrastructure rules

- Vitest global setup replaces `globalThis.fetch` with a function that throws `Unhandled request: <url>`; the Mock_Backend transport is injected into `createApiClient`. A test that reaches an unhandled URL fails and names it (Requirement 18.3).
- Tests write only to the OS temp directory; Vitest and Playwright write only to their configured report folders (Requirement 18.15).
- `npm test` runs `vitest run` (single pass, exit code from the result).
- Mock_Backend data are JSON files validated by the live zod schemas (so the e2e test fails if the Frontend types and the shapes drift) and by `check-fixture-contract.py` against the real pydantic models.

### End-to-end test

`e2e/happy-path.spec.ts`, one test, run through `npm run test:e2e` against the built app on port 3000 and the Mock_Backend on port 8787:

1. Open the app, choose Urdu, assert `dir="rtl"`.
2. Pick a ledger photo and press "read this page".
3. With `no-preference` motion, assert Page_Cards are visible and operable within 2500 ms after the response.
4. See a Lantern_Glow field; acknowledge it; confirm one row; confirm all clearly read rows (through the confirmation step).
5. Open Customers and see the balance in Rupee_Display.
6. Write a reminder draft, edit it, approve it; see the approved screen and the "send on WhatsApp" button.
7. Ask a text question and see the answer card.
8. Repeat the upload step once in a second context with `reducedMotion: "reduce"` and assert the Page_Cards are visible within 100 ms after the response.
9. A request listener fails the test, printing the URL, for any host other than the Frontend origin and the Mock_Backend origin.

`scripts/e2e.mjs` refuses to start if port 3000 is in use (non-zero exit naming port 3000) and always stops both child processes.

### Lighthouse

`npm run lighthouse` runs the 14 accessibility measurements described in Components and Interfaces and must exit 0 (all scores >= 90) before the Frontend is considered done. The README records the 14 scores and the measurement date.

### Build and type checks

`npm run build` runs `tsc --noEmit` and `vite build` and must finish with zero TypeScript errors (Requirement 1.12). The i18n files typed as `Record<keyof typeof en, string>` make a missing translation a compile error in addition to the runtime test.

### Open items for the tasks phase

- The Fixture_Recorder needs a live `GEMINI_API_KEY` and a photo with fictional names whose read yields at least one unresolved customer link. The operator supplies the photo and the `--yes-fictional` confirmation. Until then, the fixture-validity test and the Demo Mode tests run against a recorded fixture that must exist before those tasks are completed.
- Noto Nastaliq Urdu must be downloaded once into `frontend/public/fonts/` (open font licence) and committed; the app loads no font from a third-party host at runtime.
- Exact dependency versions are chosen and pinned when the tasks phase installs packages.
