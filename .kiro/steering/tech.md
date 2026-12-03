---
inclusion: always
---

# Tech stack

- Frontend (`frontend/`): Vite 8 + React 19 + TypeScript, Tailwind CSS 3, React Router 7, zod for response schemas, lucide-react icons. A single-page app deployed on Vercel (`frontend/vercel.json` rewrites every path to `index.html`). Build-time variables: `VITE_API_URL` (Backend URL) and `VITE_DEMO_MODE` (`true` for the offline demo).
- Backend (`backend/`): Python 3.12 + FastAPI, SQLAlchemy 2.x with Alembic migrations, Pydantic 2. Runs with uvicorn on Render (free tier, one worker). `GET /health` is the liveness check.
- Database: SQLite for development and tests, PostgreSQL in production (`psycopg2-binary`).
- Reader (`ghost_reader/`): a standalone Python package and MCP server (`ghost-reader-mcp`) that reads ledger photos with the Google Gemini API (`google-genai`). The Backend installs it with `-e ../ghost_reader`. The API key comes from the environment variable `GEMINI_API_KEY`; never hard-code it or commit it.
- Tests:
  - Backend and ghost_reader: pytest + Hypothesis (property-based tests). Tests marked `live` call the real Gemini API and are skipped without a key; CI runs `-m 'not live'`.
  - Frontend: Vitest + fast-check + Testing Library (jsdom), vitest-axe for accessibility; Playwright for end-to-end (`npm run test:e2e`); `npm run check:contract` compares fixtures with the Backend models.
- CI: `.github/workflows/ci.yml` runs the three suites on push and pull request, with no secrets.

## Conventions
- Money: integer paisa (`amount_paisa: int`). Convert to rupees only for display.
- Dates: ISO 8601 (`YYYY-MM-DD`). Parse Urdu numerals (۰۱۲۳۴۵۶۷۸۹) and month names (نومبر) into ISO dates.
- "Today" is the shop's date in `SHOP_TIMEZONE` (default `Asia/Karachi`), through `get_today()`; never call `date.today()` in a router.
- Entry type is an enum: `udhaar` (credit given, increases balance) or `jama` (payment received, decreases balance).
- Every API response from the vision step includes a `confidence` per field: `high`, `medium` or `low`.
- Keep functions small and typed. Pydantic models for every request and response.
- No secrets in the repo. `.env.example` lists variable names, plus non-secret defaults only where noted.
