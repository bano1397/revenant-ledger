<p align="center">
  <img src="branding/revenant-logo-wordmark.png" alt="Revenant Ledger" width="640" />
</p>

<p align="center"><em>Old khata. New life.</em></p>

# Revenant Ledger 👻📒

Revenant Ledger — brings dead paper khata registers back to life.

[![CI](https://github.com/bano1397/revenant-ledger/actions/workflows/ci.yml/badge.svg)](https://github.com/bano1397/revenant-ledger/actions/workflows/ci.yml)

**Live demo:** https://revenant-ledger.vercel.app (demo mode, no keys needed) · **Code:** https://github.com/bano1397/revenant-ledger · **Video:** https://youtu.be/eItctsXhlMY

Photograph a handwritten shop ledger page in Urdu, Roman Urdu or English, review every line, and get per-customer balances and polite WhatsApp reminders. Built for the Kiroween 2026 hackathon (Resurrection category) with Kiro.

## The problem

Small shops in Pakistan, such as kiryana stores, dairies and pharmacies, keep customer credit (udhaar) in a handwritten notebook called a khata. Bookkeeping apps were built to replace that notebook, but they did not serve these shopkeepers: they ask for a new habit and typed entries from people who are short on time and often read Urdu better than English. So the notebook stays, and its data stays on paper.

## Why Resurrection

Revenant Ledger does not ask the shopkeeper to stop writing. It keeps the paper habit and brings the khata's data back to life: a photo of the page becomes a digital ledger with balances, reminders and answers. The spooky touches (ink lifting off the page, a lantern glow on unclear lines) point the shopkeeper at what needs checking. They never hide information.

## What works

- **Photo import.** Upload one page or a batch of pages; each written line becomes a proposed entry (date, customer, item, amount, type).
- **Line-by-line review.** Each row shows a crop of the original line. Uncertain or unreadable fields get a lantern glow, and an unreadable field stays empty instead of being guessed. Nothing is saved until the shopkeeper confirms it.
- **Per-customer balances.** A balance is always the sum of confirmed entries, stored as integer paisa, with the oldest unpaid debt first.
- **Three languages.** The UI is in Urdu (right-to-left), Roman Urdu and English.
- **Polite WhatsApp reminders.** Drafts include a proof crop of the original khata line. The shopkeeper approves each reminder one at a time, and nothing is ever sent automatically. Sharing goes through a WhatsApp share link, with no paid API.
- **Voice or text questions.** For example "Ali ka kitna udhaar hai?". The browser turns speech into text, and the answer always comes from the ledger balances.
- **Audit report.** A report per page and per import for checking what was read.

## Real handwritten page test

`test_data/page5_real_handwritten.jpg` is a real page written with a pen by Shehar Bano. It was read live with `gemini-3.5-flash` on 3 Dec 2026. The reader output is in `test_data/page5_real_result_gemini-3.5-flash.json`, and the true lines are in `test_data/page5_real_ground_truth.json`.

- **32 of 32** date, customer, item and amount fields were correct across the 8 lines.
- That includes an Urdu-script name (حمزہ) and a crossed-out amount (1100 → 1200), which was read as 1200.
- The line marked "paid" was read as a payment (`jama`).
- The other 7 lines have no credit or payment marker on the page, so the reader marked their type as unclear instead of guessing. The shopkeeper sets it during review.

This is one page and one run. It shows the reader working on real handwriting; it is not an accuracy benchmark.

## Architecture

```mermaid
flowchart LR
  FE["React + Vite web app<br/>Urdu · Roman Urdu · English"] -->|JSON over HTTPS| API["FastAPI backend<br/>ledger · page review · reminders · questions"]
  API -->|read_page| GR["ghost_reader package<br/>(also the Kiro MCP Power)"]
  GR -->|primary model| G1["Gemini"]
  GR -.->|fallback model when busy or unavailable| G2["Gemini fallback"]
  API --> DB[("SQLite in dev<br/>PostgreSQL in prod")]
  API -.->|Gemini off or slow| QP["Offline query parser"]
  FE -->|shopkeeper corrects a field| API
  API -->|correction JSON| COR["backend/corrections/"]
  COR -->|promote-correction hook| REG["backend/tests/reader_regressions/<br/>test_reg_id.py"]
  REG -->|live regression test| GR
```

The backend imports `ghost_reader` as a Python package. The same package runs as the `ghost-reader-mcp` MCP server inside Kiro.

- **Why human review:** a handwriting reader can be wrong, and a wrong amount damages trust between a shopkeeper and a customer. So every row arrives as `proposed`, an unreadable field is `null` and marked unclear, and only the shopkeeper's confirmation turns a row into a ledger entry.
- **Why the lantern glow and crops:** uncertainty must be visible. Low-confidence and unclear fields glow, and every row sits next to a crop of the original line, so checking a line takes one look.
- **Why the offline query parser:** a question must still get an answer when Gemini is switched off, has no key or does not reply in time. Gemini only reads the intent of the question; the answer is always computed from the ledger.

## How we used Kiro

### Specs

Six specs in `.kiro/specs/`, each with requirements (or a bugfix document), a design and a task list. Every task is complete.

| Spec | What it covers | Tasks (top-level / total) |
| --- | --- | --- |
| `ledger-core` | FastAPI and SQLAlchemy data layer: customers, aliases, entries (proposed → confirmed), FIFO balances, audit records | 14 / 61 |
| `ghost-reader` | Standalone reader package: register schemas in YAML, Gemini reader, Urdu digit, money and date parsing, MCP server | 16 / 62 |
| `page-review` | Page photo → reviewable rows: upload, read, edit, confirm, reject, customer matching, imports and audit reports | 19 / 114 |
| `haunted-ui` | Mobile-first frontend in three languages: scan, review, customers, reminders, ask, reports, offline demo mode | 20 / 108 |
| `reminders-and-voice` | Reminder drafts with proof crops and one-at-a-time approval; text and voice questions with an offline parser | 15 / 87 |
| `demo-fixture-year-fix` | Bugfix spec: re-record the demo fixture so its dates resolve in 2026 | 4 / 12 |

Property-based tests (Hypothesis in Python, fast-check in TypeScript) name the spec property they check, for example `# Feature: ghost-reader, Property 7`.

### Steering

- `.kiro/steering/product.md` (always included): the product rules. Never invent a value, store money as integer paisa, a balance is the sum of its entries, customer data stays private, the UI is in Urdu and English with Urdu right-to-left, and spooky touches must help the user.
- `.kiro/steering/tech.md` (always included): the real stack (Vite + React + TypeScript, FastAPI, SQLAlchemy, ghost_reader, Gemini) and the conventions: ISO dates, the shop's time zone through `get_today()`, the `udhaar`/`jama` enum, per-field confidence, no secrets in the repo.
- `.kiro/steering/urdu-and-numbers.md` (included for reader, parsing, query and regression files): Urdu and Arabic-Indic digits, entry-type words in three languages, Urdu month names, and date and correction rules. The promote-correction script appends a rule here when the same digit mistake appears in 3 or more corrections.

### Hooks

- `.kiro/hooks/promote-correction.kiro.hook`: when a new reviewer correction appears in `backend/corrections/`, it runs `backend/scripts/promote_corrections.py`. The script copies the line crop and writes a regression test such as `backend/tests/reader_regressions/test_reg_5d1c7a02_3f4e_4b8a_9c11_0a7e2d6b9f01.py`. That is a live test: it feeds the crop to the reader and expects the corrected value, and it is skipped without `GEMINI_API_KEY`.
- `.kiro/hooks/ghost-reader-tests.kiro.hook`: when a file under `ghost_reader/src/` is saved, it runs the ghost_reader tests without live Gemini calls and summarises any failures.

### MCP Power

`ghost_reader/POWER/` packages the reader as a Kiro Power: `POWER.md` documents it and `mcp.json` defines the server. `.kiro/settings/mcp.json` registers `ghost-reader-mcp` for this workspace, with `GEMINI_API_KEY` passed as `${GEMINI_API_KEY}` and no secret in the file. The server's tools are `read_page`, `list_schemas` and `validate_schema`.

### Spec coding and vibe coding

The five features and the demo bugfix were built spec-first: requirements, then design, then tasks run one by one, with property tests tied to requirements. Smaller changes were made with direct prompts and no spec: the product rename, the logo and icons, and the deploy and input fixes. `KIRO_PROMPTS.md` records the prompts used to create the specs.

## Quick start

You need Python 3.12 and Node 24. The app does not load `.env` files, so set variables in your shell. `.env.example` lists the variable names; never commit values.

Backend, from `backend/`:

```
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/alembic upgrade head
.venv/bin/uvicorn app.main:app
```

The API runs at http://localhost:8000 (docs at `/docs`). Reading real photos needs `GEMINI_API_KEY` in the environment. Other names in `.env.example` include `DATABASE_URL`, `GHOST_READER_MODEL`, `GHOST_READER_FALLBACK_MODEL`, `CORS_ALLOW_ORIGINS`, `SHOP_TIMEZONE` and `APP_ACCESS_TOKEN`.

Frontend, from `frontend/`:

```
npm install
npm run dev
```

The app runs at http://localhost:3000 and calls the backend at http://localhost:8000 unless `VITE_API_URL` is set. For the offline demo with no backend and no key, run `VITE_DEMO_MODE=true npm run dev`.

Tests (no live Gemini calls):

```
cd frontend && npx vitest run
cd backend && .venv/bin/python -m pytest -m 'not live'
cd ghost_reader && ../backend/.venv/bin/python -m pytest -m 'not live'
```

## Deploying

The frontend deploys to Vercel (`frontend/vercel.json` sends every path to `index.html`), and the backend to Render.

### Backend on Render

Notes for running the page-review feature on Render (free tier).

- **Ephemeral disk.** The free disk is wiped on every restart, so files in `PAGE_IMAGE_DIR` and `CORRECTIONS_DIR` are lost. The database is durable. Corrections logs and regression tests are produced locally. To keep the files, mount a persistent disk and point both variables at it.
- **One worker.** Set `WEB_CONCURRENCY=1`. The import worker is a single in-process thread.
- **Python version.** Set `PYTHON_VERSION` to pin Python 3.12.
- **Service root.** Use the repository root, so `../ghost_reader` is visible to the backend install.
  - Build: `cd backend && pip install -r requirements.txt && alembic upgrade head`
  - Start: `cd backend && uvicorn app.main:app --host 0.0.0.0 --port $PORT --proxy-headers --forwarded-allow-ips='*'`
- **Rate limit and proxy headers.** The routes that call Gemini (upload page, read page, create import, resume import) allow 10 requests a minute per client IP and answer 429 with `Retry-After` after that. Render sits behind a proxy, so the start command needs `--proxy-headers --forwarded-allow-ips='*'`. Without these flags every request appears to come from the proxy, and all users share one limit.
- **Access token (optional).** `APP_ACCESS_TOKEN` stays unset for the public demo, which is a frontend build with `VITE_DEMO_MODE=true` and makes no Backend calls. When the variable is set, every route except `/health` needs an `X-Access-Token` header with the same value and returns 401 otherwise. The frontend never sends this header, so set the token only for direct API use (scripts, `/docs`), not behind a deployed frontend.
- **No authentication.** The app runs in single-shopkeeper mode. Do not expose it with data you want kept private.
- **CORS.** Set `CORS_ALLOW_ORIGINS` to the allowed frontend origins, comma separated. If unset it defaults to `http://localhost:3000`. Set the Vercel origin in the Render dashboard. An empty value allows no cross-origin request. `Content-Disposition` and `Content-Type` are exposed so the frontend can read the proof file name.
- **Urdu texts.** The Urdu message catalog texts were reviewed and approved by Shehar Bano, a native Urdu speaker.

New environment variable names (values go in the Render dashboard, never in the repo; see `.env.example`):

- `PAGE_IMAGE_DIR`
- `CORRECTIONS_DIR`
- `GHOST_READER_FALLBACK_MODEL`
- `READER_BUSY_RETRIES`
- `READER_BUSY_BACKOFF_SECONDS`
- `READER_TIMEOUT_SECONDS`
- `PAGE_REVIEW_RECOVER_ON_STARTUP`

### Reminders and voice questions

Reminders are drafted from fixed Urdu and Roman Urdu templates, edited by the shopkeeper, and approved one at a time. Questions arrive as text (the browser does speech recognition); Gemini reads the intent when available, and an offline parser is used otherwise. Answers always come from ledger balances.

Environment variable names (values go in the Render dashboard; see `.env.example`):

- `DEFAULT_COUNTRY_CODE`: country code for phone numbers that start with 0 (default `92`).
- `QUERY_USE_GEMINI`: `false` turns Gemini off for questions (default on).
- `QUERY_GEMINI_TIMEOUT_SECONDS`: wait for Gemini before using the offline parser (default 5).
- `GEMINI_QUERY_MODEL`: optional model override for questions.
- `CORS_ALLOW_ORIGINS`: allowed frontend origins (see above).

**Sharing.** The backend never sends a message. Approving a reminder returns a `wa.me` link, the message text and a proof image URL. On mobile the frontend calls `navigator.share` with the text and the PNG when the browser can share files. On desktop it opens the `wa.me` link, and the shopkeeper attaches the downloaded proof image by hand and presses send in WhatsApp.

## License
MIT. See [LICENSE](LICENSE).
