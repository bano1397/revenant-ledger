# What to paste into Kiro, step by step

Open this folder (`ghost-khata`) in Kiro IDE first: File → Open Folder.
The steering files in `.kiro/steering/` load automatically.

## Step 1: create the first spec (ledger core)

In the Kiro chat panel, choose **Spec** (not Vibe), then paste:

> Create a spec called `ledger-core` for the Ghost Khata backend (FastAPI + SQLAlchemy, see steering).
> Scope: customers, ledger entries and balances only — no photo reading yet.
> - A customer has a name (any script, including Urdu) and optional phone number.
> - An entry has date, customer, item text, amount in integer paisa, type `udhaar` or `jama`, confidence per field, optional notes and a source (manual or photo page id).
> - Balance of a customer = sum of udhaar minus sum of jama. Never stored separately.
> - API: create/list customers, add/edit/delete entries, get balances sorted by oldest unpaid udhaar first, monthly summary.
> - Validation: amount > 0, unknown type rejected, edits keep an audit trail.
> - Property-based tests with Hypothesis: balance always equals the sum of entries; adding then deleting an entry restores the balance; reordering entries never changes balances; no float money anywhere.
> Write requirements in EARS format.

Review Kiro's `requirements.md`, then let it generate `design.md` and `tasks.md`. Run the tasks one by one.

## Step 2: agent hooks

Ask Kiro (chat, Vibe):

> Create agent hooks: (1) when a Python file in `backend/` is saved, run `pytest -q` and report failures; (2) when a file in `.kiro/specs/` changes, update the README "How we used Kiro" section; (3) a PreCompact hook that saves a short progress note to `.kiro/progress.md`.

## Winning plan (approved 9 Nov 2026)
Order: finish ledger-core -> Step 3 -> 4 -> 5 -> 6 -> 7 -> 8. Each new spec: open a NEW Kiro chat, choose **Spec**, paste, review requirements, then design, then tasks. Run tasks one at a time, Autopilot OFF, commit after each task.

Tests always run with: `cd backend && DATABASE_URL=sqlite:///:memory: .venv/bin/python -m pytest -q`

## Step 3: spec `ghost-reader` (the reusable part, our 1st-prize angle)

> Create a spec called `ghost-reader`: a reusable Python package `ghost_reader/` (separate from the khata app) that reads ANY handwritten register page (shop khata, dairy milk book, school attendance, mosque donations) into structured rows.
> - Input: page image + a "register schema" YAML (column names, types: text/integer_money/date/enum, allowed enum values, language hints Urdu/Roman Urdu/English).
> - Uses Gemini 2.5 Flash vision (key from env GEMINI_API_KEY). Model call isolated behind an interface so tests use a fake reader.
> - Every cell returns value + confidence (high/medium/low) + bounding box of the line on the page (normalised 0..1), so the app can crop the original handwriting.
> - "AI suggests, human confirms": output rows are always status proposed; nothing is final without confirmation.
> - Arithmetic check: if the schema has a money column and the page has a written total, flag a mismatch.
> - Ship 2 example schemas: `khata.yaml` and `milk_register.yaml`.
> - Expose it as an MCP server `ghost-reader-mcp` (tools: read_page, list_schemas, validate_schema) packaged as a Kiro Power with POWER.md, so any Kiro user can install it.
> - Hypothesis property tests: schema validation never accepts a float for integer_money; bounding boxes always within 0..1; arithmetic check flags exactly when sum != written total.
> Write requirements in EARS format.

## Step 4: spec `page-review` (khata app uses ghost-reader)

> Create a spec called `page-review` for the Ghost Khata app. It uses the `ghost_reader` package with `khata.yaml` to turn a photo into proposed entries via ledger-core.
> - Upload photo -> proposed entries, each linked to its page image + bounding box.
> - Review API: list proposed entries for a page with crop URL, confirm/edit/reject each, confirm-all for high-confidence rows.
> - Customer name matching against existing customers and aliases (Urdu, Roman Urdu); unknown names suggest "new customer".
> - Old-register import: upload many past pages at once; produce an audit report per page: written total vs computed total, suspicious gaps (customer with udhaar but no jama for 60+ days), duplicate lines.
> - Corrections log: every time the shopkeeper edits a field the AI read, save {page, crop, ai_value, corrected_value} to `corrections/` as JSON.
> Write requirements in EARS format.

## Step 5: hook "corrections become tests" (Kiro inside the product)

In a normal Kiro chat (Vibe), paste:

> Create an agent hook: when a new JSON file appears in `backend/corrections/`, add it as a regression case to `backend/tests/reader_regressions/` (a pytest that feeds the crop to the reader and expects the corrected value, skipped when no GEMINI_API_KEY), and if the same kind of mistake appears 3+ times (e.g. Urdu 7 read as 2), append a rule to `.kiro/steering/urdu-and-numbers.md`. Report what was added.

## Step 6: spec `reminders-and-voice`

> Create a spec called `reminders-and-voice`:
> - For each customer with balance > 0, draft a polite reminder in Urdu or Roman Urdu (shopkeeper picks), showing amount, oldest unpaid date, and the cropped image of the original handwritten line as proof.
> - Send via a WhatsApp share link (wa.me with prefilled text; image downloaded by shopkeeper) - no paid API needed.
> - Voice/text question: "Ahmed ka kitna baqi hai?" -> answer from ledger-core balances. Speech-to-text in browser (Web Speech API).
> - Shopkeeper must approve every message before it is sent. No automatic sending.
> Write requirements in EARS format.

## Step 7: spec `haunted-ui` (frontend, the visual wow)

> Create a spec called `haunted-ui`: a mobile-first web frontend (React + Vite + Tailwind) for Ghost Khata.
> - Screens: camera/upload, review page, customers & balances, reminders, old-register audit report.
> - Signature effect: after upload, the handwritten ink "lifts off" the photo line by line and floats into ghostly entry cards (CSS/canvas animation, under 2 seconds, respects prefers-reduced-motion).
> - Low-confidence digits glow like a lantern until the shopkeeper confirms them.
> - Dark "haunted ledger" theme, paper texture, Urdu font (Noto Nastaliq Urdu), full RTL support.
> - Large buttons, works with no reading: icons + voice. Lighthouse accessibility >= 90.
> Write requirements in EARS format.

## Step 8: Kiro Crew + measured accuracy
- Kiro Crew nightly job: find overdue udhaar and draft reminders (shopkeeper approves in the morning).
- Shehar Bano writes 3 real khata pages by hand, photographs them, fills `test_data/ground_truth.json`, and we run `tools/day1_ocr_test.py` to get the real accuracy number for the video and README.

Keep every chat in Kiro (don't build parts in other tools), so the `.kiro` folder tells the true story.
