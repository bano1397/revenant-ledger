---
inclusion: always
---

# Tech stack

- Frontend: Next.js (App Router) + TypeScript + Tailwind CSS. Deployed on Vercel.
- Backend: Python 3.12 + FastAPI. Deployed on Render (free tier).
- Database: SQLite for development, PostgreSQL in production (SQLAlchemy 2.x).
- Vision / language model: Google Gemini API (vision) for reading ledger photos. The API key comes from the environment variable `GEMINI_API_KEY`; never hard-code it or commit it.
- Tests: pytest + Hypothesis (property-based tests) for the backend; Vitest for the frontend.

## Conventions
- Money: integer paisa (`amount_paisa: int`). Convert to rupees only for display.
- Dates: ISO 8601 (`YYYY-MM-DD`). Parse Urdu numerals (۰۱۲۳۴۵۶۷۸۹) and month names (نومبر) into ISO dates.
- Entry type is an enum: `udhaar` (credit given, increases balance) or `jama` (payment received, decreases balance).
- Every API response from the vision step includes a `confidence` per field: `high`, `medium` or `low`.
- Keep functions small and typed. Pydantic models for every request and response.
- No secrets in the repo. `.env.example` lists variable names only.
