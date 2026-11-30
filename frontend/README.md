# Revenant Ledger Frontend

The Frontend is the phone-first web app for Revenant Ledger. The shopkeeper photographs a handwritten khata page, reviews every line before it is saved, sees per-customer balances (oldest debts first), prepares polite WhatsApp reminders, asks questions such as "Ali ka kitna udhaar hai?", and reads the old-register audit report. The UI is available in Urdu (right-to-left), Roman Urdu and English.

It is a single-page application. All data comes from the Revenant Ledger Backend (FastAPI) through its HTTP API. The Frontend stores no ledger data in the browser.

## Deviation from the workspace tech rule

The workspace `tech` rule names Next.js (App Router) for the frontend. For this spec the user explicitly chose **React + Vite + TypeScript + Tailwind CSS** instead of Next.js, and the Frontend follows that choice. Vitest and React Testing Library are used for component tests, as the tech rule states Vitest for the frontend. Playwright is added for one end-to-end test.

Because the app is a static single-page application, the Backend needs no server-side rendering support.

## Requirements

- Node.js 24 (tested with v24.18.0) and npm.
- The Backend virtual environment at `backend/.venv` (Python 3.12) for `check:contract` and for re-recording the demo fixture. Create it from the repository root with `python3.12 -m venv backend/.venv` and install `backend/requirements.txt`.
- For `test:e2e` and `lighthouse`: the Playwright Chromium browser. Both scripts run `playwright install chromium` themselves when it is missing (this needs network access once). The Lighthouse script uses a system Chrome when present and otherwise the Playwright Chromium.

## Commands

Run these in `frontend/` after `npm install`.

| Command | What it does |
| --- | --- |
| `npm run dev` | Vite dev server on `http://localhost:3000` (strict port). |
| `npm run build` | Type check (`tsc --noEmit`) and production build into `dist/`. |
| `npm run preview` | Serve `dist/` on `http://localhost:3000`. |
| `npm test` | Run the Vitest suite once and exit. |
| `npm run test:e2e` | Start the Mock_Backend on port 8787 and the built app on port 3000, run the Playwright happy-path test, then stop both. |
| `npm run lighthouse` | Build, serve with the Mock_Backend, and run Lighthouse (accessibility only, mobile 360x640) on 7 routes in Urdu and English (14 runs). Exits non-zero if any score is below 90. |
| `npm run check:contract` | Check the demo fixture against the Backend schemas, using `../backend/.venv/bin/python`. |

The dev server and preview use port 3000 because the Backend's default CORS origin is `http://localhost:3000`.

## Environment variables

Copy `.env.example` to `.env.local` and fill in values. The file lists variable names only. The Frontend reads no API key or other secret; the Gemini key belongs to the Backend.

| Variable | Meaning |
| --- | --- |
| `VITE_API_URL` | Base URL of the Backend, for example `https://api.example.com`. When unset, empty or only whitespace, the Frontend uses `http://localhost:8000`. One trailing `/` is removed. |
| `VITE_DEMO_MODE` | `true` builds a demo-only app (see Demo Mode). Any other value, including `True`, `1` or `true ` with a trailing space, leaves Demo Mode off at start. The default in `.env.example` is `false`. |

Both values are read at build time by Vite.

## Demo Mode

Demo Mode shows the whole app on a recorded sample page without contacting any server.

- The Camera/Upload screen always shows a secondary button **"Try with sample page"**. Pressing it turns Demo Mode on and opens the Page Review screen of the sample page.
- While Demo Mode is on, every API call is answered by a local Demo_Adapter from the Demo_Fixture (`src/demo/fixtures/demo-fixture.json` and the images in `src/demo/assets/`). The app sends 0 network requests to the Backend or any other host.
- Every screen shows a "Demo" badge, the page title starts with "Demo", and the data screens state that the data is a recorded sample. Changes (edits, confirms, reminder approvals) live in memory only and are discarded on "Exit demo" or reload. "Send on WhatsApp" opens an in-app dialog that says "Demo: nothing was sent".
- With `VITE_DEMO_MODE=true` at build time, the app starts in Demo Mode, and the "Exit demo" button is replaced by a note that this is a demo build.
- If the fixture fails validation when Demo Mode starts, the app shows an error, turns Demo Mode off and keeps the photo buttons usable.

### Fixture source labels

The fixture records where its reader output came from:

- `source: "live_gemini"`, label "live Gemini read": the Backend read the sample photo with Gemini.
- `source: "sample_data"`, label "sample data": the live read failed, so the Backend ran with the fake reader of its own test suite on `test_data/page3_english.png`, using the existing recorded output in `test_data/day1_results*.json`.

A `sample_data` fixture is never labelled as a live read. The current fixture is `sample_data`, recorded on 2026-11-11.

### Re-recording the fixture

Run from the repository root with the Backend virtual environment:

```sh
backend/.venv/bin/python frontend/scripts/record-demo-fixture.py \
    --photo test_data/page3_english.png --yes-fictional
```

- The script starts the real Backend in-process with a temporary SQLite database, so the real database is never touched.
- It first tries a live Gemini read. The key is read only from the `GEMINI_API_KEY` environment variable and is never written to the fixture, a header dump or a log.
- **Fallback:** if the live read fails (no key, not configured, busy, rate limited, unavailable, timeout), the script reruns the same real Backend with the fake reader on `test_data/page3_english.png` and labels the fixture `sample_data` / "sample data". It writes no value of its own; every value in the fixture is a Backend response.
- `--sample-only` skips the live read. `--dry-check <fixture>` validates an existing fixture without recording.
- `--yes-fictional` confirms that the photo shows only fictional names and no real phone number. The demo customer phone is the placeholder `0000000000`.

After recording, run `npm run check:contract` and `npm test` in `frontend/`. Do not edit fixture values by hand.

## Content-Security-Policy

Every script, style, font and image is served from the Frontend's own origin. The only network destination is the API base URL. A matching policy, with `connect-src` listing only the API base URL (replace `https://api.example.com` with your `VITE_API_URL`):

```http
Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self' blob: data:; media-src 'self' blob:; connect-src https://api.example.com; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'
```

Or as a meta tag in `index.html`:

```html
<meta http-equiv="Content-Security-Policy" content="default-src 'self'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self' blob: data:; media-src 'self' blob:; connect-src https://api.example.com; object-src 'none'; base-uri 'self'; form-action 'self'">
```

`blob:` in `img-src` is needed for page photos, crops and proof images, which the app shows from Blob object URLs. Opening `https://wa.me` happens as a link navigation after a tap, so it is not a `connect-src` entry.

## SPA fallback on static hosts

The app uses client-side routes (`/pages/:pageId`, `/customers`, `/customers/:customerId`, `/reminders`, `/reminders/:reminderId`, `/ask`, `/reports`, `/privacy`). A static host must serve `index.html` for any unknown path, so that opening or reloading a route URL works. `vite dev` and `vite preview` already do this.

On Vercel, add `frontend/vercel.json`:

```json
{
  "rewrites": [{ "source": "/(.*)", "destination": "/index.html" }]
}
```

Vercel serves real files in `dist/` (scripts, fonts, images) before applying the rewrite. Other hosts need the equivalent setting, for example a `/* /index.html 200` rule on Netlify.

## CORS

The Backend allows the origin `http://localhost:3000` by default (set `CORS_ALLOW_ORIGINS` on the Backend for a deployed origin) and allows only the request header `Content-Type`. The Frontend therefore sends no custom request header. The Backend exposes only `Content-Disposition` and `Content-Type` to the browser, so the Frontend reads `retry_after_seconds` from the error body, not from a `Retry-After` header.

## Privacy

- No analytics, telemetry, tracking, error reporting or advertising code.
- Network requests go only to the API base URL. A `https://wa.me` link or the device share sheet opens only after the shopkeeper taps it.
- `localStorage` holds only three items: the language, the "Urdu digits" option and the acceptance of the voice notice. No customer name, amount, phone number, message, question, answer or image is stored in the browser or written to the console.
- Blob URLs for photos, crops and proof images are revoked when the screen that created them unmounts.
- The privacy page (in Urdu, Roman Urdu and English) lists what leaves the phone: requests to the Ledger server, the page photo the server sends to the vision model, the WhatsApp link the shopkeeper opens, and the browser's speech service when voice is used.
- In Demo Mode the app sends no data anywhere.

## Lighthouse accessibility scores

Measured on 2026-11-11 with `npm run lighthouse` (accessibility category only, mobile profile 360x640 with an Android user agent, Mock_Backend on port 8787, preview on port 3000).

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

## Attribution

- Font: Noto Nastaliq Urdu, copyright The Noto Project Authors.
- Licence: SIL Open Font License 1.1. The full text is in `public/fonts/OFL.txt`.
- Source: https://fonts.google.com/noto/specimen/Noto+Nastaliq+Urdu (source repository: https://github.com/notofonts/nastaliq, licence text from https://github.com/google/fonts/tree/main/ofl/notonastaliqurdu).
- Subset: the Google Fonts CSS lists `arabic`, `latin-ext` and `latin` subsets. We chose the `arabic` subset (variable weight 400 to 700), saved as `public/fonts/NotoNastaliqUrdu-Variable.woff2`.
- The file is served from our own origin. Nothing is loaded from a third-party host at runtime.
