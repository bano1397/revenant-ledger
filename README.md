<p align="center">
  <img src="branding/revenant-logo-wordmark.png" alt="Revenant Ledger" width="640" />
</p>

<p align="center"><em>Old khata. New life.</em></p>

# Revenant Ledger 👻📒

Revenant Ledger — brings dead paper khata registers back to life.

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
  - Start: `cd backend && uvicorn app.main:app --host 0.0.0.0 --port $PORT --proxy-headers --forwarded-allow-ips='*'`
- **Rate limit and proxy headers.** The routes that call Gemini (upload page, read page, create import, resume import) allow 10 requests a minute per client IP and answer 429 with `Retry-After` after that. Render sits behind a proxy, so the start command needs `--proxy-headers --forwarded-allow-ips='*'`. Without these flags every request appears to come from the proxy, and all users share one limit.
- **Access token (optional).** `APP_ACCESS_TOKEN` stays unset for the public demo, which is a frontend build with `VITE_DEMO_MODE=true` and makes no Backend calls. When the variable is set, every route except `/health` needs an `X-Access-Token` header with the same value and returns 401 otherwise. The frontend never sends this header, so set the token only for direct API use (scripts, `/docs`), not behind a deployed frontend.
- **No authentication.** The app runs in single-shopkeeper mode. Do not expose it with data you want kept private.
- **CORS.** Set `CORS_ALLOW_ORIGINS` to the allowed frontend origins, comma separated. If unset it defaults to `http://localhost:3000`. Set the Vercel origin in the Render dashboard. An empty value allows no cross-origin request. `Content-Disposition` and `Content-Type` are exposed so the frontend can read the proof file name.
- **Urdu texts.** The Urdu message catalog texts are a draft, pending native review by Shehar Bano.

New environment variable names (values go in the Render dashboard, never in the repo; see `.env.example`):

- `PAGE_IMAGE_DIR`
- `CORRECTIONS_DIR`
- `GHOST_READER_FALLBACK_MODEL`
- `READER_BUSY_RETRIES`
- `READER_BUSY_BACKOFF_SECONDS`
- `READER_TIMEOUT_SECONDS`
- `PAGE_REVIEW_RECOVER_ON_STARTUP`

## Reminders and voice questions

Reminders are drafted from fixed Urdu and Roman Urdu templates, edited by the shopkeeper, and approved one at a time. Questions arrive as text (the browser does speech recognition); Gemini reads the intent when available, and an offline parser is used otherwise. Answers always come from ledger balances.

Environment variable names (values go in the Render dashboard; see `.env.example`):

- `DEFAULT_COUNTRY_CODE`: country code for phone numbers that start with 0 (default `92`).
- `QUERY_USE_GEMINI`: `false` turns Gemini off for questions (default on).
- `QUERY_GEMINI_TIMEOUT_SECONDS`: wait for Gemini before using the offline parser (default 5).
- `GEMINI_QUERY_MODEL`: optional model override for questions.
- `CORS_ALLOW_ORIGINS`: allowed frontend origins (see above).

**Sharing.** The backend never sends a message. Approving a reminder returns a `wa.me` link, the message text and a proof image URL. On mobile the frontend calls `navigator.share` with the text and the PNG when the browser can share files. On desktop it opens the `wa.me` link, and the shopkeeper attaches the downloaded proof image by hand and presses send in WhatsApp.

## How we used Kiro
_To be written as the build progresses._

## License
MIT. See [LICENSE](LICENSE).
