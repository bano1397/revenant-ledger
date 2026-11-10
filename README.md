# Ghost Khata 👻📒

The paper shop ledger (khata) rises from the dead. Photograph a handwritten page in Urdu, Roman Urdu or English, review every line, and get per-customer balances and polite WhatsApp reminders.

Built for the Kiroween 2026 hackathon (Resurrection category) using Kiro.

## Status
Work in progress.

## Page review deployment

Notes for running the page-review feature on Render (free tier).

- **Ephemeral disk.** The free disk is wiped on every restart, so files in `PAGE_IMAGE_DIR` and `CORRECTIONS_DIR` are lost. The database is durable. Corrections logs and regression tests are produced locally. To keep the files, mount a persistent disk and point both variables at it.
- **One worker.** Set `WEB_CONCURRENCY=1`. The import worker is a single in-process thread.
- **Python version.** Set `PYTHON_VERSION` to pin Python 3.12.
- **Service root.** Use the repository root, so `../ghost_reader` is visible to the backend install.
  - Build: `cd backend && pip install -r requirements.txt && alembic upgrade head`
  - Start: `cd backend && uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- **No authentication.** The app runs in single-shopkeeper mode. Do not expose it with data you want kept private.
- **No CORS yet.** No CORS settings are configured.
- **Urdu texts.** The Urdu message catalog texts are a draft, pending native review by Shehar Bano.

New environment variable names (values go in the Render dashboard, never in the repo; see `.env.example`):

- `PAGE_IMAGE_DIR`
- `CORRECTIONS_DIR`
- `GHOST_READER_FALLBACK_MODEL`
- `READER_BUSY_RETRIES`
- `READER_BUSY_BACKOFF_SECONDS`
- `READER_TIMEOUT_SECONDS`
- `PAGE_REVIEW_RECOVER_ON_STARTUP`

## How we used Kiro
_To be written as the build progresses._

## License
MIT. See [LICENSE](LICENSE).
