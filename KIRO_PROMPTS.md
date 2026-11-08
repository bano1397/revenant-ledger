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

## Later steps (we'll add these as we go)
- Spec 2: `page-reader` (photo → entries with review screen), using the day-1 test results.
- Spec 3: `reminders-and-voice`.
- Custom MCP server `khata-mcp` packaged as a Kiro Power.
- Kiro Crew nightly job: find overdue udhaar and draft reminders.

Keep every chat in Kiro (don't build parts in other tools), so the `.kiro` folder tells the true story.
