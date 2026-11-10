# Design Document: page-review

## Overview

page-review is the backend slice that turns a photo of a handwritten khata page into reviewable rows and, only after the shopkeeper confirms a row, into a ledger-core Confirmed_Entry. It sits between two things that already exist:

- **ghost_reader** (`ghost_reader/src/ghost_reader`): `read_page(image, schema, reader, year)` returns a `ReadResult` of `ProposedRow`s with per-cell confidence, bounding boxes and an optional arithmetic flag. One attempt per call, no retry, no I/O.
- **ledger-core** (`backend/app`): Customers, Aliases, Entries, Balances and the append-only Audit_Record, all implemented and all tests passing (every task in `ledger-core/tasks.md` is checked).

page-review adds new routers, services and models (listed under Module layout) plus four new tables. It never writes a Balance, never creates an Entry before confirmation, and never invents a value: a field the reader could not read stays `null` until the shopkeeper supplies it.

Key design decisions, each explained in the sections below:

1. **A Page_Row is not an Entry.** Ledger-core requires `customer_id` and a positive amount, so an unreadable line cannot be an Entry. The Page_Row holds the review state; the Entry is created and confirmed in one transaction on confirm.
2. **Per-field columns on `page_rows`** (AI value, current value, confidence, unclear, raw text, edited) rather than a JSON blob, so eligibility, audit analysis and money stay typed and queryable.
3. **Reader_Gateway owns retry and fallback** behind two injectable seams (`ReaderFactory`, `Sleeper`). Tests never sleep and never touch the network.
4. **Imports run on a single in-process worker thread fed by the database.** Page status is the queue, a conditional `UPDATE` is the claim, and a startup hook requeues interrupted work. No Redis, no second Render service.
5. **Existing ledger-core code is extended, not duplicated.** Entry and customer logic moves out of the routers into service functions that the routers and page-review both call. Router behaviour and every existing test stay unchanged.
6. **Pure cores for everything testable by property**: Name_Key and scoring, crop geometry, row rules, audit analysis, retry/fallback sequencing. I/O sits at the edges.

### Research notes

| Topic | Finding | Effect on the design |
| --- | --- | --- |
| Multipart uploads | FastAPI needs `python-multipart` for `File`/`Form` parameters, and a path operation cannot mix multipart `File`/`Form` fields with a JSON body ([FastAPI request files](https://fastapi.tiangolo.com/tutorial/request-files), [forms and files](https://github.com/fastapi/fastapi/blob/master/docs/en/docs/tutorial/request-forms-and-files.md)). A dry-run `pip install --dry-run -e ../ghost_reader python-multipart==0.0.33 Pillow==12.3.0` into `backend/.venv` resolved with no change to the pinned `fastapi`, `starlette` or `pydantic`. | `POST /pages` and `POST /imports` take `File` and `Form` fields only. `year`, `page_number`, `allow_duplicate` are declared as optional `str` form fields and validated by hand, so the error codes `INVALID_YEAR` and `INVALID_PAGE_NUMBER` are exact. |
| Upload size | Starlette parses the whole multipart body (spooling large parts to a temp file) before the endpoint runs, so an endpoint check cannot stop a huge upload early. | A small pure-ASGI `BodySizeLimitMiddleware` rejects on `Content-Length` before parsing. The endpoint still enforces the exact byte limits for requests without a usable `Content-Length`. |
| Sync reader in an async app | Plain `def` endpoints run in AnyIO's worker threadpool, so blocking calls do not stall the event loop. Every existing ledger-core endpoint is a `def`. | All page-review endpoints are `def`. `ghost_reader.read_page`, Pillow, SQLAlchemy sessions and file I/O run in the threadpool with no `run_in_threadpool` wrapper. The one long call (a 60 s reader timeout, up to 4 attempts, 8 s of backoff) holds one thread. |
| Pillow | `Image.crop`, `Image.resize(..., Image.Resampling.LANCZOS)` and `save(format="PNG")` cover everything. PNG cannot store CMYK, so such crops are converted to RGB. Pillow is already a `ghost_reader` dependency (`pillow>=10,<13`) and `ghost_reader/.venv` has 12.3.0. | `Pillow==12.3.0` is pinned in the backend too, because `cropping.py` imports it directly. |
| SQLAlchemy 2.x | Existing models use the declarative `Column(...)` style on `app.database.Base`, `String` UUID primary keys, and synchronous `Session`. `sqlalchemy.JSON` works on SQLite and PostgreSQL. A JSON column does not track in-place mutation. | New models use the same style. JSON columns (`warnings`, `models_tried`, `rejected_files`, report payload) are always reassigned, never mutated in place. Status columns are `String` plus `CheckConstraint`, not `SAEnum`, so adding a status later needs no PostgreSQL `ALTER TYPE`. |
| Background work on Render free | Free web services run one instance, keep a filesystem that is lost on restart and redeploy, and spin down after a period without inbound requests. These are Render's published free-tier limits as I know them; confirm against the current Render docs before relying on them. | Work state lives in the database, the worker is restart-safe, and a client that polls `GET /imports/{id}` keeps the instance awake. Local `PAGE_IMAGE_DIR` and `CORRECTIONS_DIR` are lost on Render free (accepted for the hosted demo; see Packaging and Deployment, Storage durability). |

### Background processing options for old-register import

| Option | Works on Render free? | Restart-safe? | Strict one-page-at-a-time? | Verdict |
| --- | --- | --- | --- | --- |
| FastAPI `BackgroundTasks` per request | Yes | No: the task is lost with the process and nothing re-finds the pages | No: two imports run two tasks in parallel | Used only to call `runner.kick()` after the 202 is sent |
| **DB-backed queue + one worker thread (chosen)** | Yes, no extra infra | Yes: `queued` and `reading` are in the table, startup requeues them | Yes: one drain loop per process, guarded by a lock | **Chosen** |
| Celery / RQ / arq | No: needs Redis and a worker process | Yes | Yes | Rejected: extra paid infra |
| Separate Render background worker | No: paid | Yes | Yes | Rejected: paid |

Tradeoffs of the chosen option, stated plainly:

- The worker is a daemon thread in the web process. When Render restarts or spins down the process, the in-flight page is interrupted; startup recovery sets it back to `queued`, and `POST /imports/{id}/resume` covers the case where nobody restarts the process.
- It shares CPU (GIL) with request handling. The work is network-bound (Gemini) plus small Pillow decodes, so contention is acceptable for single-shopkeeper use.
- It assumes one web process. With several uvicorn workers, each would run a drain loop and the conditional claim keeps them correct, but startup recovery would requeue a page another process is still reading. Deployment must use one worker (`WEB_CONCURRENCY=1`, the Render free default).
- Throughput is one page at a time by design: it respects Gemini quota and keeps the busy/backoff behaviour simple.

### What already exists and what is missing

| Area | Exists in `backend/app` | Missing for page-review |
| --- | --- | --- |
| Customers, aliases, entries, balances, summary, audit read | Routers `customers`, `entries`, `balances`, `summary`, `audit`; `services/balance.py`, `services/audit_writer.py` | Nothing to rebuild |
| Entry create and confirm rules | Inline in `routers/entries.py` with `db.commit()` inside the handler | Service functions that do not commit (`services/entry_service.py`) |
| Customer and alias create rules | Inline in `routers/customers.py` with commit | Service functions (`services/customer_service.py`) |
| Error shape | `app_error(status, code, message)` and a handler that keeps only `error_code` and `message` | Pass-through of `message_ur`, `page_id`, `retry_after_seconds`, `missing_fields`; headers on `app_error` |
| Alembic | One revision `d376991b72f7` (ledger-core). `env.py` imports `app.models` and uses batch mode on SQLite | Second revision for the four new tables |
| Test fixtures | `tests/conftest.py`: in-memory SQLite with `StaticPool`, one shared session, `get_db` override, Hypothesis profile (500 examples, no deadline) | Network guard, env scrubbing, `--basetemp`, reader/sleeper/runner fixtures |
| Dependencies | `requirements.txt` has FastAPI, SQLAlchemy, Alembic, Pydantic, Hypothesis, httpx, no Pillow, no `python-multipart`, no `ghost_reader`. The `backend/.venv` is Python 3.14 and has none of the three | Three additions (pinned) |
| ghost_reader | `read_page`, `FakeReader`, `GeminiReader(model=...)`, `prepare_image`, `parse_date_text`, `normalise_digits`; `classify_error` maps only 408/504/429/401/403/timeouts/else `network` | 503 to `busy`, 404 to `model_unavailable`; root exports for helpers the backend needs |

### Where the real code differs from what the requirements assumed

1. **No entry service functions exist.** The requirements say Requirement 3 reuses ledger-core "service functions". Today the create and confirm rules live inside `routers/entries.py` and commit inside the handler. They must be extracted first (see Changes Outside This Spec's New Modules).
2. **The duplicate key includes `source`.** The partial unique index `uq_confirmed_photo_entry` is on `(customer_id, amount_paisa, entry_type, entry_date, source)` where `status = 'confirmed' AND source LIKE 'page:%'`, and `_find_confirmed_duplicate` filters on `source` too. Each Page_Row has its own Source, so `DUPLICATE_ENTRY` on confirm can only fire when an Entry with the same Source string is already confirmed (a hand-made `page:<id>:row<n>` Entry, or a race). The informational `duplicate_of_entry_ids` (Requirement 3, criterion 5) therefore uses its own broader query that ignores `source`. Tests create the conflict by posting a `page:` Entry through `/entries`.
3. **`unconfirm` leaves the row `confirmed`.** Ledger-core's `unconfirm` flips the Entry back to `proposed`; the Page_Row stays `confirmed` and reports `entry_status` (matches Requirement 3, criterion 34).
4. **The error handler drops extra keys.** It rebuilds the body from `error_code` and `message` only, so `Retry-After` works (the handler already forwards `exc.headers`) but `retry_after_seconds`, `page_id`, `message_ur` and `missing_fields` are lost.
5. **`app_error` has no `headers` or extra parameters**, and `AuditRecord.record_type` and `action_type` are free strings, so new audit types need no migration.
6. **Test sessions are shared.** The `client` fixture overrides `get_db` with one session. A background worker that opens its own `SessionLocal` would hit a different (empty) in-memory engine. The worker therefore receives a session factory through a dependency, and tests pass a factory over the same engine.
7. **Complete_Row cannot be the base set of the Audit_Report.** A Complete_Row requires a resolved Customer_Link, but a freshly imported page has mostly unlinked rows, and the Customer_Key fallback (`name:<Name_Key>`) exists only for unlinked rows. The design uses an "Auditable_Row" (date, amount and type valid, customer text readable or linked) for the report. This is one predicate and is listed in Decisions Needing User Review.
8. **Requirement 5, criteria 14 and 16 conflict** when a batch is `processing` and holds a `pending_read` page that is not stale. The design follows criterion 14 (resume requeues it) and returns `IMPORT_IN_PROGRESS` only when nothing can be requeued.
9. **Requirement 1, criterion 27 versus the transaction rule.** The `page.create` Audit_Record must carry `model_used`, `fallback_used` and `models_tried`, which exist only after a successful read, but the Page is committed before the read. The design writes `page.upload` (shopkeeper) in the upload transaction and `page.create` (shopkeeper) in the transaction that creates the rows.
10. **The backend venv is Python 3.14**, while `pyproject.toml` says `>=3.12` and the tech rule says 3.12. Both work; the Render build should pin `PYTHON_VERSION` to a 3.12 patch release.

---

## Architecture

### Component diagram

```mermaid
flowchart TB
    Client["Client (frontend or curl)"]

    subgraph API["FastAPI app (backend/app)"]
        MW["middleware.py<br/>BodySizeLimitMiddleware"]
        RP["routers/pages.py"]
        RI["routers/imports.py"]
        RM["routers/matches.py"]
        RL["Existing ledger-core routers<br/>customers, entries, balances, summary, audit"]
    end

    subgraph SVC["Services"]
        PS["page_service.py<br/>upload, read, persist rows, list"]
        RS["row_service.py<br/>edit, confirm, reject, restore, link, confirm-all"]
        IS["import_service.py<br/>batch, ImportRunner, recovery"]
        RG["reader_gateway.py<br/>retry, fallback, error mapping"]
        NM["name_matcher.py<br/>Name_Key, scoring, status"]
        RR["row_rules.py<br/>missing fields, eligibility, edit validation"]
        CR["cropping.py<br/>rect, render PNG"]
        AR["audit_report.py<br/>totals, gaps, duplicates"]
        CL["corrections_logger.py"]
        MSG["messages.py<br/>Message_Catalog en/ur"]
        ES["entry_service.py and customer_service.py<br/>extracted from ledger-core routers"]
        AW["audit_writer.py (existing)"]
        BAL["balance.py (existing)"]
    end

    subgraph STORES["Storage"]
        DB[("SQLite dev / PostgreSQL prod<br/>pages, page_rows, import_batches, audit_reports<br/>plus ledger-core tables")]
        IMG["image_store.py<br/>LocalImageStore PAGE_IMAGE_DIR"]
        COR["CORRECTIONS_DIR<br/>uuid.json + uuid.png"]
    end

    subgraph GR["ghost_reader package"]
        RP2["read_page, load_bundled_schema,<br/>prepare_image, parse_date_text"]
        GEM["GeminiReader(model=...)"]
        FAKE["FakeReader (tests)"]
    end

    Gemini["Gemini API"]

    Client --> MW --> RP
    MW --> RI
    Client --> RM
    Client --> RL
    RP --> PS
    RP --> RS
    RI --> IS
    RM --> NM
    PS --> RG
    IS --> RG
    IS --> PS
    IS --> AR
    RG --> RP2
    RP2 --> GEM
    RP2 -.tests.-> FAKE
    GEM --> Gemini
    PS --> IMG
    PS --> DB
    RS --> RR
    RS --> NM
    RS --> CR
    RS --> CL
    RS --> ES
    RS --> AW
    ES --> AW
    CR --> IMG
    CL --> COR
    AR --> NM
    AR --> DB
    RL --> ES
    BAL --> DB
```

Rules that keep the graph acyclic: routers call services only; `row_rules`, `name_matcher`, `cropping` (geometry part) and `audit_report` (analysis part) are pure and import nothing from `routers`; `ghost_reader` never imports `app`.

### Module layout under `backend/app`

New files are marked `+`, changed files `~`, untouched files are omitted.

```text
backend/
  pyproject.toml                  ~ addopts adds --basetemp=.pytest_tmp; dependencies block
  requirements.txt                ~ -e ../ghost_reader, python-multipart, Pillow
  .env.example                    ~ PAGE_IMAGE_DIR, CORRECTIONS_DIR, retry settings, fallback model
  alembic/versions/
    <rev>_page_review_tables.py   + creates 4 tables, down_revision d376991b72f7
  app/
    main.py                       ~ lifespan, 3 routers, middleware, handler pass-through
    errors.py                     ~ app_error gains extra and headers (backward compatible)
    config.py                     + Settings dataclass, get_settings(), constants
    dependencies.py               + DI providers (settings, store, factory, sleeper, runner, logger)
    middleware.py                 + BodySizeLimitMiddleware
    models/
      __init__.py                 ~ registers the four new models
      _ids.py                     + new_id(), utcnow() shared by the new models
      page.py                     + Page
      page_row.py                 + PageRow
      import_batch.py             + ImportBatch
      audit_report.py             + AuditReportRow
    schemas/
      page_review.py              + enums, FieldState, PageRowRead, PageRead, requests, Paginated
      imports.py                  + ImportRead, RejectedFile, AuditReportRead
    routers/
      pages.py                    + /pages endpoints (upload, read, image, rows, crop, customer, confirm-all, report)
      imports.py                  + /imports endpoints
      matches.py                  + GET /customer-matches
      entries.py                  ~ calls entry_service (no behaviour change)
      customers.py                ~ calls customer_service (no behaviour change)
    services/
      entry_service.py            + create_entry_record, confirm_entry_record, snapshot, validate_iso_date
      customer_service.py         + create_customer_record, create_alias_record
      page_service.py             + upload, read, persist, queries, page status
      row_service.py              + edit, confirm, confirm_all, reject, restore, link, create_new
      import_service.py           + create_batch, ImportRunner, drain, recover, resume
      reader_gateway.py           + ReaderGateway, ReadOutcome, error table
      image_store.py              + ImageStore protocol, LocalImageStore
      cropping.py                 + compute_crop_rect, render_crop
      name_matcher.py             + name_key, score, match
      row_rules.py                + missing_fields, is_complete, is_eligible, validate_patch
      audit_report.py             + build_reports (pure), generate_for_batch (DB)
      corrections_logger.py       + CorrectionsLogger
      messages.py                 + ErrorCode, CATALOG, page_error, notice
  tests/                          see Testing Strategy
```

### Upload sequence (busy retry and fallback)

```mermaid
sequenceDiagram
    participant C as Client
    participant R as routers/pages.py
    participant S as page_service
    participant I as Image_Store
    participant D as Database
    participant G as Reader_Gateway
    participant F as ReaderFactory

    C->>R: POST /pages (file, year, page_number)
    R->>S: upload_page
    S->>S: validate year and page_number, prepare_image, sha256
    S->>D: look up digest
    S->>I: save orientation-corrected bytes
    S->>D: insert Page pending_read, audit page.upload, commit
    S->>D: claim pending_read to reading, commit
    S->>G: read(image, year)
    loop primary model, at most 3 attempts
        G->>F: factory(None)
        F-->>G: reader
        G->>G: read_page(...)
        alt ReadError busy and retries left
            G->>G: sleeper(2) then sleeper(6)
        else ReadError model_unavailable
            G->>G: stop retrying the primary at once
        end
    end
    opt primary busy after retries, or model_unavailable on ANY primary attempt, and fallback set and different
        G->>F: factory(fallback model)
        G->>G: one attempt, no wait
    end
    G-->>S: ReadSuccess or ReadFailure
    alt success
        S->>D: rows, page.create, page_row.create audits, page status, one commit
        S-->>R: Page with rows
        R-->>C: 201
    else failure
        S->>D: status pending_read, last_error_code, models_tried, read_attempts, commit
        S-->>R: raise page_error
        R-->>C: 503 READER_BUSY, Retry-After 60, page_id in body
    end
```

The commit before the reader call is what keeps the photo recoverable. No database transaction is open while the reader runs.

### Confirm sequence

```mermaid
sequenceDiagram
    participant C as Client
    participant R as routers/pages.py
    participant RS as row_service
    participant D as Database
    participant ES as entry_service
    participant AW as audit_writer

    C->>R: POST /pages/{pid}/rows/{rid}/confirm
    R->>RS: confirm_row
    RS->>D: SELECT row FOR UPDATE (no-op on SQLite)
    RS->>RS: status check, missing_fields, load customer
    alt not proposed, incomplete or customer missing
        RS-->>C: 409 ROW_ALREADY_* or 422 ROW_INCOMPLETE or 404 CUSTOMER_NOT_FOUND
    else ok
        RS->>ES: create_entry_record(source = page:pid:rowN, proposed)
        ES->>AW: entry.create
        RS->>ES: confirm_entry_record
        ES->>D: duplicate check, flush
        ES->>AW: entry.confirm
        RS->>D: row.status = confirmed, row.entry_id
        RS->>AW: page_row.confirm
        RS->>RS: recompute page status
        alt ES raised DUPLICATE_ENTRY or flush failed
            RS->>D: rollback (no Entry, no audit, row stays proposed)
            RS-->>C: 409 DUPLICATE_ENTRY
        else
            RS->>D: commit
            RS-->>C: 200 Page_Row
        end
    end
```

### Import and audit flow

```mermaid
flowchart TD
    A["POST /imports files, year"] --> B{"count > 30?"}
    B -- yes --> E1["422 TOO_MANY_PAGES"]
    B -- no --> C["for each file: read bounded bytes,<br/>validate, sha256 dedupe, store"]
    C --> T{"total bytes > 100 MiB?"}
    T -- yes --> E2["delete stored files, 413 IMPORT_TOO_LARGE"]
    T -- no --> V{"any valid file?"}
    V -- no --> E3["422 NO_VALID_PAGES + rejected_files"]
    V -- yes --> D["insert batch + Pages queued<br/>audits import.create, page.upload, commit"]
    D --> R202["202 batch + rejected_files"]
    D --> K["BackgroundTasks: runner.kick"]
    K --> W["drain loop (one thread)"]
    W --> Q{"claim oldest queued page<br/>UPDATE ... WHERE status = queued"}
    Q -- none --> END["idle"]
    Q -- claimed --> RD["gateway.read (retry + fallback)"]
    RD -- success --> OK["rows + audits, page ready_for_review or reviewed"]
    RD -- failure --> PR["page pending_read + last_error_code, photo kept"]
    OK --> F{"batch has queued or reading?"}
    PR --> F
    F -- yes --> Q
    F -- no --> G["generate Audit_Reports for the batch<br/>read pages: analysis; other pages: not_read"]
    G --> Q
    X["POST /imports/id/resume"] --> Y["pending_read and stale reading -> queued"] --> K
    S["process start (lifespan)"] --> Z["recover: reading -> queued (import) or pending_read (single)"] --> K
```

### Concurrency and transaction rules

- Every endpoint is a `def` and gets one `Session` from `get_db`. Services never open a session except the worker, which opens short ones from the injected session factory.
- A reader call never runs inside an open transaction. The sequence is: commit state, call the reader, then one new transaction for the result.
- **Claim.** `UPDATE pages SET status='reading', reading_started_at=:now WHERE id=:id AND status IN (:expected)`; a row count of 0 means someone else holds it. For `POST /pages/{id}/read` the expected status is `pending_read`; for the worker it is `queued`.
- **Never leave a Page in `reading` on a handled path.** The read helper wraps the gateway call in `try/finally`; any unexpected exception resets the Page to `pending_read` (`last_error_code = INTERNAL_ERROR`) before it is re-raised to the 500 handler or logged by the worker.
- **Row operations** (edit, confirm, reject, restore, link) load the row with `SELECT ... FOR UPDATE` (ignored by SQLite, effective on PostgreSQL), check the status, change it, and commit once. Two simultaneous confirms of the same row end with the ledger-core unique index returning `DUPLICATE_ENTRY` for the loser.
- **Rollback rule.** A service that raises `HTTPException` after a flush leaves the session dirty. Callers wrap the call in `try / except HTTPException: db.rollback(); raise`. After a rollback `confirm_all` re-reads the next row by id.
- **Time.** Timestamps are timezone-aware UTC. SQLite returns naive datetimes, so comparisons (stale `reading`) go through `as_utc(dt)`, which attaches UTC to naive values.

---

## Components and Interfaces

### `config.py`: settings and constants

```python
@dataclass(frozen=True)
class Settings:
    page_image_dir: Path            # PAGE_IMAGE_DIR, default <backend>/page_images
    corrections_dir: Path           # CORRECTIONS_DIR, default <backend>/corrections
    fallback_model: str | None      # GHOST_READER_FALLBACK_MODEL stripped; None when blank
    busy_retries: int               # READER_BUSY_RETRIES, default 2, clamped to 0..2
    busy_backoff_seconds: tuple[float, ...]   # READER_BUSY_BACKOFF_SECONDS "2,6" -> (2.0, 6.0)
    reader_timeout_seconds: float   # READER_TIMEOUT_SECONDS, default 60.0
    recover_on_startup: bool        # PAGE_REVIEW_RECOVER_ON_STARTUP, default true

def get_settings() -> Settings: ...   # reads os.environ on every call; overridable dependency
```

- `get_settings()` is not cached, so tests can `monkeypatch.setenv` or override the dependency.
- Invalid numeric values fall back to the defaults and log one warning that names the variable, never the value.
- `busy_retries` is clamped to 0..2 so the Requirement 8 ceiling of four attempts (3 primary + 1 fallback) always holds. If fewer backoff values than retries are given, the last value repeats.
- The fallback is normalised once: `fallback_model = (os.environ.get("GHOST_READER_FALLBACK_MODEL") or "").strip() or None`. The comparison with the primary name happens in the gateway, because the primary name comes from the reader the factory returns.

Module constants (also in `config.py`, "configuration constants" per Assumption 6):

| Constant | Value | Used by |
| --- | --- | --- |
| `MAX_IMAGE_BYTES` | 10,485,760 | upload, import (a test asserts it equals `ghost_reader.images.MAX_IMAGE_BYTES`) |
| `MAX_IMPORT_FILES` / `MAX_IMPORT_BYTES` | 30 / 104,857,600 | import |
| `MATCH_MIN_SCORE` / `MATCH_AMBIGUITY_MARGIN` / `MATCH_MAX_CANDIDATES` | 80 / 10 / 5 | Name_Matcher |
| `GAP_THRESHOLD_DAYS` | 60 | Audit_Report |
| `STALE_READING_MINUTES` | 10 | resume |
| `CROP_PADDING_FRACTION` / `CROP_MIN_PIXELS` / `CROP_MAX_LONG_SIDE` | 0.02 / 32 / 1600 | cropping |
| `MAX_AMOUNT_PAISA` | 999,999,999,999 | edit validation |
| `RETRY_AFTER_SECONDS` | 60 | reader errors |
| `BODY_SLACK_BYTES` | 1,048,576 | middleware (multipart envelope allowance) |

### `dependencies.py`: injectable seams

| Provider | Production value | Test override |
| --- | --- | --- |
| `get_settings` | `config.get_settings` | frozen `Settings` pointing at temp dirs |
| `get_image_store` | `LocalImageStore(settings.page_image_dir)` | same class over a temp dir, or an in-memory fake |
| `get_reader_factory` | `lambda model: GeminiReader(model=model, timeout_s=settings.reader_timeout_seconds)` | `FakeReaderFactory` returning a `FakeReader` per model name |
| `get_sleeper` | `time.sleep` | recording no-op |
| `get_gateway` | `ReaderGateway(factory, sleeper, settings)` | built from the two fakes |
| `get_corrections_logger` | `CorrectionsLogger(settings.corrections_dir)` | temp dir, injectable uuid and clock |
| `get_session_factory` | `database.SessionLocal` | `lambda: db` or `sessionmaker(bind=test_engine)` |
| `get_import_runner` | process-wide `ThreadImportRunner` | `InlineImportRunner` (drains synchronously) or `ManualImportRunner` (records kicks) |
| `get_clock` | `lambda: datetime.now(timezone.utc)` | fixed or stepping clock |

`GeminiReader(model=None)` resolves `GHOST_READER_MODEL` and then the package default inside `ghost_reader`, so no model literal appears in page-review code (Requirement 8, criterion 30). A test scans `backend/app` for the default model string and expects zero matches.

### `messages.py`: Message_Catalog

```python
class ErrorCode(StrEnum):            # every code this spec can emit or store
    PAGE_NOT_FOUND = "PAGE_NOT_FOUND"
    READER_BUSY = "READER_BUSY"
    ...                              # full list in Error Handling

@dataclass(frozen=True)
class Message:
    en: str
    ur: str

CATALOG: dict[ErrorCode, Message]

def page_error(status: int, code: ErrorCode, *, page_id: str | None = None,
               retry_after_seconds: int | None = None,
               missing_fields: list[str] | None = None,
               headers: dict[str, str] | None = None) -> HTTPException: ...

def notice(code: ErrorCode) -> Notice: ...   # {"code", "message", "message_ur"} for warnings
```

- `page_error` builds `app_error(status, code, en, extra={"message_ur": ur, ...optional keys}, headers=...)`. Page-review code always raises through `page_error`, so `message_ur` is present whenever a catalog entry exists (Requirement 9, criterion 8).
- The catalog also holds the ledger-core codes that page-review endpoints can return (`CUSTOMER_NOT_FOUND`, `DUPLICATE_ENTRY`, `INVALID_DATE_FORMAT`, `INVALID_AMOUNT`, `FLOAT_MONEY_VALUE`, `MISSING_REQUIRED_FIELD`, `VALIDATION_ERROR`, `INTERNAL_ERROR`). The global handler does not add `message_ur` to ledger-core endpoints, because an existing test compares a ledger-core body for equality.
- Exact strings fixed by the requirements: `READER_BUSY` is `Reader is busy, try again in a minute` / `ریڈر مصروف ہے، ایک منٹ بعد دوبارہ کوشش کریں`.
- Placeholders are written in braces (`{page_id}`, `{entry_id}`, `{missing_fields}`, `{max_pages}`, `{max_mb}`) and are identical in the English and Urdu text of a code. Callers fill them with `str.format`; the values are ids, counts and field names, never customer data.
- **Review status.** The Urdu texts below are written in plain, formal Urdu for a small shopkeeper. They are to be reviewed by Shehar Bano (native speaker) before release; until then they are marked "draft, pending native review" in the code (a comment next to `CATALOG`, not in the user-facing text). A wording change is a catalog edit only, with no change to codes, statuses or tests.

#### Message_Catalog table

Every `ErrorCode` has one row. HTTP status "notice" means the code is returned inside a 200 response (`notices`), "skip reason" means it appears in `skipped[].reason` of confirm-all, and "stored" means it is saved as `last_error_code` and never sent as an error body.

| Code | HTTP | English message | Urdu message |
| --- | --- | --- | --- |
| `PAGE_NOT_FOUND` | 404 | Page not found | صفحہ نہیں ملا |
| `ROW_NOT_FOUND` | 404 | Row not found | یہ سطر نہیں ملی |
| `PAGE_IMAGE_MISSING` | 404 | The photo of this page is missing on the server | اس صفحے کی تصویر سرور پر موجود نہیں ہے |
| `PAGE_ALREADY_UPLOADED` | 409 | This photo was already uploaded (page {page_id}) | یہ تصویر پہلے ہی اپ لوڈ ہو چکی ہے (صفحہ {page_id}) |
| `PAGE_ALREADY_READ` | 409 | This page has already been read | یہ صفحہ پہلے ہی پڑھا جا چکا ہے |
| `PAGE_READ_IN_PROGRESS` | 409 | This page is being read right now, please wait | یہ صفحہ اس وقت پڑھا جا رہا ہے، براہ کرم انتظار کریں |
| `INVALID_YEAR` | 422 | Year must be a number from 1900 to 2100 | سال 1900 سے 2100 کے درمیان کا عدد ہونا چاہیے |
| `INVALID_PAGE_NUMBER` | 422 | Page number must be 1 or more | صفحہ نمبر 1 یا اس سے زیادہ ہونا چاہیے |
| `MISSING_REQUIRED_FIELD` | 422 | A required field is missing | کوئی ضروری معلومات موجود نہیں ہیں |
| `IMAGE_EMPTY` | 422 | The image file is empty | تصویر کی فائل خالی ہے |
| `IMAGE_TOO_LARGE` | 413 | The image is larger than {max_mb} MB | تصویر {max_mb} میگا بائٹ سے بڑی ہے |
| `IMAGE_UNSUPPORTED_FORMAT` | 422 | Only JPEG, PNG or WebP images are accepted | صرف JPEG، PNG یا WebP تصویر قبول کی جاتی ہے |
| `IMAGE_UNDECODABLE` | 422 | The image could not be opened, please take another photo | تصویر کھل نہیں سکی، براہ کرم دوسری تصویر لیں |
| `READER_BUSY` | 503 | Reader is busy, try again in a minute | ریڈر مصروف ہے، ایک منٹ بعد دوبارہ کوشش کریں |
| `READER_RATE_LIMITED` | 429 | Reader quota reached, try again in a minute | ریڈر کی حد پوری ہو گئی ہے، ایک منٹ بعد دوبارہ کوشش کریں |
| `READER_TIMEOUT` | 504 | Reader took too long, try again | ریڈر نے بہت دیر لگائی، دوبارہ کوشش کریں |
| `READER_MODEL_UNAVAILABLE` | 503 | Reader model is not available right now | ریڈر ماڈل اس وقت دستیاب نہیں ہے |
| `READER_UNREACHABLE` | 502 | Could not reach the reader, try again | ریڈر سے رابطہ نہیں ہو سکا، دوبارہ کوشش کریں |
| `READER_INVALID_RESPONSE` | 502 | Reader returned an unusable answer, try again | ریڈر کا جواب قابل استعمال نہیں تھا، دوبارہ کوشش کریں |
| `READER_TOO_MANY_ROWS` | 422 | This page has too many lines to read at once | اس صفحے پر ایک بار پڑھنے کے لیے بہت زیادہ سطریں ہیں |
| `READER_NOT_CONFIGURED` | 503 | Reader is not set up on the server | سرور پر ریڈر کی ترتیب مکمل نہیں ہے |
| `INVALID_AMOUNT` | 422 | Amount must be a whole number of paisa, 1 or more | رقم پیسوں میں پورا عدد ہونی چاہیے اور کم از کم 1 ہو |
| `FLOAT_MONEY_VALUE` | 422 | Amount must be whole paisa, not a decimal | رقم اعشاریہ میں نہیں بلکہ پورے پیسوں میں ہونی چاہیے |
| `INVALID_DATE_FORMAT` | 422 | This is not a valid date | یہ تاریخ درست نہیں ہے |
| `INVALID_ENTRY_TYPE` | 422 | Type must be udhaar or jama | قسم صرف ادھار یا جمع ہو سکتی ہے |
| `VALIDATION_ERROR` | 422 | Some of the information is not valid | دی گئی کچھ معلومات درست نہیں ہیں |
| `NO_FIELDS_TO_UPDATE` | 422 | Nothing to change was sent | تبدیل کرنے کے لیے کوئی معلومات نہیں بھیجی گئیں |
| `ROW_ALREADY_CONFIRMED` | 409 | This row is already confirmed | یہ سطر پہلے ہی تصدیق ہو چکی ہے |
| `ROW_ALREADY_REJECTED` | 409 | This row was rejected | یہ سطر مسترد کی جا چکی ہے |
| `ROW_NOT_REJECTED` | 409 | This row was not rejected, so it cannot be restored | یہ سطر مسترد نہیں ہوئی، اس لیے بحال نہیں ہو سکتی |
| `ROW_INCOMPLETE` | 422 | This row is incomplete, fill in: {missing_fields} | یہ سطر مکمل نہیں ہے، یہ معلومات پُر کریں: {missing_fields} |
| `DUPLICATE_ENTRY` | 409 | This entry already exists (entry {entry_id}) | یہ اندراج پہلے سے موجود ہے (اندراج {entry_id}) |
| `CUSTOMER_NOT_FOUND` | 404 | Customer not found | گاہک نہیں ملا |
| `ALIAS_ALREADY_EXISTS` | 409 | This alternative name already exists for the customer | یہ متبادل نام اس گاہک کے لیے پہلے سے موجود ہے |
| `TOTAL_MISMATCH_UNACKNOWLEDGED` | 409 | The page total does not match the lines. Check the page and confirm again with acknowledgement | صفحے کا کل میزان سطروں کے جمع سے نہیں ملتا۔ صفحہ جانچیں اور تسلیم کر کے دوبارہ تصدیق کریں |
| `TOO_MANY_PAGES` | 422 | At most {max_pages} pages can be imported at once | ایک وقت میں زیادہ سے زیادہ {max_pages} صفحات درآمد ہو سکتے ہیں |
| `IMPORT_TOO_LARGE` | 413 | The files are larger than {max_mb} MB in total | فائلوں کا کل حجم {max_mb} میگا بائٹ سے زیادہ ہے |
| `NO_VALID_PAGES` | 422 | None of the files could be used | کوئی بھی فائل استعمال کے قابل نہیں تھی |
| `IMPORT_NOT_FOUND` | 404 | Import not found | یہ درآمد نہیں ملی |
| `IMPORT_IN_PROGRESS` | 409 | This import is still running, please wait | یہ درآمد ابھی جاری ہے، براہ کرم انتظار کریں |
| `REPORT_NOT_AVAILABLE` | 409 | The report for this page is not ready yet | اس صفحے کی رپورٹ ابھی تیار نہیں ہے |
| `INVALID_PAGINATION` | 422 | The list size or start position is not valid | فہرست کی تعداد یا آغاز کی جگہ درست نہیں ہے |
| `INTERNAL_ERROR` | 500 | Something went wrong on the server | سرور پر کوئی خرابی پیش آ گئی ہے |
| `CORRECTION_LOG_FAILED` | notice (200) | Your change was saved, but the correction record could not be written | آپ کی تبدیلی محفوظ ہو گئی ہے، لیکن اصلاح کا ریکارڈ نہیں لکھا جا سکا |
| `CUSTOMER_UNRESOLVED` | skip reason | The customer is not chosen yet | گاہک ابھی منتخب نہیں ہوا |
| `UNCLEAR_FIELD` | skip reason | A field on this row is unclear | اس سطر کی کوئی معلومات واضح نہیں ہے |
| `LOW_CONFIDENCE` | skip reason | The reader is not sure about the date, amount or type | ریڈر کو تاریخ، رقم یا قسم کے بارے میں یقین نہیں ہے |
| `READ_INTERRUPTED` | stored | Reading was interrupted, please read this page again | پڑھائی درمیان میں رک گئی، یہ صفحہ دوبارہ پڑھوائیں |

Notes on the table:

- `READER_BUSY` keeps exactly the strings fixed by Requirement 8, criterion 12.
- `ROW_INCOMPLETE` renders `{missing_fields}` as a comma-separated list of field names (`date`, `amount_paisa`, `type`, `customer`) in both languages, because the names are API vocabulary. The structured `missing_fields` list is returned alongside.
- `DUPLICATE_ENTRY`, `CUSTOMER_NOT_FOUND`, `INVALID_*`, `FLOAT_MONEY_VALUE`, `MISSING_REQUIRED_FIELD` and `VALIDATION_ERROR` keep their ledger-core `error_code`; only page-review endpoints add `message_ur` (see the compatibility rule above).
- Ledger-core codes that page-review endpoints never emit (for example `INVALID_MONTH_FORMAT`) are outside the catalog.

#### Catalog test requirement

A required test (`tests/test_message_catalog.py`, an example/parametrised test, not a property test) asserts, for every `ErrorCode` member:

- the code has a `CATALOG` entry, and `CATALOG` has no key outside `ErrorCode`;
- `en` and `ur` are non-empty after stripping whitespace;
- `ur` contains at least one Urdu-script character (Unicode range U+0600 to U+06FF);
- the set of `{placeholder}` names found in `en` equals the set found in `ur`;
- `READER_BUSY` equals the two exact strings of Requirement 8, criterion 12;
- every HTTP-status code in the table above, when triggered through the API, returns `message` and `message_ur` equal to the catalog text (with placeholders filled).

This covers the code list of the table above; adding an `ErrorCode` without a catalog entry fails the test.

### `reader_gateway.py`: Reader_Gateway

```python
ReaderFactory = Callable[[str | None], PageReader]
Sleeper = Callable[[float], None]

@dataclass(frozen=True)
class ReadSuccess:
    result: ReadResult
    model_used: str                 # result.model, else the reader's name
    fallback_used: bool
    models_tried: list[str]         # one entry per model, primary first
    attempts: int

@dataclass(frozen=True)
class ReadFailure:
    error_code: ErrorCode           # from ERROR_TABLE
    http_status: int
    retry_after_seconds: int | None
    kind: str                       # ReadError.kind, "config", or "image"
    models_tried: list[str]
    attempts: int

class ReaderGateway:
    def __init__(self, factory: ReaderFactory, sleeper: Sleeper, settings: Settings) -> None: ...
    def read(self, image: bytes, schema: RegisterSchema, year: int | None) -> ReadSuccess | ReadFailure: ...
```

Kind to error table (single source of truth, `ERROR_TABLE`):

| `ReadError.kind` or exception | HTTP | `error_code` | `Retry-After` | Retried on primary | Fallback |
| --- | --- | --- | --- | --- | --- |
| `busy` | 503 | `READER_BUSY` | 60 | yes, up to `busy_retries` | yes, once, after the retries are used up |
| `rate_limit` | 429 | `READER_RATE_LIMITED` | 60 | no | no |
| `timeout` | 504 | `READER_TIMEOUT` | 60 | no | no |
| `model_unavailable` | 503 | `READER_MODEL_UNAVAILABLE` | none | no (stops the primary at once, even after earlier `busy` retries) | yes, once, at any primary attempt |
| `network` | 502 | `READER_UNREACHABLE` | 60 | no | no |
| `invalid_response` | 502 | `READER_INVALID_RESPONSE` | none | no | no |
| `too_many_rows` | 422 | `READER_TOO_MANY_ROWS` | none | no | no |
| `authentication` | 503 | `READER_NOT_CONFIGURED` | none | no | no |
| `ConfigError` | 503 | `READER_NOT_CONFIGURED` | none | no | no |
| `ImageError` (at read time) | per code | `IMAGE_EMPTY`, `IMAGE_TOO_LARGE`, `IMAGE_UNSUPPORTED_FORMAT`, `IMAGE_UNDECODABLE` | none | no | no |
| any other `ReadError.kind` | 502 | `READER_UNREACHABLE` | 60 | no | no |

Algorithm:

```python
def read(self, image, schema, year):
    cfg = self._settings
    tried: list[str] = []
    attempts = 0
    retries_used = 0
    primary_name: str | None = None
    last: Exception | None = None

    # --- primary model: at most 1 + busy_retries attempts ---
    # busy: wait and retry (until retries are used up). model_unavailable, at ANY
    # attempt k, ends the primary loop at once (no retry): k primary attempts, then fallback.
    while True:
        reader = self._factory(None)
        name = _model_name(reader)               # reader.model if non-blank str else "default"
        if primary_name is None:
            primary_name = name
            tried.append(name)
        attempts += 1
        try:
            result = read_page(image, schema, reader, year)
            return ReadSuccess(result, result.model or name, False, tried, attempts)
        except ReadError as exc:
            last = exc
            if exc.kind == "busy" and retries_used < cfg.busy_retries:
                self._sleeper(_backoff(cfg, retries_used))      # 2 then 6 by default
                retries_used += 1
                continue
            break
        except (ImageError, ConfigError) as exc:                # never retried, never a fallback
            return _failure(exc, tried, attempts)

    # --- single fallback attempt: after busy (retries used up) or model_unavailable ---
    fb = cfg.fallback_model
    if (isinstance(last, ReadError) and last.kind in ("busy", "model_unavailable")
            and fb and fb != primary_name):
        tried.append(fb)
        attempts += 1
        try:
            result = read_page(image, schema, self._factory(fb), year)
            return ReadSuccess(result, result.model or fb, True, tried, attempts)
        except (ReadError, ImageError, ConfigError):
            pass                                                # primary's error wins

    return _failure(last, tried, attempts)                      # last primary error
```

Properties of this algorithm that the tests assert:

- **Calls.** With the default `busy_retries = 2` there are at most 3 primary calls and 1 fallback call, so `attempts <= 4`. Waits are exactly `[2.0, 6.0]` in order and only after `busy`. If the primary raises `model_unavailable` at attempt `k` (1 to 3, possibly after `k-1` `busy` results), the calls are exactly `k` primary calls followed by 1 fallback call (when a Fallback_Model applies), with `k-1` waits and none before the fallback.
- **Only `busy` retries.** Every other kind, `ImageError` and `ConfigError` returns after the first attempt with no wait.
- **Fallback gate.** The fallback runs only when the last primary error is `busy` (retries exhausted) or `model_unavailable`, the configured name is non-blank after stripping and differs from the primary name after stripping. `model_unavailable` triggers the fallback at any primary attempt, not only the first, so a `busy` followed by a 404 still gets the fallback. This is decided (Decisions Needing User Review, item 3) and Requirement 8, criterion 22 says the same.
- **Which error is returned.** The last primary error, even when the fallback also failed. A fallback failure is never surfaced.
- **Failed read metadata.** `fallback_used = False`, `model_used = None`, `models_tried` lists both names when the fallback was tried (Requirement 8, criterion 27).
- **Secrets.** The gateway reads only `exc.kind`. It never reads `exc.message` or `exc.details`, never logs them, and never puts them in a response. It logs `kind`, `attempts` and `models_tried` only.
- **Fresh reader per attempt.** `factory(model)` is called once per attempt (Requirement 8, criterion 7).

### `image_store.py`: Image_Store

```python
class ImageNotFoundError(Exception): ...

class ImageStore(Protocol):
    def save(self, key: str, data: bytes) -> None: ...
    def load(self, key: str) -> bytes: ...          # raises ImageNotFoundError
    def exists(self, key: str) -> bool: ...
    def delete(self, key: str) -> None: ...         # cleanup after a failed upload only

class LocalImageStore:
    def __init__(self, root: Path) -> None: ...
```

- **Key.** `key = f"{page_id}.{ext}"` with `ext` in `jpg`, `png`, `webp`, built by `image_key(page_id, fmt)`. `LocalImageStore._path(key)` requires the regex `^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.(jpg|png|webp)$`, builds `root / key`, resolves it and checks `resolved.parent == root.resolve()`. Anything else raises `ValueError`. No client-supplied file name ever reaches the store (Requirement 2, criterion 1).
- **Atomic save.** Write to a temp file in the root and `os.replace` it onto the final name; create the root with `mkdir(parents=True, exist_ok=True)` on first use.
- **Stored bytes.** The output of `prepare_image(raw)` (EXIF-upright for JPEG, unchanged otherwise), the same bytes `read_page` sends to the model, so every bounding box applies to the stored image. `prepare_image` is idempotent on its own output, so `read_page(prepared, ...)` repeats the check cheaply.
- **Format.** `image_info(data) -> (format, width, height)` uses `PIL.Image.open(BytesIO(data))` and returns `jpeg`, `png` or `webp`, stored in `pages.image_format` and used for the response media type.
- **Swap point.** The protocol is the only thing `page_service` and `row_service` see. A database-blob or S3 store can replace `LocalImageStore` without an API change.

### `cropping.py`: crop geometry and rendering (shared)

```python
@dataclass(frozen=True)
class PixelRect:
    left: int; top: int; right: int; bottom: int        # right and bottom exclusive

@dataclass(frozen=True)
class CropResult:
    png: bytes
    width: int
    height: int
    rect: PixelRect
    whole_page: bool

def is_valid_bbox(b: tuple[Any, Any, Any, Any]) -> bool
def compute_crop_rect(bbox, width: int, height: int) -> tuple[PixelRect, bool]   # (rect, whole_page)
def render_crop(image_bytes: bytes, bbox) -> CropResult
```

`compute_crop_rect(bbox, W, H)`:

1. **Whole-page cases.** `whole_page = True` and `rect = (0, 0, W, H)` when the box is invalid, or equals exactly `(0.0, 0.0, 1.0, 1.0)` (the ghost_reader "location unknown" fallback). Invalid means: any coordinate is not a finite real number (bool counts as invalid), outside `[0, 1]`, or `x_min > x_max` or `y_min > y_max`.
2. **Padding and outward rounding.** `pad_x = 0.02 * W`, `pad_y = 0.02 * H`. `left = floor(max(0.0, x_min*W - pad_x))`, `right = ceil(min(W, x_max*W + pad_x))`, `top` and `bottom` likewise. Because the padding is non-negative and rounding goes outward, the rectangle contains `[floor(x_min*W), ceil(x_max*W)]` and the same for y.
3. **At least 1 pixel.** If `right - left < 1`, set `right = min(W, left + 1)`; if `left == right == W`, set `left = W - 1`. Same for y.
4. **Minimum 32 pixels, around the centre, limited to the image.** For each axis with size `n` and extent `E` (W or H): `target = min(32, E)`. If `n < target`: `extra = target - n`, `add_before = extra // 2`, `add_after = extra - add_before`, grow both ends, then shift the interval back inside `[0, E]` if one end overshoots. The result has size exactly `target` and contains the original interval.
5. **Scaling.** If `max(w, h) > 1600`, scale by `f = 1600 / max(w, h)` with LANCZOS; the longer side becomes exactly 1600 and the other side `max(1, round(other * f))`.
6. **Encoding.** Convert modes PNG cannot hold (CMYK, I;16 and similar) to RGB, then `save(format="PNG")`.

`render_crop` calls `compute_crop_rect`, crops, applies step 5 and encodes. For `whole_page = True` the whole image goes through step 5 only. The crop endpoint and the Corrections_Logger both call `render_crop(image_bytes, bbox)`, so their pixels and dimensions are identical by construction (Requirement 7, criterion 17). Both use PNG; a JPEG option to save mobile bandwidth is listed as a possible later `?format=` parameter and is not part of this spec.

### `name_matcher.py`: Name_Matcher

**Name_Key.** The function applies one pass and repeats until the string stops changing (bounded at 8 passes, which every input reaches within 2), so idempotence holds for any input including exotic Unicode:

```python
def _name_key_once(text: str) -> str:
    s = unicodedata.normalize("NFKC", text)                              # 1
    s = "".join(c for c in s if c not in _ZERO_WIDTH and c != "\u0640")  # 2  zero-width + tatweel
    s = unicodedata.normalize("NFD", s)                                  # 3  expose combining marks
    s = "".join(c for c in s if not ("\u064b" <= c <= "\u065f" or c == "\u0670"))   # 3  diacritics
    s = unicodedata.normalize("NFC", s)
    s = s.translate(_LETTER_FOLD)                                        # 4  ي ى -> ی, ك -> ک, ه -> ہ, أ إ -> ا
    s = normalise_digits(s)                                              # 5  Arabic-Indic and Extended -> ASCII
    s = unicodedata.normalize("NFKC", s.casefold())                      # 6  case folding, re-normalised
    s = "".join(" " if unicodedata.category(c)[0] in "PS" else c for c in s)   # 7  punctuation -> space
    tokens = s.split()                                                   # 8  collapse + trim
    return " ".join(_VARIANT.get(t, t) for t in tokens)                  # 9  Roman Urdu variant groups
```

- Steps 1 to 8 are Requirement 4, criterion 1. Step 9 implements criterion 3: each token is replaced by the canonical member of its group (`muhammad`, `hussain`, `ahmad`, `ali`, `khan`). Matching is on whole tokens, so `alina` is not touched.
- **Deliberate refinement of step 3.** Requirement 4 lists NFKC first and then diacritic removal. NFKC composes `ا` + U+0653 into `آ` and `و` + U+0654 into `ؤ`, so a diacritic inserted after those letters would change the key and break Requirement 4, criterion 2. Decomposing (NFD), removing the listed marks and recomposing (NFC) makes those cases give the same key as the bare letter. A side effect is that `آ` and `ا` share a key, which suits handwritten names where the madda is often dropped. Listed in Decisions.
- The scripts are never transliterated. Urdu and Roman Urdu names meet only through stored Aliases (criterion 5).

**Scoring.** Own implementation, no new dependency:

```python
def _lev(a: str, b: str) -> int            # iterative two-row DP, O(len(a) * len(b))
def _sim(a: str, b: str) -> int:           # integer 0..100, round half up
    m = max(len(a), len(b))
    return 0 if m == 0 else (200 * (m - _lev(a, b)) + m) // (2 * m)

def score(written_key: str, candidate_key: str) -> int:
    if not written_key or not candidate_key:
        return 0
    if written_key == candidate_key:
        return 100
    best = max(_sim(written_key, candidate_key),
               _sim(_token_sorted(written_key), _token_sorted(candidate_key)))
    return min(best, 99)                    # 100 is reserved for equal Name_Keys
```

- The token-sorted variant makes `khan ali` and `ali khan` close (score 99, so `probable`, never `exact`).
- **Pruning.** If `abs(len(a) - len(b)) / max(len(a), len(b)) > 0.20` the similarity cannot reach 80 and the pair is skipped without running the DP.
- **Directory and memo.** `CustomerDirectory.load(db)` reads every non-deleted Customer with its Aliases once per page operation, precomputes `(customer_id, created_at, [(string, via, key)])`, and `match()` memoises per written Name_Key. A page with 200 lines and a few dozen distinct names costs a few thousand DP runs on short strings.
- A swap to `rapidfuzz` is possible later behind `score()`; it is not justified for one shopkeeper's customer list.

**Status rules** (Requirement 4, criterion 8, in this order):

```python
def match(written_text: str | None, directory) -> MatchResult:
    if written_text is None or not written_text.strip():
        return MatchResult("none", [], None)                         # unclear or blank: no suggestion
    key = name_key(written_text)
    scored = [(c, s, via_str, via) for c in directory if (s := best_score(key, c)) >= 80]
    scored.sort(key=lambda t: (-t.score, t.customer.created_at, t.customer.id))
    n_exact = sum(1 for t in scored if t.score == 100)
    if n_exact >= 2:                                   status = "ambiguous"
    elif n_exact == 1:                                 status = "exact"
    elif len(scored) >= 2 and scored[0].score - scored[1].score <= 10:   status = "ambiguous"
    elif len(scored) >= 1:                             status = "probable"   # 80..99, more than 10 ahead
    else:                                              status = "none"
    suggestion = NewCustomerSuggestion(proposed_name=written_text.strip()) if status == "none" else None
    return MatchResult(status, scored[:5], suggestion)
```

- A customer's score is the maximum over its name and Aliases; `matched_string` and `matched_via` come from the best string (ties prefer the name, then the oldest alias).
- At most 5 candidates, one per Customer, scores 80 to 100, ordered by score descending and then creation time ascending (ties finish on `id`, so the order is total).
- An empty `Name_Key` (for example the text `"..."`) scores 0 against everything, so the status is `none`; because the text is not blank the suggestion is still returned.
- **Auto-link rule.** `link_if_exact(row, result)` sets `customer_id`, `link_status = "auto_exact"` and writes `page_row.link_customer` (actor `system`) only for `exact`. All other statuses leave `link_status = "unresolved"` (criteria 9 and 10).

### `row_rules.py`: pure row logic

```python
FIELDS = ("date", "customer", "item", "amount_paisa", "type")

def missing_fields(row: RowState) -> list[str]
def is_complete(row: RowState) -> bool
def ineligible_reason(row: RowState) -> ErrorCode | None
def is_eligible(row: RowState) -> bool
def validate_patch(raw: Mapping[str, Any], default_year: int | None) -> dict[str, str | int]
```

- `RowState` is a small dataclass (or `Protocol`) over the Current_Values, confidences, unclear flags, `customer_id` and `status`. The ORM row satisfies it, so tests can build it without a database.
- **missing_fields.** In order: `date` if null; `customer` if `customer_id is None`; `amount_paisa` if null or `<= 0`; `type` if null. `item` is never missing.
- **Eligible_Row** (Requirement 3): status `proposed`, `missing_fields == []`, confidence `high` for `amount_paisa`, `type` and `date`, no unclear flag on any of the five fields, and a resolved link (implied by `missing_fields == []`). `ineligible_reason` returns the first applicable skip code: `ROW_INCOMPLETE` (date, amount or type missing), `CUSTOMER_UNRESOLVED`, `UNCLEAR_FIELD`, `LOW_CONFIDENCE`.
- A row whose customer text is unclear but which the shopkeeper links to a Customer is complete and confirmable, but never eligible for confirm-all, because the unclear flag only clears when the text is edited.
- **validate_patch** (Requirement 3, criteria 6 to 12), raising `page_error`:
  - Unknown keys raise `VALIDATION_ERROR`; empty mapping raises `NO_FIELDS_TO_UPDATE`; any value that is JSON `null` raises `VALIDATION_ERROR`.
  - `amount_paisa`: `bool` or non-numeric raises `INVALID_AMOUNT`; `float` raises `FLOAT_MONEY_VALUE`; `int` outside 1..999,999,999,999 raises `INVALID_AMOUNT`.
  - `date`: a string that matches `^[0-9]{4}-[0-9]{2}-[0-9]{2}$` and passes `date.fromisoformat` is accepted as is. Anything else goes through `ghost_reader.parse_date_text(text, default_year=page.year)` (Urdu numerals and month names); `iso is None` raises `INVALID_DATE_FORMAT`.
  - `type`: exactly `udhaar` or `jama`, else `INVALID_ENTRY_TYPE`.
  - `customer`: stripped length 1..200; `item`: length at most 500; else `VALIDATION_ERROR`. Values are stored stripped.
- The PATCH body is declared as a plain model with `Any`-typed optional fields and `model_fields_set` detects presence. Letting Pydantic type the fields would route enum and float errors through the generic handler and produce codes other than the ones required.

### `page_service.py`: upload, read, persist

Main functions (all take the session and injected seams, none commits implicitly except where stated):

| Function | Purpose |
| --- | --- |
| `parse_year(raw) -> int \| None`, `parse_page_number(raw) -> int \| None` | ASCII-digit parse and range check; raise `INVALID_YEAR` / `INVALID_PAGE_NUMBER` |
| `inspect_upload(data) -> PreparedImage` | `prepare_image`, then `image_info`; maps `ImageError.code` to `IMAGE_EMPTY` (422), `IMAGE_TOO_LARGE` (413), `IMAGE_UNSUPPORTED_FORMAT` (422), `IMAGE_UNDECODABLE` (422). Returns prepared bytes, format, sha256 of the uploaded bytes |
| `store_new_page(db, store, prepared, *, year, page_number, batch_id, status, allow_duplicate)` | Digest lookup (`PAGE_ALREADY_UPLOADED` with `page_id`), `store.save`, insert Page, `page.upload` audit. Caller commits |
| `begin_read(db, page_id, expected: str) -> Page` | Conditional claim; raises `PAGE_NOT_FOUND`, `PAGE_ALREADY_READ`, `PAGE_READ_IN_PROGRESS` |
| `run_read(db, store, gateway, page) -> ReadSuccess \| ReadFailure` | Loads the image (`PAGE_IMAGE_MISSING` becomes a failure), calls the gateway with `load_bundled_schema("khata")`, never raises for reader failures |
| `persist_success(db, page, success)` | Rows, audits, page fields, status, in one transaction |
| `persist_failure(db, page, failure)` | Page back to `pending_read`, `last_error_code`, `models_tried`, `read_attempts += attempts`, `fallback_used = False`, `model_used = None`, audit `page.read_failed` (actor `system`), commit |
| `list_pages`, `get_page`, `page_read_model` | Queries and the response model |

`persist_success` details:

- **Cell mapping.** ghost_reader column `amount` maps to the row field `amount_paisa`. For each of the five fields: `ai = current = cell.value`, `confidence = cell.confidence`, `unclear = cell.unclear`, `raw = cell.raw_text`, `edited = False`. A cell that violates its column type (date not a real ISO date, amount not a non-negative `int`, type outside the enum, a missing cell) is stored as unclear (`null`, `low`) with the raw text kept; the page never fails because one cell is odd, and no default is ever substituted (Requirement 1, criteria 18 to 20). An amount of `0` is kept as `0` (see the `page_rows` notes).
- **Rows.** `line_number` 1..n from the ReadResult; `bbox_*` from `ProposedRow.bbox`; `warnings` from `ProposedRow.warnings`; `status = "proposed"`.
- **Customer matching.** One `CustomerDirectory` per call; `match()` per row whose customer text is not unclear; `exact` links with `auto_exact` and a `page_row.link_customer` audit (actor `system`).
- **Page fields.** `schema_name`, `model_used`, `fallback_used`, `models_tried`, arithmetic columns from `ReadResult.arithmetic` (null when absent), `warnings` from `ReadResult.warnings`, `read_attempts += attempts`, `last_error_code = None`, `read_at = now`.
- **Status.** `ready_for_review` when at least one row exists, else `reviewed`.
- **Audits** (same transaction): `page.create` (actor `shopkeeper`, record_type `page`, `snapshot_after` includes `model_used`, `fallback_used`, `models_tried`, `read_attempts`, schema name, status, row count) and one `page_row.create` per row (actor `system`, record_type `page_row`).
- **Atomicity.** All inserts plus the page update commit once. A failure rolls the session back, the claim is reverted to `pending_read` in a fresh transaction, and the error is raised (Requirement 1, criterion 13).
- **No Entry and no Balance change** happen here. A test asserts the `entries` table and every `compute_balance_and_overdue` result are unchanged.

### `row_service.py`: review operations

| Function | Behaviour |
| --- | --- |
| `edit_row(db, page, row_id, patch, logger, store, clock)` | Lock row, require `proposed` (else 409 `ROW_ALREADY_CONFIRMED` / `ROW_ALREADY_REJECTED`), `validate_patch`, apply changed fields only (fixed order: date, customer, item, amount_paisa, type), set confidence `high`, clear unclear, set `edited`, relink on `customer` change, one `page_row.update` audit per changed field, commit; then write Correction_Records and collect notices |
| `confirm_row(db, page, row_id)` | Sequence diagram above. Returns the row |
| `confirm_all(db, page, acknowledge)` | `TOTAL_MISMATCH_UNACKNOWLEDGED` check first, then each `proposed` row in `line_number` order: ineligible rows go to `skipped` with `ineligible_reason`; eligible rows call `confirm_row` in their own transaction; a failure rolls back, is recorded as `skipped` with the error code, and the loop continues |
| `reject_row`, `restore_row` | State machine below; `page_row.reject` / `page_row.restore` audits; recompute page status |
| `link_customer`, `create_customer` | Requirement 4 criteria 16 to 23 |
| `row_read_model(db, page, row, directory)` | Builds `PageRowRead` with live match result for `proposed` rows |
| `duplicate_entry_ids(db, row)` | Confirmed, non-deleted Entries with the same `customer_id`, `amount_paisa`, `entry_type`, `entry_date` (any `source`), only when the row is complete |

**Row status state machine** (Requirement 3, criterion 16; tested as a property):

| Action | `proposed` | `confirmed` | `rejected` |
| --- | --- | --- | --- |
| PATCH / customer link / create-new | allowed | 409 `ROW_ALREADY_CONFIRMED` | 409 `ROW_ALREADY_REJECTED` |
| confirm | allowed, becomes `confirmed` | 409 `ROW_ALREADY_CONFIRMED` | 409 `ROW_ALREADY_REJECTED` |
| reject | allowed, becomes `rejected` | 409 `ROW_ALREADY_CONFIRMED` | 409 `ROW_ALREADY_REJECTED` |
| restore | 409 `ROW_NOT_REJECTED` | 409 `ROW_NOT_REJECTED` | allowed, becomes `proposed` |

**Edit details.**

- Unchanged fields: a supplied value equal to the Current_Value is skipped silently (no audit, no Correction_Record, confidence untouched). The consequence is that a `medium` field can only reach `high` by a real change; a shopkeeper who simply agrees with a medium-confidence value confirms the row individually.
- Customer text change: clears `customer_id` and `link_status`, reruns the match, and applies the `exact` auto-link rule.
- Date text with a year is read with `default_year = page.year`; the stored value is always ISO.
- **Corrections after commit.** The edit transaction commits first. Then, for each changed field, the service renders the crop once (`render_crop`), and calls `CorrectionsLogger.write`. A `CorrectionLogError`, an `ImageNotFoundError` or any `OSError` is caught, logged without field values (page id, row id, field name, exception class only), and appended to `notices` as `CORRECTION_LOG_FAILED`. The edit still returns 200. If the process dies between the commit and the file write, one correction is missing; this is accepted because the log is a quality aid, not a ledger.
- **Response.** `RowEditResponse` is the `PageRowRead` plus `notices: list[Notice]` (empty by default). `notices` is separate from the row's reader `warnings` list so existing clients are unaffected.

**Confirm details.** Entry fields: `customer_id` from the link, `amount_paisa`, `entry_type`, `entry_date` from the Current_Values, `notes = item_current` (null when unclear), `source = f"page:{page.id}:row{row.line_number}"`, `confidence_amount|type|date` from the row, `initial_status = None` so the entry starts `proposed`, then `confirm_entry_record`. Audits: `entry.create` and `entry.confirm` (from `entry_service`, actor `shopkeeper`) and `page_row.confirm` (actor `shopkeeper`). Check order: row status, `ROW_INCOMPLETE` (with `missing_fields`), customer exists and is not deleted (`CUSTOMER_NOT_FOUND`), duplicate (`DUPLICATE_ENTRY`).

**Page status after row actions.** `recompute_page_status(db, page)` runs after confirm, reject and restore: when the Page is `ready_for_review` or `reviewed`, it becomes `reviewed` if no `proposed` row remains, otherwise `ready_for_review` (criteria 25 and 26).

### `import_service.py`: batches, runner, recovery

```python
class ImportRunner(Protocol):
    def kick(self) -> None: ...                 # make sure a drain pass happens soon

class ThreadImportRunner:                       # production
    def __init__(self, session_factory, store, gateway, clock) -> None: ...
    def kick(self) -> None                      # starts the daemon thread if idle, else sets "again"
    def join(self, timeout: float) -> bool      # for tests that use the real thread

class InlineImportRunner:                       # tests: drain runs in the calling thread
class ManualImportRunner:                       # tests: records kicks, test calls drain() itself
```

Core functions:

- `create_batch(db, store, files, year, clock) -> BatchCreated`: described in the import flow. Files are read one at a time with `read(MAX_IMAGE_BYTES + 1)`, validated, deduplicated against the database and against earlier files of the same request (set of digests), and written to the store immediately, so at most one image is held in memory. Page ids are generated up front so keys are known. On any failure after storing, the stored keys are deleted. `page_number` counts stored files starting at 1. Audits: `import.create` (record_type `import`, actor `shopkeeper`) and one `page.upload` per Page. A rejected file reports `{position (1-based), error_code, page_id?}`.
- `claim_next(session_factory) -> str | None`: selects the oldest `queued` Page by `(batch.created_at, page_number, id)` and conditionally updates it to `reading`.
- `drain(session_factory, store, gateway, clock)`: loop of `claim_next`, `run_read`, `persist_success` / `persist_failure`, then `maybe_finalize(batch)`. `drain` never raises: any exception is logged (ids and exception class only), the Page goes back to `pending_read` with `INTERNAL_ERROR`, and the loop continues.
- `maybe_finalize(batch)`: when the batch has no `queued` or `reading` Page, call `audit_report.generate_for_batch(db, batch, reference_date=None)`.
- `batch_status(counts)`: `processing` if any `queued` or `reading`; else `completed_with_errors` if any `pending_read`; else `completed`.
- `resume(db, batch_id, clock, runner)`: requeue `pending_read` Pages and `reading` Pages whose `reading_started_at` is older than `STALE_READING_MINUTES`; if any were requeued return 202 and kick; else if the batch is still `processing` raise `IMPORT_IN_PROGRESS` (409); else return 200 unchanged.
- `recover(session_factory)`: one transaction. `reading` Pages with a batch become `queued`; `reading` Pages without a batch become `pending_read` with `last_error_code = READ_INTERRUPTED`. Called from the app `lifespan` when `recover_on_startup` is true, followed by `runner.kick()`. The call is wrapped so that a missing schema in a test database only logs.

`ThreadImportRunner.kick()` uses a lock and an `_again` flag so a kick that arrives while the loop is finishing is not lost:

```python
def kick(self):
    with self._lock:
        if self._thread and self._thread.is_alive():
            self._again = True
            return
        self._again = False
        self._thread = threading.Thread(target=self._run, name="import-drain", daemon=True)
        self._thread.start()

def _run(self):
    while True:
        drain(...)
        with self._lock:
            if not self._again:
                return
            self._again = False
```

### `audit_report.py`: Audit_Report

The module has a pure core and a thin DB layer.

```python
@dataclass(frozen=True)
class PageFacts:   page_id; page_number; status; model_used; written_total_paisa: int | None
@dataclass(frozen=True)
class RowFacts:    row_id; page_id; page_number; line_number; status
                   ai_amount_paisa: int | None
                   date: str | None; amount_paisa: int | None; type: str | None   # Current_Values
                   customer_key: str | None; display_name: str | None; customer_id: str | None

def build_reports(pages, rows, reference_date: date | None) -> dict[str, ReportData]   # pure
def generate_for_batch(db, batch, reference_date: date | None, clock) -> list[AuditReportRow]
```

**Totals** (per Page, from AI values as read):

- Page not read (`queued`, `reading`, `pending_read`): `status = "not_read"`, every other totals field `null`, `model_used = null`, no gaps or duplicates attributed.
- Otherwise `computed_total_paisa = sum(ai_amount_paisa for rows where it is not None)` over all rows of the Page including rejected ones, `excluded_row_count = count of rows with ai_amount_paisa is None`. This matches ghost_reader's ArithmeticFlag definition (all amounts summed regardless of `udhaar` or `jama`).
- `written_total_paisa` comes from the Page's stored arithmetic columns. `None` gives `status = "no_written_total"` with `written_total_paisa` and `difference_paisa` null. Otherwise `difference_paisa = written - computed` and `status` is `match` when 0, else `mismatch`.
- A unit test confirms that, when the Page has a stored ArithmeticFlag, the recomputed numbers equal the stored ones.

**Auditable rows** (Requirement 6, criterion 10, see difference 7 above): rows of read Pages in the batch with `status != "rejected"`, a valid `date`, a positive `amount_paisa` and a valid `type`, and a Customer_Key.

**Customer_Key** (Glossary): the linked `customer_id`; else the id of the single candidate when the live match status is `exact`; else `name:<Name_Key of the customer text>`. A row with no link and unclear or blank customer text has no key and is not auditable. The live match uses one `CustomerDirectory` for the whole batch.

**Reference_Date.** The request value when given; else the maximum `date` over the auditable rows of the batch; `null` when there are none (then `suspicious_gaps` is empty, criterion 14).

**Suspicious gaps** for Page `p` and Reference_Date `R`:

```python
for key, rows_k in group_by_key(auditable_rows_of_batch):
    dated = [r for r in rows_k if r.date <= R]
    if not dated or not any(r.page_id == p for r in rows_k):
        continue
    net = sum(r.amount if r.type == "udhaar" else -r.amount for r in dated)
    jamas = [r.date for r in dated if r.type == "jama"]
    anchor = max(jamas) if jamas else min(r.date for r in dated if r.type == "udhaar")
    gap_days = (R - anchor).days
    if net > 0 and gap_days >= 60:
        emit(key, display_name, customer_id, gap_days, last_jama_date=max(jamas, default=None), outstanding=net)
```

- A group with only `jama` rows has `net < 0`, so it never qualifies, and the `min()` over `udhaar` is reached only when `jamas` is empty (which implies at least one `udhaar`).
- `customer_id` is the id when the key is an id (linked or exact), `null` for `name:` keys. `display_name` is the linked Customer's name, else the written text of the earliest row by `(page_number, line_number)`.
- Output is sorted by `gap_days` descending then `customer_key` ascending.

**Duplicate lines.** Group auditable rows of the whole batch by `(customer_key, amount_paisa, type, date)`. Groups with two or more occurrences and at least one occurrence on the reported Page are listed with occurrences sorted by `(page_number, line_number, row_id)` and groups sorted by `(date, customer_key, amount_paisa, type)`. Nothing is rejected, merged or confirmed because of a duplicate line.

**Storage and regeneration.** `generate_for_batch` upserts one `audit_reports` row per Page (unique `page_id`): `revision` is 1 on first insert and `previous + 1` on replace; `generated_at` is the clock; `reference_date` is stored as ISO text; the report body (totals, gaps, duplicates) is stored in `payload` JSON. It reads Pages, rows and customers and writes only `audit_reports`. Determinism: all lists are explicitly sorted and no randomness or clock enters the analysis, so repeated runs differ only in `generated_at` and `revision` (criterion 19).

### `corrections_logger.py`: Corrections_Logger

```python
class CorrectionLogError(Exception): ...

@dataclass(frozen=True)
class CorrectionInput:
    page_id: str; page_number: int | None
    row_id: str; line_number: int
    field: str
    ai_value: str | int | None
    corrected_value: str | int
    previous_value: str | int | None
    bbox: dict[str, float]
    crop_url: str
    model_used: str | None

class CorrectionsLogger:
    def __init__(self, directory: Path, uuid_factory=uuid.uuid4, clock=utcnow) -> None: ...
    def write(self, data: CorrectionInput, crop_png: bytes) -> str     # returns correction_id
```

Algorithm for one record:

1. `directory.mkdir(parents=True, exist_ok=True)`; `root = directory.resolve()`.
2. Pick `correction_id = str(uuid_factory())`. Targets are `root / f"{id}.png"` and `root / f"{id}.json"`. Refuse (raise `CorrectionLogError`) unless `target.resolve().parent == root`. If either target already exists, generate a new id and repeat (up to 5 tries), so the two files always share one base and nothing is overwritten.
3. **PNG first.** Write `crop_png` to a temp file `root / f".tmp-{random}.part"`, `flush` and `fsync`, then `os.link(tmp, final_png)` and unlink the temp. `os.link` fails with `FileExistsError` if the name appeared in the meantime, which sends the loop back to step 2; a plain `os.replace` would silently overwrite. If the filesystem refuses hard links the logger falls back to `os.replace` after an existence check.
4. **JSON last.** Build the object with exactly these keys: `correction_id`, `page {page_id, page_number}`, `row {row_id, line_number}`, `field`, `ai_value`, `corrected_value`, `previous_value`, `bbox`, `crop_file` (`"<id>.png"`), `crop_url`, `model_used`, `corrected_at` (`YYYY-MM-DDTHH:MM:SSZ`). Serialise with `json.dumps(obj, ensure_ascii=False, indent=2)`, encode UTF-8, and publish with the same temp-then-link step.
5. If step 4 fails, delete the PNG written in step 3 and re-raise as `CorrectionLogError`. Temp files are always removed in `finally`.
6. If the crop cannot be produced (the Page_Image is missing from the store), `row_service` never calls `write`, so no JSON exists (Requirement 7, criterion 20).

Rules: `crop_file` is a bare file name relative to the Corrections_Dir, never absolute, never containing `..`. The record contains no API key, no environment values and no image bytes. Page deletion never touches Crop_Copies (nothing in this spec deletes a Page). Crop_Copies are customer data and are never uploaded anywhere.

### Endpoint table

All endpoints are `def` handlers. Error bodies are `{error_code, message, message_ur, ...}`. Reader errors carry `page_id`; `READER_BUSY`, `READER_RATE_LIMITED`, `READER_TIMEOUT` and `READER_UNREACHABLE` also carry `retry_after_seconds: 60` and the header `Retry-After: 60`.

| Method and path | Success | Error status and codes |
| --- | --- | --- |
| `POST /pages` (multipart: `file`, optional `year`, `page_number`, `allow_duplicate`) | 201 `PageWithRows` | 422 `MISSING_REQUIRED_FIELD`, `INVALID_YEAR`, `INVALID_PAGE_NUMBER`, `IMAGE_EMPTY`, `IMAGE_UNSUPPORTED_FORMAT`, `IMAGE_UNDECODABLE`; 413 `IMAGE_TOO_LARGE`; 409 `PAGE_ALREADY_UPLOADED` (`page_id` of the existing page); reader errors per the gateway table |
| `GET /pages?status=&limit=&offset=` | 200 `Paginated[PageRead]`, newest first | 422 `INVALID_PAGINATION`, `VALIDATION_ERROR` (unknown `status`) |
| `GET /pages/{page_id}` | 200 `PageRead` | 404 `PAGE_NOT_FOUND` |
| `POST /pages/{page_id}/read` | 200 `PageWithRows` | 404 `PAGE_NOT_FOUND`, `PAGE_IMAGE_MISSING`; 409 `PAGE_ALREADY_READ`, `PAGE_READ_IN_PROGRESS`; reader errors |
| `GET /pages/{page_id}/image` | 200 image bytes, `Cache-Control: private, no-store` | 404 `PAGE_NOT_FOUND`, `PAGE_IMAGE_MISSING` |
| `GET /pages/{page_id}/rows?status=&limit=&offset=` | 200 `Paginated[PageRowRead]` by `line_number` | 404 `PAGE_NOT_FOUND`; 422 `INVALID_PAGINATION` |
| `GET /pages/{page_id}/rows/{row_id}` | 200 `PageRowRead` | 404 `PAGE_NOT_FOUND`, `ROW_NOT_FOUND` |
| `PATCH /pages/{page_id}/rows/{row_id}` | 200 `RowEditResponse` | 404 as above; 409 `ROW_ALREADY_CONFIRMED`, `ROW_ALREADY_REJECTED`; 422 `NO_FIELDS_TO_UPDATE`, `INVALID_AMOUNT`, `FLOAT_MONEY_VALUE`, `INVALID_DATE_FORMAT`, `INVALID_ENTRY_TYPE`, `VALIDATION_ERROR` |
| `POST /pages/{page_id}/rows/{row_id}/confirm` | 200 `PageRowRead` | 404 `PAGE_NOT_FOUND`, `ROW_NOT_FOUND`, `CUSTOMER_NOT_FOUND`; 409 `ROW_ALREADY_CONFIRMED`, `ROW_ALREADY_REJECTED`, `DUPLICATE_ENTRY`; 422 `ROW_INCOMPLETE` (+ `missing_fields`) |
| `POST /pages/{page_id}/rows/{row_id}/reject` | 200 `PageRowRead` | 404 as above; 409 `ROW_ALREADY_CONFIRMED`, `ROW_ALREADY_REJECTED` |
| `POST /pages/{page_id}/rows/{row_id}/restore` | 200 `PageRowRead` | 404 as above; 409 `ROW_NOT_REJECTED` |
| `GET /pages/{page_id}/rows/{row_id}/crop` | 200 `image/png`, `Cache-Control: private, no-store` | 404 `PAGE_NOT_FOUND`, `ROW_NOT_FOUND`, `PAGE_IMAGE_MISSING` |
| `GET /pages/{page_id}/rows/{row_id}/customer-matches` | 200 `MatchResult` | 404 `PAGE_NOT_FOUND`, `ROW_NOT_FOUND` |
| `POST /pages/{page_id}/rows/{row_id}/customer` (`link` or `create_new`) | 200 (link) or 201 (create) `CustomerActionResponse` | 404 `PAGE_NOT_FOUND`, `ROW_NOT_FOUND`, `CUSTOMER_NOT_FOUND`; 409 `ROW_ALREADY_CONFIRMED`, `ROW_ALREADY_REJECTED`; 422 `VALIDATION_ERROR` |
| `GET /customer-matches?name=` | 200 `MatchResult` | 422 `MISSING_REQUIRED_FIELD` (no `name`), `VALIDATION_ERROR` (over 200 characters) |
| `POST /pages/{page_id}/confirm-all` (optional body `{acknowledge_total_mismatch}`) | 200 `ConfirmAllResponse` | 404 `PAGE_NOT_FOUND`; 409 `TOTAL_MISMATCH_UNACKNOWLEDGED` |
| `GET /pages/{page_id}/audit-report` | 200 `AuditReportRead` | 404 `PAGE_NOT_FOUND`; 409 `REPORT_NOT_AVAILABLE` |
| `POST /imports` (multipart: `files` repeated, optional `year`) | 202 `ImportRead` + `rejected_files` | 422 `MISSING_REQUIRED_FIELD`, `TOO_MANY_PAGES`, `NO_VALID_PAGES` (+ `rejected_files`), `INVALID_YEAR`; 413 `IMPORT_TOO_LARGE` |
| `GET /imports/{import_id}` | 200 `ImportRead` | 404 `IMPORT_NOT_FOUND` |
| `POST /imports/{import_id}/resume` | 202 requeued, 200 nothing to do | 404 `IMPORT_NOT_FOUND`; 409 `IMPORT_IN_PROGRESS` |
| `POST /imports/{import_id}/audit-reports?reference_date=` | 200 `{import_id, reference_date, reports: [AuditReportRead]}` | 404 `IMPORT_NOT_FOUND`; 422 `INVALID_DATE_FORMAT` |

Notes on the table:

- `POST /pages/{id}/read` returns 200 (not 201) because no new resource is created. A `queued` Page (import work waiting for the worker) answers `PAGE_READ_IN_PROGRESS`.
- Route order: `GET /customer-matches` lives in its own router so it cannot collide with `/pages/{page_id}`.
- `NO_VALID_PAGES` returns 422 with `rejected_files` in the body. The extra key is allowed for this one code and is added through the `extra` parameter of `page_error`.
- The pagination dependency parses `limit` and `offset` from raw strings (default 50 and 0, `limit` 1..200, `offset` >= 0) and raises `INVALID_PAGINATION` for anything else, including `1.5`, `abc` and an empty value.
- Image responses add `X-Content-Type-Options: nosniff`.

### Pydantic schemas (`schemas/page_review.py`, `schemas/imports.py`)

```python
Confidence = Literal["high", "medium", "low"]
PageStatus = Literal["queued", "reading", "pending_read", "ready_for_review", "reviewed"]
RowStatus  = Literal["proposed", "confirmed", "rejected"]
LinkStatus = Literal["unresolved", "auto_exact", "shopkeeper"]

class FieldState(BaseModel, Generic[V]):
    current: V | None
    ai: V | None
    confidence: Confidence
    unclear: bool
    edited: bool
    raw_text: str | None

class RowFields(BaseModel):
    date: FieldState[str]
    customer: FieldState[str]
    item: FieldState[str]
    amount_paisa: FieldState[int]
    type: FieldState[Literal["udhaar", "jama"]]

class BBoxRead(BaseModel):  x_min: float; y_min: float; x_max: float; y_max: float

class CustomerLinkRead(BaseModel):
    customer_id: str | None; customer_name: str | None; link_status: LinkStatus

class MatchCandidate(BaseModel):
    customer_id: str; customer_name: str; score: int
    matched_string: str; matched_via: Literal["name", "alias"]

class NewCustomerSuggestion(BaseModel):
    suggestion: Literal["new_customer"]; proposed_name: str

class MatchResult(BaseModel):
    status: Literal["exact", "probable", "ambiguous", "none"]
    candidates: list[MatchCandidate]
    suggestion: NewCustomerSuggestion | None

class PageRowRead(BaseModel):
    row_id: str; page_id: str; line_number: int; status: RowStatus
    fields: RowFields
    bbox: BBoxRead; crop_url: str
    warnings: list[str]
    missing_fields: list[str]; complete: bool; eligible_for_confirm_all: bool
    customer_link: CustomerLinkRead
    match: MatchResult | None            # live for proposed rows, null otherwise
    entry_id: str | None; entry_status: Literal["proposed", "confirmed"] | None
    duplicate_of_entry_ids: list[str]

class Notice(BaseModel):  code: str; message: str; message_ur: str
class RowEditResponse(PageRowRead):  notices: list[Notice] = []

class ArithmeticRead(BaseModel):
    written_total_paisa: int; computed_total_paisa: int; difference_paisa: int
    mismatch: bool; excluded_row_count: int

class PageRead(BaseModel):
    page_id: str; status: PageStatus
    page_number: int | None; year: int | None; import_batch_id: str | None
    schema_name: str | None
    model_used: str | None; fallback_used: bool; models_tried: list[str]
    arithmetic: ArithmeticRead | None
    warnings: list[str]
    last_error_code: str | None; read_attempts: int
    row_counts: dict[Literal["proposed", "confirmed", "rejected"], int]
    created_at: datetime

class PageWithRows(PageRead):  rows: list[PageRowRead]

class Paginated(BaseModel, Generic[T]):  items: list[T]; total: int; limit: int; offset: int

class RowPatch(BaseModel):                 # Any-typed on purpose, validated by row_rules.validate_patch
    model_config = ConfigDict(extra="forbid")
    date: Any = None; customer: Any = None; item: Any = None; amount_paisa: Any = None; type: Any = None

class LinkCustomerBody(BaseModel):    action: Literal["link"]; customer_id: str; save_alias: bool = False
class CreateCustomerBody(BaseModel):  action: Literal["create_new"]; name: str | None = None; save_alias: bool = False
# CustomerActionBody = Annotated[LinkCustomerBody | CreateCustomerBody, Field(discriminator="action")]

class CustomerActionResponse(BaseModel):
    row: PageRowRead; customer_id: str; customer_created: bool; alias_saved: bool

class ConfirmAllRequest(BaseModel):   acknowledge_total_mismatch: bool = False
class SkippedRow(BaseModel):          row_id: str; reason: str
class ConfirmAllResponse(BaseModel):
    confirmed: list[str]; skipped: list[SkippedRow]; confirmed_count: int; skipped_count: int

class RejectedFile(BaseModel):  position: int; error_code: str; page_id: str | None = None
class ImportPageRead(BaseModel): page_id: str; page_number: int; status: PageStatus; last_error_code: str | None
class ImportRead(BaseModel):
    import_id: str; status: Literal["processing", "completed", "completed_with_errors"]
    year: int | None; created_at: datetime
    counts: dict[PageStatus, int]; pages: list[ImportPageRead]; rejected_files: list[RejectedFile]

class GapRead(BaseModel):   customer_key; display_name; customer_id: str | None; gap_days: int; last_jama_date: str | None; outstanding_paisa: int
class OccurrenceRead(BaseModel): page_id; page_number: int | None; line_number: int; row_id
class DuplicateRead(BaseModel):  customer_key; amount_paisa: int; type; date; occurrences: list[OccurrenceRead]
class TotalsRead(BaseModel):
    written_total_paisa: int | None; computed_total_paisa: int | None
    difference_paisa: int | None; excluded_row_count: int | None
    status: Literal["match", "mismatch", "no_written_total", "not_read"]
class AuditReportRead(BaseModel):
    page_id; page_number: int | None; import_id: str; revision: int; generated_at: datetime
    reference_date: str | None; model_used: str | None
    totals: TotalsRead; suspicious_gaps: list[GapRead]; duplicate_lines: list[DuplicateRead]
```

- Every money field is `int`; no response model declares `float` for money. The only floats are the four bounding-box coordinates.
- `PageRead` exposes `model_used` and no separate `model_name`; Requirement 1, criterion 24 lists both and they are the same value (listed in Decisions).
- The row `date` and `amount_paisa` keys are fields inside `fields`, so a client reads `fields.amount_paisa.current`.

---

## Data Models

All new tables follow the ledger-core conventions: plural snake_case table names, `String` UUID4 primary keys generated in Python (`new_id()`), timezone-aware `DateTime`, legacy `Column(...)` declarations on `app.database.Base`, integer paisa in `BigInteger`, ISO dates as `String`. There are no hard deletes in the API, so foreign keys carry no `ON DELETE` action.

### `models/_ids.py`

```python
def new_id() -> str:    return str(uuid.uuid4())
def utcnow() -> datetime: return datetime.now(timezone.utc)
```

### `import_batches`

```python
class ImportBatch(Base):
    __tablename__ = "import_batches"
    id = Column(String, primary_key=True, default=new_id)
    year = Column(Integer, nullable=True)
    submitted_count = Column(Integer, nullable=False, default=0)     # files in the request
    rejected_files = Column(JSON, nullable=False, default=list)      # [{position, error_code, page_id}]
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    pages = relationship("Page", back_populates="batch", order_by="Page.page_number")
```

The batch status is derived from the Page statuses and is never stored.

### `pages`

```python
class Page(Base):
    __tablename__ = "pages"
    id = Column(String, primary_key=True, default=new_id)
    status = Column(String, nullable=False, default="pending_read")
    page_number = Column(Integer, nullable=True)
    year = Column(Integer, nullable=True)
    import_batch_id = Column(String, ForeignKey("import_batches.id"), nullable=True)

    image_key = Column(String, nullable=False)          # "<id>.jpg|png|webp", never client-supplied
    image_format = Column(String, nullable=False)       # jpeg | png | webp
    image_sha256 = Column(String(64), nullable=False)   # digest of the uploaded bytes

    schema_name = Column(String, nullable=True)
    model_used = Column(String, nullable=True)
    fallback_used = Column(Boolean, nullable=False, default=False)
    models_tried = Column(JSON, nullable=False, default=list)
    read_attempts = Column(Integer, nullable=False, default=0)
    last_error_code = Column(String, nullable=True)
    reading_started_at = Column(DateTime(timezone=True), nullable=True)
    read_at = Column(DateTime(timezone=True), nullable=True)

    written_total_paisa = Column(BigInteger, nullable=True)     # ArithmeticFlag, all null when absent
    computed_total_paisa = Column(BigInteger, nullable=True)
    difference_paisa = Column(BigInteger, nullable=True)
    arithmetic_mismatch = Column(Boolean, nullable=True)
    excluded_row_count = Column(Integer, nullable=True)
    warnings = Column(JSON, nullable=False, default=list)

    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    batch = relationship("ImportBatch", back_populates="pages")
    rows = relationship("PageRow", back_populates="page", order_by="PageRow.line_number")

    __table_args__ = (
        CheckConstraint("status IN ('queued','reading','pending_read','ready_for_review','reviewed')", name="ck_page_status"),
        CheckConstraint("page_number IS NULL OR page_number >= 1", name="ck_page_number"),
        CheckConstraint("year IS NULL OR (year >= 1900 AND year <= 2100)", name="ck_page_year"),
        Index("ix_pages_status", "status"),
        Index("ix_pages_image_sha256", "image_sha256"),      # not unique: allow_duplicate=true
        Index("ix_pages_import_batch_id", "import_batch_id"),
        Index("ix_pages_created_at", "created_at"),
    )
```

### `page_rows`

Five fields times six columns, written out so each is typed (money in `BigInteger`). Naming: `<field>_ai`, `<field>_current`, `<field>_confidence`, `<field>_unclear`, `<field>_raw`, `<field>_edited`, with the money field named `amount_paisa_*`.

```python
class PageRow(Base):
    __tablename__ = "page_rows"
    id = Column(String, primary_key=True, default=new_id)
    page_id = Column(String, ForeignKey("pages.id"), nullable=False)
    line_number = Column(Integer, nullable=False)
    status = Column(String, nullable=False, default="proposed")      # proposed | confirmed | rejected

    # date (ISO text)
    date_ai = Column(String, nullable=True);      date_current = Column(String, nullable=True)
    date_confidence = Column(String, nullable=False); date_unclear = Column(Boolean, nullable=False)
    date_raw = Column(String, nullable=True);     date_edited = Column(Boolean, nullable=False, default=False)
    # customer (free text as written)
    customer_ai = Column(String, nullable=True);  customer_current = Column(String, nullable=True)
    customer_confidence = Column(String, nullable=False); customer_unclear = Column(Boolean, nullable=False)
    customer_raw = Column(String, nullable=True); customer_edited = Column(Boolean, nullable=False, default=False)
    # item
    item_ai = Column(String, nullable=True);      item_current = Column(String, nullable=True)
    item_confidence = Column(String, nullable=False); item_unclear = Column(Boolean, nullable=False)
    item_raw = Column(String, nullable=True);     item_edited = Column(Boolean, nullable=False, default=False)
    # amount (integer paisa)
    amount_paisa_ai = Column(BigInteger, nullable=True); amount_paisa_current = Column(BigInteger, nullable=True)
    amount_paisa_confidence = Column(String, nullable=False); amount_paisa_unclear = Column(Boolean, nullable=False)
    amount_paisa_raw = Column(String, nullable=True); amount_paisa_edited = Column(Boolean, nullable=False, default=False)
    # type
    type_ai = Column(String, nullable=True);      type_current = Column(String, nullable=True)
    type_confidence = Column(String, nullable=False); type_unclear = Column(Boolean, nullable=False)
    type_raw = Column(String, nullable=True);     type_edited = Column(Boolean, nullable=False, default=False)

    bbox_x_min = Column(Float, nullable=False); bbox_y_min = Column(Float, nullable=False)
    bbox_x_max = Column(Float, nullable=False); bbox_y_max = Column(Float, nullable=False)
    warnings = Column(JSON, nullable=False, default=list)

    customer_id = Column(String, ForeignKey("customers.id"), nullable=True)
    link_status = Column(String, nullable=False, default="unresolved")  # unresolved | auto_exact | shopkeeper
    entry_id = Column(String, ForeignKey("entries.id"), nullable=True)

    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    page = relationship("Page", back_populates="rows")

    __table_args__ = (
        UniqueConstraint("page_id", "line_number", name="uq_page_row_line"),
        UniqueConstraint("entry_id", name="uq_page_row_entry"),
        CheckConstraint("status IN ('proposed','confirmed','rejected')", name="ck_page_row_status"),
        CheckConstraint("link_status IN ('unresolved','auto_exact','shopkeeper')", name="ck_page_row_link"),
        CheckConstraint("line_number >= 1", name="ck_page_row_line"),
        CheckConstraint("amount_paisa_current IS NULL OR amount_paisa_current >= 0", name="ck_page_row_amount"),
        CheckConstraint("date_confidence IN ('high','medium','low') AND customer_confidence IN ('high','medium','low') "
                        "AND item_confidence IN ('high','medium','low') AND amount_paisa_confidence IN ('high','medium','low') "
                        "AND type_confidence IN ('high','medium','low')", name="ck_page_row_confidence"),
        Index("ix_page_rows_page_status", "page_id", "status"),
        Index("ix_page_rows_customer_id", "customer_id"),
    )
```

Design notes:

- ghost_reader allows an amount of `0` (`PaisaInt` is `ge=0`). The row stores it unchanged as both AI and Current value, so `ck_page_row_amount` allows `>= 0`. A zero amount is not unclear; it is a Missing_Field (`amount_paisa` must be positive), so the row cannot be confirmed until the shopkeeper edits it to 1 or more. PATCH enforces 1..999,999,999,999 and the ledger-core `ck_entry_amount_positive` constraint remains the last guard.
- `edited` is stored, not derived, so `1 -> 2 -> 1` still counts as edited and Field_Confidence stays `high`.
- The unique `entry_id` (NULLs allowed on both SQLite and PostgreSQL) means one Entry can belong to one row at most.
- Money: `amount_paisa_*` are `BigInteger` (the value ceiling is 999,999,999,999, which also fits SQLite's 64-bit integer).

### `audit_reports`

```python
class AuditReportRow(Base):
    __tablename__ = "audit_reports"
    id = Column(String, primary_key=True, default=new_id)
    page_id = Column(String, ForeignKey("pages.id"), nullable=False, unique=True)
    import_batch_id = Column(String, ForeignKey("import_batches.id"), nullable=False)
    revision = Column(Integer, nullable=False, default=1)
    generated_at = Column(DateTime(timezone=True), nullable=False)
    reference_date = Column(String, nullable=True)            # ISO text
    model_used = Column(String, nullable=True)
    totals_status = Column(String, nullable=False)            # match | mismatch | no_written_total | not_read
    payload = Column(JSON, nullable=False)                    # {"totals": {...}, "suspicious_gaps": [...], "duplicate_lines": [...]}
    __table_args__ = (
        CheckConstraint("revision >= 1", name="ck_audit_report_revision"),
        Index("ix_audit_reports_import", "import_batch_id"),
    )
```

All money inside `payload` is a JSON integer. Python reads JSON integers back as `int`, so the integer-paisa rule survives the round trip on both databases.

### Entity relationships

```mermaid
erDiagram
    import_batches ||--o{ pages : "groups"
    pages ||--o{ page_rows : "has"
    pages ||--o| audit_reports : "analysed by"
    import_batches ||--o{ audit_reports : "contains"
    customers ||--o{ page_rows : "linked from"
    entries ||--o| page_rows : "created by confirm"
    customers ||--o{ customer_aliases : "has"
    customers ||--o{ entries : "has"
```

### Alembic migration plan

- One new revision, `down_revision = "d376991b72f7"`, generated with `alembic revision --autogenerate -m "page review tables"` after the models are imported in `app/models/__init__.py`, then reviewed by hand (the file is edited, not trusted blindly).
- `upgrade()` creates, in order: `import_batches`, `pages` (FK to batches), `page_rows` (FKs to pages, customers, entries), `audit_reports`; then the indexes. No existing table is altered, so nothing in `customers`, `entries` or `audit_records` changes and `uq_confirmed_photo_entry` is untouched.
- `downgrade()` drops in reverse order and drops the indexes first. No PostgreSQL enum types are created (statuses are `String` plus `CheckConstraint`), so unlike the first revision there is no enum cleanup block.
- `env.py` already uses `render_as_batch` for SQLite and reads `DATABASE_URL`; no change is needed.
- Migration tests (file-backed SQLite under the pytest base temp directory, `alembic.command.upgrade/downgrade` with a `Config("alembic.ini")`):
  1. `upgrade head` on an empty database creates all eight tables.
  2. Upgrade a database that already holds a Customer and a confirmed Entry from the first revision; those rows survive and the new tables are empty.
  3. `downgrade d376991b72f7` removes only the four new tables, then `upgrade head` works again.
  4. After `upgrade head`, `alembic.autogenerate.compare_metadata` reports no differences between the models and the database.

---

## Configuration

| Variable | Default | Meaning |
| --- | --- | --- |
| `DATABASE_URL` | `sqlite:///./dev.db` | Existing. PostgreSQL in production |
| `GEMINI_API_KEY` | none | Existing. Read only by `GeminiReader`; page-review never reads or logs it |
| `GHOST_READER_MODEL` | package default | Existing ghost_reader override for the primary model |
| `GHOST_READER_FALLBACK_MODEL` | empty (off) | Optional fallback model name; active only when non-blank after stripping and different from the primary |
| `PAGE_IMAGE_DIR` | `backend/page_images` (gitignored) | Image_Store root. Already configurable; point it at a mounted persistent disk later with no code change |
| `CORRECTIONS_DIR` | `backend/corrections` (gitignored) | Correction_Record and Crop_Copy directory. Already configurable; point it at a mounted persistent disk later with no code change |
| `READER_BUSY_RETRIES` | `2` | Primary retries after `busy`, clamped to 0..2 |
| `READER_BUSY_BACKOFF_SECONDS` | `2,6` | Waits before retry 1 and retry 2 |
| `READER_TIMEOUT_SECONDS` | `60` | Per-attempt timeout passed to `GeminiReader` |
| `PAGE_REVIEW_RECOVER_ON_STARTUP` | `true` | Requeue interrupted reads at process start (tests set `false`) |

Both `.env.example` files list these names with empty values. The root `.env.example` is left to the root owner; the backend one is updated in this spec. Names only, no secret values; `backend/.env.example` gains:

```text
# Page images (default: backend/page_images, gitignored). Lost on Render free restarts.
PAGE_IMAGE_DIR=
# Correction_Records and Crop_Copies (default: backend/corrections, gitignored). Generate the corpus locally.
CORRECTIONS_DIR=
# Optional second model, one attempt after busy or model_unavailable. Empty = off.
GHOST_READER_FALLBACK_MODEL=
# Busy retry policy (defaults 2 retries, waits 2 and 6 seconds)
READER_BUSY_RETRIES=
READER_BUSY_BACKOFF_SECONDS=
READER_TIMEOUT_SECONDS=
PAGE_REVIEW_RECOVER_ON_STARTUP=
```

## Security and Privacy

- **No static mount.** `PAGE_IMAGE_DIR` and `CORRECTIONS_DIR` are never served by `StaticFiles`; images leave only through `GET /pages/{id}/image` and `.../crop`, with `Cache-Control: private, no-store` and `X-Content-Type-Options: nosniff`.
- **Path safety.** Store keys are UUID-derived and regex-checked, Correction file names are UUID-derived, and both resolve inside their root before any write. Client file names are never used.
- **No secrets.** Settings hold no key. `ReadError.message` and `.details` are never read by the gateway, logged or returned, so a provider message cannot leak; a test injects a fake secret into a `ReadError` and scans responses, audit snapshots, Correction files and captured logs.
- **No customer data in logs.** Log lines carry ids, status names, error codes, counts and exception class names only; never names, amounts, dates or image bytes.
- **No third parties.** The only outbound call is the Gemini request made inside `ghost_reader`. The corrections directory stays on the server and is gitignored together with the image directory.
- **Single-shopkeeper mode has no authentication** (same as ledger-core). Anyone who can reach the API can read page images; a deployment must put access control in front before real customer pages are uploaded.
- **Upload hardening.** `BodySizeLimitMiddleware` (413 before parsing), bounded reads (`MAX_IMAGE_BYTES + 1`), Pillow's decompression-bomb guard inside `prepare_image`, and a 30-file cap.

## Packaging and Deployment

- `backend/requirements.txt` gains (versions pinned, per Requirement 9, criterion 18):

```text
-e ../ghost_reader
python-multipart==0.0.33
Pillow==12.3.0
```

  The editable path is resolved from the current directory, so installs run from `backend/` (`pip install -r requirements.txt`). `backend/pyproject.toml` also gets `dependencies = ["ghost-reader==0.1.0", "python-multipart==0.0.33", "Pillow==12.3.0"]` as documentation of the same pins.
- Installing `ghost_reader` pulls `google-genai`, `mcp`, `pyyaml` and their dependencies (the dry-run listed `mcp-1.30.0`, `google-genai-1.75.0`, `cryptography`, `requests`, `websockets` among others). They are not used by the backend at runtime beyond `GeminiReader`, but they enlarge the install; a future split of `ghost_reader` into core and MCP extras would trim it.
- **Render.** The build needs the sibling `ghost_reader/` folder, so the service root should be the repository root, with:
  - Build: `cd backend && pip install -r requirements.txt && alembic upgrade head`
  - Start: `cd backend && uvicorn app.main:app --host 0.0.0.0 --port $PORT`
  - Env: `PYTHON_VERSION` (a 3.12 patch release), `DATABASE_URL`, `GEMINI_API_KEY`, `WEB_CONCURRENCY=1`.
  A service root of `backend/` may not see `../ghost_reader`; if so, vendor the package or build from the repository root.
- **Storage durability (decided).** The hosted demo accepts ephemeral storage. The Render free tier keeps no disk across restarts and redeploys, so `PAGE_IMAGE_DIR` and `CORRECTIONS_DIR` are emptied each time. Plainly:
  - **Durable on Render:** everything in the database (Pages, Page_Rows, Entries, Customers, Aliases, Balances, Audit_Records, Audit_Reports), as long as `DATABASE_URL` points at a persistent PostgreSQL database and not the container's SQLite file.
  - **Not durable on Render:** Page_Images and the corrections folder (Correction_Records and Crop_Copies). After a restart a Page record survives but its photo is gone, so `GET /pages/{id}/image`, the crop endpoint and `POST /pages/{id}/read` answer `PAGE_IMAGE_MISSING`, and `pending_read` pages cannot be retried without a new upload (`allow_duplicate=true`). A Crop_Copy written on Render is lost on the next restart.
  - **Consequence:** the hosted demo is not a place where corrections accumulate. The corrections corpus and the step-5 regression tests are produced locally: the developer runs a local backend, reviews pages there, and the files land in the local `backend/corrections/` (gitignored).
  - **Configuration.** `PAGE_IMAGE_DIR` and `CORRECTIONS_DIR` are already environment variables, with defaults `backend/page_images` and `backend/corrections`, both gitignored. A persistent disk can be mounted later by pointing the two variables at it; no code change is needed.
  - **Swap point kept.** The `ImageStore` protocol (save, load, exists, delete) stays the only thing the services see, so a database-blob or object-store backend can replace `LocalImageStore` without an API change.

## Changes Outside This Spec's New Modules

This section lists every edit to existing code, so a reviewer can see the blast radius. Each is behaviour-preserving for current clients, and the existing ledger-core and ghost_reader suites are the safety net.

### backend (ledger-core code)

| File | Change |
| --- | --- |
| `app/errors.py` | `app_error(status, code, message, *, extra=None, headers=None)`. `extra` is a dict merged into `detail`; `headers` is passed to `HTTPException`. Existing call sites are unchanged |
| `app/main.py` | `_error_body(code, message, extra=None)` copies only the keys `message_ur`, `page_id`, `retry_after_seconds`, `missing_fields` from `detail` when present. The validation handler adds `message_ur` only when the request path starts with `/pages`, `/imports` or `/customer-matches` and the code is in the catalog. Adds `lifespan` (startup recovery), the three new routers and `BodySizeLimitMiddleware`. Existing bodies for existing endpoints stay byte-identical |
| `app/services/entry_service.py` (new, extracted) | `create_entry_record(db, *, customer, amount_paisa, entry_type, entry_date, source, notes, confidence_*, initial_status) -> Entry` does what `create_entry` does up to and including `write_audit`, without commit. `confirm_entry_record(db, entry) -> Entry` does the already-confirmed check, the duplicate check for photo-sourced entries, the status change, `flush` and `write_audit("entry.confirm")`, converting `IntegrityError` into `app_error(409, "DUPLICATE_ENTRY", ...)`, without commit. `snapshot`, `validate_iso_date`, `is_photo_sourced`, `find_confirmed_duplicate` move here |
| `app/routers/entries.py` | `create_entry` and `confirm_entry` call the service functions, then `db.commit()`; on `HTTPException` they `db.rollback()` and re-raise. `unconfirm`, `delete`, `update` keep their code but import `snapshot` from the service |
| `app/services/customer_service.py` (new, extracted) | `create_customer_record(db, name, actor)` and `create_alias_record(db, customer, alias)` (raises `ALIAS_ALREADY_EXISTS` as today), no commit |
| `app/routers/customers.py` | `create_customer` and `create_alias` call the service functions and commit |
| `app/models/__init__.py` | Imports and exports `Page`, `PageRow`, `ImportBatch`, `AuditReportRow` |
| `tests/conftest.py` | Network guard, env scrubbing, fixtures for the new seams. The existing `db` and `client` fixtures are unchanged |
| `pyproject.toml` | `addopts = "--tb=short -q --basetemp=.pytest_tmp"` and the dependency block |
| `requirements.txt`, `.env.example` | As above |
| `../.gitignore` | Adds `backend/corrections/`, `backend/page_images/`, `.pytest_tmp/` |

New audit action types (free strings in `audit_records`, no schema change). Ledger-core's design table and requirements text get these rows:

| `action_type` | `record_type` | Actor | Written when |
| --- | --- | --- | --- |
| `page.upload` | `page` | `shopkeeper` | Page stored (single upload or import file) |
| `page.create` | `page` | `shopkeeper` | First successful read, carries `model_used`, `fallback_used`, `models_tried` |
| `page.read_failed` | `page` | `system` | A read ended in failure (code and `models_tried` in the snapshot) |
| `page_row.create` | `page_row` | `system` | Each row created from a ReadResult |
| `page_row.update` | `page_row` | `shopkeeper` | Each changed field in a PATCH |
| `page_row.confirm` | `page_row` | `shopkeeper` | Row confirmed |
| `page_row.reject` | `page_row` | `shopkeeper` | Row rejected |
| `page_row.restore` | `page_row` | `shopkeeper` | Row restored |
| `page_row.link_customer` | `page_row` | `system` (auto exact) or `shopkeeper` | Customer link set |
| `import.create` | `import` | `shopkeeper` | Import batch created |

The ledger-core requirements example Source `photo:page3:row7` should change to `page:<page_id>:row3`, as noted in the page-review requirements.

### ghost_reader

| File | Change |
| --- | --- |
| `readers/gemini.py` `classify_error` | After the existing 408/504, 429, 401/403 checks add `if status == 503: return "busy"` and `if status == 404: return "model_unavailable"`. The name-based timeout detection and the 400 API-key rule stay after them. Update the docstring to list six kinds |
| `errors.py` | `ReadError` docstring lists `busy` and `model_unavailable` |
| `__init__.py` | Export `prepare_image`, `parse_date_text`, `normalise_digits`, `ReadError`, `ImageError`, `ConfigError`, `PageReader`, `RawPage`, `RawRow`, `RawCell`, `ArithmeticFlag` so the backend imports only from the package root. A test asserts every `__all__` name resolves |
| `mcp_server.py` | No code change: `read_page_tool` already returns `exc.kind` as the error type |
| `POWER/POWER.md` | Add `busy` and `model_unavailable` to the list of error types |
| Tests to update | `tests/test_gemini_reader.py` (add `StatusError(503) -> busy`, `StatusError(404) -> model_unavailable` to both parametrisations); `tests/test_gemini_sanity.py::test_classify_error` (two asserts); `tests/test_gemini_properties.py` (the `_codes` strategy already includes 503; the allowed-kind sets at the two assertions gain `busy`, `model_unavailable`); `tests/test_mcp.py` (parametrised kinds gain the two); `tests/test_pipeline_status_failures.py` (kind list gains the two) |
| New test | A Hypothesis property: for any integer HTTP status (and `None`), `classify_error` returns one of the six classifier kinds, 503 gives `busy`, 404 gives `model_unavailable`, and the existing statuses keep their kinds |
| Specs | `.kiro/specs/ghost-reader` requirements 3.10, the design "Failures" section, the `ReadError.kind` Literal and a task under the Gemini reader group get the same two kinds |

---

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Reflection and consolidation

The prework classified every acceptance criterion of Requirements 1 to 10. Criteria that are single-case behaviour, wiring, policy, or configuration became example or smoke tests and are not repeated here. The testable criteria were consolidated as follows:

- 1.3, 1.6, 1.8, 1.10, 2.1 and 5.6 all describe "bad input leaves no trace" or "names come from ids". One property (Property 17) covers upload and import validation.
- 1.13 to 1.18, 1.20, 1.21, 1.23, 4.13, 5.11 and 9.1 all describe what happens to a ReadResult when it becomes rows. One property (Property 10) covers it.
- 3.17 to 3.19, 1.22 and 9.15 describe the Entry that confirm creates; 3.20 to 3.22 and 9.16 describe what must not change when confirm fails. These are two sides of one atomic operation (Property 23).
- 3.13, 3.14, 7.1, 7.2 and 7.15 are all "a log entry exists exactly when a field really changed" (Property 7). 7.3 to 7.5 and 7.9 are one round trip (Property 5). 7.6 to 7.8, 7.19, 7.21 and 7.22 are one file-set property (Property 6).
- 8.7 to 8.11 are one retry property (Property 11). 8.22 and 8.29 are the fallback call sequence (Property 12). 8.24 to 8.26 and 1.27 are one metadata property (Property 13). 8.23 and 8.27 are one restriction property (Property 14). 8.20 and 8.21 are one gating property (Property 15). 8.13 and 8.17 are Property 16.
- 6.7 to 6.9 are Property 19; 6.11 to 6.14 Property 20; 6.15 and 6.16 Property 21; 6.4, 6.17 to 6.19 Property 22.
- 2.7 to 2.10 are one crop property (Property 4); its render half also covers the 1,600 pixel rule.
- 3.16, 3.23 to 3.26 and 4.23 are one state-machine property (Property 9). 3.27 to 3.32 are Property 24. 3.33, 1.21, 5.19 and 9.3 are Property 25.
- 1.26, 3.1, 9.11 and 9.12 are one pagination property (Property 26).
- 7.10, 8.26 (key part), 9.4 and 9.7 are one secrets property (Property 27).
- 4.1, 4.2 and 4.4 are Property 1. 4.5 to 4.12 are Property 2. 4.18 to 4.20 are Property 3.
- 8.1 to 8.3 and 8.6 are one ghost_reader classifier property (Property 28).

Mapping to Requirement 10 property tests:

| Requirement 10 id | Property | Requirement 10 id | Property |
| --- | --- | --- | --- |
| PBT-PR-1 | 1 | PBT-PR-10 | 24 |
| PBT-PR-2 | 2 | PBT-PR-11 | 25 |
| PBT-PR-3 | 4 | PBT-PR-12 | 22 |
| PBT-PR-4 | 5 | PBT-PR-13 | 9 |
| PBT-PR-5 | 7 | PBT-PR-14 | 12 |
| PBT-PR-6 | 11 | PBT-PR-15 | 13 |
| PBT-PR-7 | 19 | PBT-PR-16 | 14 |
| PBT-PR-8 | 20 | PBT-PR-17 | 15 |
| PBT-PR-9 | 21 | PBT-PR-18 | 6 |

Properties 3, 8, 10, 16, 17, 18, 23, 26, 27 and 28 are additional to Requirement 10 and cover criteria the 18 named tests do not reach.

### Criterion coverage by test type

| Criteria | Covered by |
| --- | --- |
| 1.1, 1.2, 1.4, 1.5, 1.7, 1.11, 1.19, 1.24, 1.25 | Example tests (`test_pages_api.py`) |
| 1.3, 1.6, 1.8, 1.10, 2.1 | Property 17 |
| 1.9 | Example (boundary) plus middleware unit test |
| 1.12, 8.13, 8.17 | Property 16 |
| 1.13 to 1.18, 1.20 to 1.23, 4.13, 5.11, 9.1 | Property 10 (and 23 for the Source string) |
| 1.26, 3.1, 9.11, 9.12 | Property 26 |
| 1.27, 8.24 to 8.26 | Property 13 |
| 2.2, 2.4 to 2.6, 2.11, 2.12, 3.2 to 3.5, 3.11, 3.12, 3.15, 3.31, 3.34 | Example tests |
| 2.3, 2.13, 2.14, 7.13, 8.30, 9.5, 9.6, 9.18 | Smoke and static checks |
| 2.7 to 2.10 | Property 4 |
| 3.6 to 3.10, 9.2 | Property 8 |
| 3.13, 3.14, 7.1, 7.2, 7.15 | Property 7 |
| 3.16, 3.23 to 3.26, 4.23 | Property 9 |
| 3.17 to 3.22, 1.22, 9.15, 9.16 | Property 23 |
| 3.27 to 3.30, 3.32 | Property 24 |
| 3.33, 1.21, 5.19, 9.3 | Property 25 |
| 4.1, 4.2, 4.4 | Property 1; 4.3 example |
| 4.5 to 4.12 | Property 2 |
| 4.14 to 4.17, 4.21, 4.22 | Example tests |
| 4.18 to 4.20 | Property 3 |
| 5.1 to 5.5, 5.15 to 5.18, 5.20, 6.1 to 6.3, 6.5, 6.6 | Example tests |
| 5.6 to 5.8 | Property 17 |
| 5.9, 5.10, 5.12 to 5.14, 8.19 | Property 18 |
| 6.7 to 6.9 | Property 19 |
| 6.10 to 6.14 | Property 20 |
| 6.15, 6.16 | Property 21 |
| 6.4, 6.17 to 6.19 | Property 22 |
| 7.3 to 7.5, 7.9 | Property 5 |
| 7.6 to 7.8, 7.19, 7.21, 7.22 | Property 6 |
| 7.10, 9.4, 9.7 | Property 27 |
| 7.11, 7.12, 7.16 to 7.18, 7.20, 7.23 | Example tests |
| 8.1 to 8.3, 8.6 | Property 28 (ghost_reader suite); 8.4, 8.5 examples there |
| 8.7 to 8.11 | Property 11 |
| 8.12, 8.14 to 8.16, 8.18, 8.28 | Example tests |
| 8.20, 8.21 | Property 15 |
| 8.22, 8.29 | Property 12 |
| 8.23, 8.27 | Property 14 |
| 9.8 to 9.10, 9.13, 9.17 | Example tests |
| 9.14 | Migration tests |
| 7.24, 8.31, 10.1 to 10.5, 10.23 | Process rules, not testable |

### Property 1: Name_Key is idempotent and ignores presentation differences

*For any* string `s`, `name_key(name_key(s)) == name_key(s)`. *For any* name `n` and any combination of inserted zero-width characters, tatweel, Arabic and Urdu diacritics, replacement of Urdu letters by their Arabic variants (`ی` by `ي` or `ى`, `ک` by `ك`, `ہ` by `ه`, `ا` by `أ` or `إ`), letter case changes, added punctuation and repeated whitespace, the Name_Key of the result equals the Name_Key of `n`.

**Validates: Requirements 4.1, 4.2, 4.4** (PBT-PR-1)

### Property 2: Matching returns bounded, ordered candidates and links only on exact

*For any* set of Customers (some soft-deleted, some with Aliases) and any written name, the Matching_Candidates satisfy: at most 5; one per Customer; none soft-deleted; integer scores from 80 to 100 in non-increasing order with ties broken by creation time; `score(a, b)` is an integer in 0..100 that equals 100 only when the two Name_Keys are equal; Match_Status follows the ordered rules (`ambiguous` for two or more scores of 100, `exact` only for exactly one score of 100, `ambiguous` when the top two are within 10, `probable` for a single leader at 80 to 99, `none` otherwise); a New_Customer_Suggestion appears exactly when the status is `none` and the text is not blank, with `proposed_name` equal to the trimmed text; and a row is linked automatically exactly when the status is `exact`, with `link_status` `auto_exact`, never otherwise.

**Validates: Requirements 4.5, 4.6, 4.7, 4.8, 4.9, 4.10, 4.11, 4.12** (PBT-PR-2)

### Property 3: Alias saving follows the Name_Key rule

*For any* Customer with a name and Aliases, any written text, and any `save_alias` flag, the response reports `alias_saved = true` and an Alias exists afterwards exactly when `save_alias` is true and the Name_Key of the written text differs from the Name_Key of the Customer's name and of every existing Alias; when `save_alias` is false no Alias is created.

**Validates: Requirements 4.18, 4.19, 4.20**

### Property 4: Crop geometry always yields a valid rectangle that contains a valid box

*For any* image size from 1x1 up to 4000x4000 and any bounding box (valid, inverted, out of range, NaN, infinite, boolean, or the full-page fallback), `compute_crop_rect` returns a rectangle inside the image with width and height of at least 1; when the box is valid and not the full page, the rectangle contains `[floor(x_min*W), ceil(x_max*W)] x [floor(y_min*H), ceil(y_max*H)]`; each dimension is at least `min(32, image dimension)`; for an invalid box or the full-page fallback the rectangle is the whole image. *For any* rendered crop, the longer side is at most 1,600 pixels (exactly 1,600 when the source rectangle was longer) and the output decodes as a PNG.

**Validates: Requirements 2.7, 2.8, 2.9, 2.10** (PBT-PR-3)

### Property 5: Correction_Record JSON round trip

*For any* Correction_Record (Urdu, Roman Urdu and English text including quotes and newlines, integer paisa, nullable `ai_value` and `previous_value`, nested `page` and `row` objects, `bbox`, `crop_file`, `crop_url`, nullable `model_used`), writing it and parsing the file as UTF-8 JSON gives an object equal to the one serialised, the file contains Urdu characters unescaped, and the key set is exactly the 12 keys of Requirement 7.

**Validates: Requirements 7.3, 7.4, 7.5, 7.9** (PBT-PR-4)

### Property 6: Correction files are a consistent, collision-safe, contained pair

*For any* sequence of correction writes, including injected id collisions, PNG failures and JSON failures, every JSON file has a PNG with the same base name, that PNG decodes as a PNG, `crop_file` is `<base>.png` with no leading slash and no `..` and resolves inside the Corrections_Dir, no existing file is overwritten, no temporary file remains, a failed PNG production leaves no JSON file, and a failed JSON write leaves no PNG from that operation.

**Validates: Requirements 7.6, 7.7, 7.8, 7.19, 7.21, 7.22** (PBT-PR-18)

### Property 7: Corrections follow real changes only

*For any* sequence of PATCH requests on a row (valid values, repeated values, rejected values, edits to previously unclear fields), the number of Correction_Records and of `page_row.update` Audit_Records equals the number of fields whose Current_Value actually changed, every record's `ai_value` equals the AI_Value of its field (null when the reader left it unclear), `previous_value` equals the Current_Value before that edit, and a rejected or no-op request writes nothing.

**Validates: Requirements 3.13, 3.14, 7.1, 7.2, 7.15** (PBT-PR-5)

### Property 8: Edit validation accepts normalised values and rejects the rest without changing the row

*For any* PATCH value: a valid `amount_paisa` in 1..999,999,999,999, a valid `type`, a date in ISO form or in Urdu-digit or Urdu-month-name form, and text within the length limits is stored normalised (dates as ISO), with that field's confidence set to `high`, its unclear flag cleared and `edited` true; any other value (a float such as `100.5`, a boolean, a string amount, an amount of 0 or above the ceiling, `null`, an impossible date, a type other than `udhaar` or `jama`, empty or over-long text) is answered with HTTP 422 and the specified error code, and the row, the Audit_Records and the corrections directory are unchanged.

**Validates: Requirements 3.6, 3.7, 3.8, 3.9, 3.10, 9.2**

### Property 9: Row status follows the three allowed transitions and the Page status follows the rows

*For any* sequence of edit, confirm, reject, restore, link and create-new actions on a row, only `proposed -> confirmed`, `proposed -> rejected` and `rejected -> proposed` change the status; every other action is answered with HTTP 409 and the specified code (`ROW_ALREADY_CONFIRMED`, `ROW_ALREADY_REJECTED` or `ROW_NOT_REJECTED`) and changes nothing; and after every action a Page that has been read is `reviewed` exactly when none of its rows is `proposed`, otherwise `ready_for_review`.

**Validates: Requirements 3.16, 3.23, 3.24, 3.25, 3.26, 4.23** (PBT-PR-13)

### Property 10: A ReadResult becomes rows without inventing anything

*For any* ReadResult produced by a FakeReader (0 to 200 rows, any mix of confidence, unclear cells, zero amounts, with and without an arithmetic flag, warnings and the full-page box), uploading the Page creates exactly one Page_Row per ProposedRow in order with `line_number` 1..n; every field's AI_Value equals its Current_Value equals the cell value, a null cell yields a null value with the unclear flag set and confidence `low`, nothing is defaulted; the bounding box, raw text and warnings are stored; the Page records the schema name, model name and arithmetic values; the Page is `ready_for_review` when there is at least one row and `reviewed` when there is none; the `missing_fields` of each row list `date`, `amount_paisa` and `type` exactly when they are null or non-positive, and `customer` exactly while the link is unresolved; the Audit_Records are one `page.upload`, one `page.create` and one `page_row.create` per row with actors `shopkeeper`, `shopkeeper` and `system`; no Entry and no Customer is created and no Balance changes; and every money value in the response is a JSON integer.

**Validates: Requirements 1.13, 1.14, 1.15, 1.16, 1.17, 1.18, 1.20, 1.21, 1.23, 4.13, 5.11, 9.1, 9.15**

### Property 11: Only `busy` is retried, with the configured waits, and attempts are counted

*For any* sequence of primary-model outcomes (success, or `busy`, `rate_limit`, `timeout`, `authentication`, `network`, `invalid_response`, `too_many_rows`, `model_unavailable`, `ImageError`, `ConfigError`) and no Fallback_Model, the number of reader calls is at most 3; a retry happens only immediately after `busy`; the recorded waits are exactly the first `n` values of `[2, 6]` where `n` is the number of retries; a `busy` run that ends in success yields the same Page as a first-attempt success with `read_attempts` equal to the number of calls; and every call used a freshly created reader.

**Validates: Requirements 8.7, 8.8, 8.9, 8.10, 8.11** (PBT-PR-6)

### Property 12: With a Fallback_Model, the attempt sequence is fixed by where the primary stops

*For any* configuration with an active Fallback_Model: (a) when the primary model returns `busy` on every attempt, the ordered reader calls are exactly the primary model three times followed by the Fallback_Model once, with waits exactly 2 and 6 seconds and none before the fallback; (b) *for any* `k` in 1..3, when the primary returns `busy` on attempts 1 to `k-1` and `model_unavailable` on attempt `k`, the ordered reader calls are exactly `k` primary calls followed by 1 Fallback_Model call, with the first `k-1` values of `[2, 6]` as waits and none before the fallback; (c) *for any* sequence of outcomes overall, the total number of attempts is at most 4 and `read_attempts` equals the number of calls.

**Validates: Requirements 8.8, 8.22, 8.29** (PBT-PR-14)

### Property 13: Fallback metadata is identical on every surface

*For any* ReadResult returned by the Fallback_Model after the primary stayed `busy` or raised `model_unavailable`, the Page has `model_used` equal to the Fallback_Model name, `fallback_used` true and `models_tried` equal to the primary name then the Fallback_Model name, and the same three values appear in the `POST /pages` response, in `GET /pages/{id}`, in the `snapshot_after` of the `page.create` Audit_Record, and (`model_used`) in the Audit_Report and in every Correction_Record of that Page; for a primary success the values are the primary name, false and a one-element list; no value contains an API key.

**Validates: Requirements 1.27, 8.24, 8.25, 8.26** (PBT-PR-15)

### Property 14: The fallback is limited to busy and model_unavailable, and the primary error wins

*For any* primary outcome of kind `timeout`, `rate_limit`, `authentication`, `network`, `invalid_response` or `too_many_rows`, or an `ImageError` or `ConfigError`, the Fallback_Model is never called; *for any* primary failure of kind `busy` or `model_unavailable` followed by any Fallback_Model failure, the returned error is the primary model's last error, the Page is `pending_read` with the photo kept, `fallback_used` is false, `model_used` is null and `models_tried` lists both models.

**Validates: Requirements 8.23, 8.27** (PBT-PR-16)

### Property 15: The fallback is configured only by a non-blank value that differs from the primary

*For any* value of `GHOST_READER_FALLBACK_MODEL` (unset, empty, whitespace only, padded with whitespace, equal to the primary name before or after stripping, or a different name), the Fallback_Model is active exactly when the stripped value is non-empty and differs from the primary name, the stripped value is the name used, and when it is inactive the sequence of calls equals the sequence with no fallback configured, with no model called a second time as a fallback.

**Validates: Requirements 8.20, 8.21** (PBT-PR-17)

### Property 16: A failed read always leaves a recoverable Page and a mapped error

*For any* reader failure (every Read_Error_Kind, an unknown kind, `ConfigError`, `ImageError`, or an unexpected exception), the response status and `error_code` follow the mapping table, the body carries the `page_id` and both messages, `Retry-After: 60` is present exactly for `busy`, `rate_limit`, `timeout` and `network`, the Page is `pending_read` with `last_error_code` and `models_tried` stored, the Page_Image file still exists with unchanged bytes, no Page_Row exists, and a later `POST /pages/{id}/read` with a succeeding reader turns the same Page into a read Page without a new upload.

**Validates: Requirements 1.12, 8.12, 8.13, 8.14, 8.15, 8.17**

### Property 17: Invalid uploads leave no trace and valid uploads use only generated names

*For any* byte string that is not a supported image (empty, random, truncated, wrong format), any `year` or `page_number` string that is not valid, and any oversize image, `POST /pages` answers with the specified 4xx code, stores no file, creates no Page and makes no reader call; for an import request mixing valid and invalid files, only the valid files are stored and Paged, `rejected_files` lists exactly the invalid positions with a code each, and `page_number` counts stored files from 1; *for any* client file name, every stored file is named `<page uuid>.<jpg|png|webp>` and the file name never appears in a path.

**Validates: Requirements 1.3, 1.6, 1.8, 1.10, 2.1, 5.6, 5.7, 5.8**

### Property 18: Import pages are independent and batch status follows page statuses

*For any* batch of 1 to 30 valid images and any assignment of reader outcomes to pages (success or any failure kind), each Page ends `ready_for_review` (or `reviewed` for zero rows) when its own read succeeded and `pending_read` with `last_error_code` and its photo kept when it failed, regardless of the other pages; pages are read in `page_number` order one at a time; the batch status is `processing` while any Page is `queued` or `reading`, `completed` when all are read, and `completed_with_errors` otherwise; the per-status counts sum to the page count; no Entry is created and no row is confirmed; and after `resume` with a succeeding reader every `pending_read` Page is read.

**Validates: Requirements 5.9, 5.10, 5.12, 5.13, 5.14, 8.19**

### Property 19: Audit totals use integer paisa and the AI values as read

*For any* set of rows with AI amounts (some null) and any Written_Total or none, `computed_total_paisa` equals the sum of the non-null AI amounts, `excluded_row_count` equals the number of null AI amounts, `difference_paisa` equals `written_total_paisa - computed_total_paisa`, all values are integers, `status` is `match` for difference 0, `mismatch` otherwise, `no_written_total` (with null written and difference) when there is no Written_Total, and `not_read` (all values null) for Pages in `queued`, `reading` or `pending_read`; edits to Current_Values do not change the totals.

**Validates: Requirements 6.7, 6.8, 6.9** (PBT-PR-7)

### Property 20: A Customer_Key is a Suspicious_Gap exactly when the rule holds

*For any* set of auditable rows across the Pages of a batch and any Reference_Date, a Customer_Key appears in a Page's `suspicious_gaps` exactly when it has a row on that Page, its net udhaar balance on or before the Reference_Date is greater than 0, and the days from its anchor date (latest `jama` on or before the date, else earliest `udhaar`) to the Reference_Date are at least 60, as computed by an independent simple reference implementation; `gap_days`, `last_jama_date` and `outstanding_paisa` match that implementation; with no auditable row the Reference_Date is null and the list is empty.

**Validates: Requirements 6.10, 6.11, 6.12, 6.13, 6.14** (PBT-PR-8)

### Property 21: Duplicate lines are exact groups and independent of page order

*For any* set of rows spread over Pages in any order, every Duplicate_Line group has two or more occurrences with identical Customer_Key, `amount_paisa`, `type` and `date`, at least one occurrence is on the reported Page, no non-rejected auditable row that matches another is missing from a group, occurrences are ordered by page number and then line number, and permuting the order in which Pages are supplied does not change the result.

**Validates: Requirements 6.10, 6.15, 6.16** (PBT-PR-9)

### Property 22: Audit_Report generation is pure and deterministic

*For any* Import_Batch, generating or regenerating the Audit_Reports leaves every Entry, Customer, Alias, Page, Page_Row and Balance unchanged, never changes a Row_Status because of a Duplicate_Line, increases each report's `revision` by exactly 1 per regeneration, and produces reports identical on repetition with the same Reference_Date except for `generated_at` and `revision`.

**Validates: Requirements 6.4, 6.17, 6.18, 6.19** (PBT-PR-12)

### Property 23: Confirm creates exactly the Entry the row describes, or changes nothing

*For any* Complete_Row, confirm creates one Entry with `customer_id`, `amount_paisa`, `entry_type`, `entry_date` equal to the row's Current_Values, `notes` equal to the item (null when unclear), Source `page:<page_id>:row<line_number>`, status `confirmed`, and the three confidence fields equal to the row's, stores its id on the row, sets the row to `confirmed`, and writes `entry.create`, `entry.confirm` and `page_row.confirm` with actor `shopkeeper`; *for any* row for which confirm fails (missing fields, a pre-existing conflicting confirmed Entry with the same Source, a soft-deleted Customer, or an injected failure during persistence), the response has the specified code, the row stays `proposed`, and the Entry and Audit_Record counts are unchanged.

**Validates: Requirements 1.22, 3.17, 3.18, 3.19, 3.20, 3.21, 3.22, 9.15, 9.16**

### Property 24: Confirm-all confirms exactly the Eligible_Rows

*For any* Page of rows with mixed confidences, unclear fields, link states, missing fields and pre-existing conflicts, confirm-all (with `acknowledge_total_mismatch` set when the Page has a mismatch) confirms exactly the rows that satisfy the independent Eligible_Row predicate and have no conflict; every other `proposed` row appears in `skipped` with a reason, a conflicting Eligible_Row is skipped with `DUPLICATE_ENTRY` and does not stop the others, `confirmed` and `skipped` together list every `proposed` row once, the counts match the lists, no `rejected` or already `confirmed` row is touched, and with no Eligible_Row the `confirmed` list is empty with HTTP 200.

**Validates: Requirements 3.27, 3.28, 3.29, 3.30, 3.32** (PBT-PR-10)

### Property 25: Balances equal confirmed entries and nothing else

*For any* sequence of uploads, reads, imports, edits, links, confirms, rejects, restores and confirm-alls, every Customer's Balance equals the sum of its confirmed `udhaar` amounts minus the sum of its confirmed `jama` amounts as computed by the Ledger_Engine, rows that are `proposed` or `rejected` contribute nothing, and reading a Page or running an import changes no Balance.

**Validates: Requirements 1.21, 3.33, 5.19, 9.3** (PBT-PR-11)

### Property 26: List endpoints return exact slices and reject bad paging

*For any* set of Pages (or rows) and any `limit` in 1..200 and `offset` of at least 0, `items` is the correct slice of the full ordered list (Pages newest first, rows by `line_number`, optionally filtered by `status`), `total` is the filtered count, `limit` and `offset` are echoed, and walking all offsets concatenates to the whole list; *for any* `limit` or `offset` outside its range or not an integer (zero, negative, above 200, `1.5`, `abc`, empty), the answer is HTTP 422 `INVALID_PAGINATION`.

**Validates: Requirements 1.26, 3.1, 9.11, 9.12**

### Property 27: Secrets and customer data never leak

*For any* secret-like string placed in the environment as `GEMINI_API_KEY` or inside a `ReadError` message or details, it appears in no response body, no response header, no Audit_Record snapshot, no Correction_Record file, and no captured log line; and *for any* customer name and amount used in a flow, none appears in captured log lines.

**Validates: Requirements 7.10, 8.26, 9.4, 9.7**

### Property 28: Gemini status classification (ghost_reader suite)

*For any* integer HTTP status or none, `classify_error` returns one of `timeout`, `rate_limit`, `authentication`, `network`, `busy`, `model_unavailable`; status 503 gives `busy`, status 404 gives `model_unavailable`, and statuses 408, 504, 429, 401, 403 and every other previously mapped status keep their kinds.

**Validates: Requirements 8.1, 8.2, 8.3, 8.6**

---

## Error Handling

All page-review errors are raised with `page_error(...)`, which builds the existing `{error_code, message}` body plus `message_ur` and, where relevant, `page_id`, `retry_after_seconds` and `missing_fields`. Codes are UPPER_SNAKE_CASE and are members of `ErrorCode`, the single list the Message_Catalog covers.

| `error_code` | HTTP | Trigger |
| --- | --- | --- |
| `MISSING_REQUIRED_FIELD` | 422 | No `file` part, no `files` part, or no `name` query value (raised by the existing validation handler) |
| `INVALID_YEAR` | 422 | `year` is not an integer from 1900 to 2100 |
| `INVALID_PAGE_NUMBER` | 422 | `page_number` is not an integer of 1 or more |
| `IMAGE_EMPTY` | 422 | Zero-byte image |
| `IMAGE_TOO_LARGE` | 413 | Image above 10,485,760 bytes, or a request over the body limit, or too many pixels |
| `IMAGE_UNSUPPORTED_FORMAT` | 422 | Not JPEG, PNG or WebP |
| `IMAGE_UNDECODABLE` | 422 | Supported signature but cannot be decoded |
| `PAGE_ALREADY_UPLOADED` | 409 | Same SHA-256 as an existing Page and no `allow_duplicate=true`; body carries the existing `page_id` |
| `PAGE_NOT_FOUND` | 404 | Unknown page id |
| `ROW_NOT_FOUND` | 404 | Unknown row id, or the row belongs to another Page |
| `PAGE_IMAGE_MISSING` | 404 | Page record exists but the file is gone from the Image_Store |
| `PAGE_ALREADY_READ` | 409 | `POST /pages/{id}/read` on a `ready_for_review` or `reviewed` Page |
| `PAGE_READ_IN_PROGRESS` | 409 | A read claim fails because the Page is `reading` or `queued` |
| `READER_BUSY` | 503 | Primary stayed `busy` after retries (fallback failed or absent); `Retry-After: 60`, `retry_after_seconds: 60`, `page_id` |
| `READER_RATE_LIMITED` | 429 | Kind `rate_limit`; `Retry-After: 60` |
| `READER_TIMEOUT` | 504 | Kind `timeout`; `Retry-After: 60` |
| `READER_MODEL_UNAVAILABLE` | 503 | Kind `model_unavailable` (fallback absent or failed) |
| `READER_UNREACHABLE` | 502 | Kind `network` or an unknown kind; `Retry-After: 60` |
| `READER_INVALID_RESPONSE` | 502 | Kind `invalid_response` |
| `READER_TOO_MANY_ROWS` | 422 | Kind `too_many_rows` (over 200 rows) |
| `READER_NOT_CONFIGURED` | 503 | Kind `authentication` or `ConfigError` (missing or blank key) |
| `INVALID_AMOUNT` | 422 | `amount_paisa` not an integer in 1..999,999,999,999 |
| `FLOAT_MONEY_VALUE` | 422 | `amount_paisa` is a float |
| `INVALID_DATE_FORMAT` | 422 | PATCH `date` or `reference_date` is not a real date |
| `INVALID_ENTRY_TYPE` | 422 | PATCH `type` is not `udhaar` or `jama` |
| `VALIDATION_ERROR` | 422 | Text length or blank rules, null value, unknown key, unknown `status` filter, bad action body |
| `NO_FIELDS_TO_UPDATE` | 422 | Empty PATCH body |
| `ROW_ALREADY_CONFIRMED` | 409 | Action on a `confirmed` row (see the state table) |
| `ROW_ALREADY_REJECTED` | 409 | Action on a `rejected` row |
| `ROW_NOT_REJECTED` | 409 | Restore on a row that is not `rejected` |
| `ROW_INCOMPLETE` | 422 | Confirm on a row with a Missing_Field; body carries `missing_fields` |
| `DUPLICATE_ENTRY` | 409 | Ledger-core duplicate rule (existing code and wording) |
| `CUSTOMER_NOT_FOUND` | 404 | Link target or row link points to a missing or soft-deleted Customer |
| `TOTAL_MISMATCH_UNACKNOWLEDGED` | 409 | Confirm-all on a mismatched Page without acknowledgement |
| `TOO_MANY_PAGES` | 422 | More than 30 files in an import |
| `IMPORT_TOO_LARGE` | 413 | Import request over 104,857,600 bytes |
| `NO_VALID_PAGES` | 422 | Every file of an import was rejected; body carries `rejected_files` |
| `IMPORT_NOT_FOUND` | 404 | Unknown import id |
| `IMPORT_IN_PROGRESS` | 409 | Resume with nothing to requeue while the batch is still processing |
| `REPORT_NOT_AVAILABLE` | 409 | No stored Audit_Report for the Page |
| `INVALID_PAGINATION` | 422 | `limit` or `offset` out of range or not an integer |
| `CORRECTION_LOG_FAILED` | (notice, 200) | A Correction_Record or Crop_Copy could not be written; carried in `notices` |
| `CUSTOMER_UNRESOLVED`, `UNCLEAR_FIELD`, `LOW_CONFIDENCE` | (skip reasons) | Confirm-all `skipped[].reason`, with `ROW_INCOMPLETE` |
| `READ_INTERRUPTED` | (stored) | `last_error_code` set by startup recovery on an interrupted single read |
| `INTERNAL_ERROR` | 500 | Existing handler; a Page left `reading` by an unexpected exception is reset to `pending_read` first |

Handling rules:

- **Reader failures never become a generic 500.** The gateway returns a `ReadFailure`; `persist_failure` commits the recoverable state; only then does the router raise `page_error`.
- **Unexpected exceptions.** The read helper resets the Page to `pending_read` in `finally`, logs the exception class and the page id (no values), and lets the existing handler answer `INTERNAL_ERROR`. In the worker the same reset happens and the loop continues with the next Page.
- **Database errors.** `IntegrityError` is mapped only where a constraint is expected (the unique confirmed-entry index maps to `DUPLICATE_ENTRY`). Anything else reaches the generic handler, which never prints SQL or driver text.
- **Missing image file.** `PAGE_IMAGE_MISSING` on the image and crop endpoints and on `POST /pages/{id}/read`. In the worker the Page returns to `pending_read` with that code. During an edit it becomes the `CORRECTION_LOG_FAILED` notice, not an error.
- **Partial rows never exist.** Row creation is one transaction; a failure rolls it back and the Page returns to `pending_read`.
- **Confirm-all** never fails as a whole because of one row. The only whole-request error is the mismatch acknowledgement.
- **Corrections** are best effort after the edit commits; a failure is a notice, never an error.

---

## Testing Strategy

page-review is a good fit for property-based testing: the cores are pure functions (Name_Key and scoring, crop geometry, row rules, audit analysis, retry/fallback sequencing, the Correction_Record serialiser) and the stateful parts (row transitions, balances, imports) can be driven through the real services with fake edges. Infrastructure checks (migrations, `.gitignore`, `.env.example`, dependency pins, absence of a static mount, absence of model literals) are smoke and example tests, and the real Gemini API is not exercised.

### Tooling and rules

- **Runners.** Backend: `backend/.venv/bin/python -m pytest` from `backend/`. ghost_reader: `ghost_reader/.venv/bin/python -m pytest` from `ghost_reader/`. Run full suites, never watch mode.
- **Libraries.** pytest, Hypothesis (no homemade property testing), `httpx` through FastAPI's `TestClient`, Pillow to build images in memory.
- **Hypothesis profile.** The existing `ghost-khata` profile (500 examples, no deadline) applies; tests do not hard-code `max_examples`, with one exception: a DB-heavy property may set `max_examples` to no less than 100 if the suite exceeds its runtime budget (target: whole backend suite under 3 minutes). Each property test is one `@given` test tagged `# Feature: page-review, Property N: <title>` and keeps the `PBT-PR-k` id in its name where Requirement 10 defines one.
- **Delivery_Rule.** Every test described here, property, unit and integration, is required. The tasks phase must not mark any test sub-task optional.
- **Temporary files.** `--basetemp=.pytest_tmp` in `backend/pyproject.toml` puts `tmp_path` inside the workspace; no test writes to `/tmp`. Image stores, Corrections directories and file-backed SQLite databases (migration tests, the real-thread runner test) all use `tmp_path`. `.pytest_tmp/` is gitignored.
- **Offline guard (autouse).** `socket.socket.connect` and `socket.create_connection` are replaced with a function that raises an error naming the host and port, as in `ghost_reader/tests/conftest.py`. In-process `TestClient` traffic uses no socket connect. One test confirms the guard trips.
- **Environment scrub (autouse).** `GEMINI_API_KEY`, `GHOST_READER_MODEL`, `GHOST_READER_FALLBACK_MODEL`, `PAGE_IMAGE_DIR`, `CORRECTIONS_DIR` and the retry variables are deleted; `PAGE_REVIEW_RECOVER_ON_STARTUP=false` is set. `DATABASE_URL` stays `sqlite:///:memory:` from the existing `setdefault`.

### Fixtures and test doubles (`tests/conftest.py`, `tests/helpers/`)

| Name | What it is |
| --- | --- |
| `session_factory` | `lambda: db` over the shared in-memory engine; the real-thread test uses a file-backed engine and `sessionmaker` instead |
| `FakeReaderFactory` | Callable `factory(model)` returning a `FakeReader` named after the model. Constructed with a script `{model_name: [outcome, ...]}` where an outcome is a `RawPage` or an exception. `None` resolves to the primary test name. It records every resolved name in `calls`; an unscripted extra call raises `AssertionError`, which makes "at most 4 calls" checks strict |
| `RecordingSleeper` | No-op `Sleeper` that appends each requested wait to `waits`; tests assert `[2.0, 6.0]` and never actually sleep |
| `Settings` override | Frozen `Settings` with temp directories, a chosen fallback model and default retry values |
| `InlineImportRunner` / `ManualImportRunner` | Inline drains in the calling thread (the TestClient call returns after the batch is processed); manual records `kick()` so a test can observe `queued` and then call `drain()` |
| `app_client` | `TestClient(app)` with `get_db`, `get_settings`, `get_image_store`, `get_reader_factory`, `get_sleeper`, `get_corrections_logger`, `get_import_runner`, `get_session_factory` and `get_clock` overridden |
| `make_env()` | Context manager building a fresh in-memory engine, session and overrides per Hypothesis example (the existing PBT pattern), so examples never share state |
| Image builders | `png_bytes(w, h, seed)`, `jpeg_bytes(w, h, orientation)` (Pillow, in memory); distinct seeds give distinct SHA-256 |
| Page builders | `raw_row(date, customer, item, amount_text, type, box_2d)` and `raw_page(rows, written_total)`; a helper converts rupee text to the expected paisa so tests do not hard-code conversions |

### Generators (`tests/strategies.py`)

- `names()` over Urdu letters, Roman letters, digits and punctuation; `decorated(name)` injecting zero-width characters, tatweel, diacritics, Arabic letter variants, case changes, punctuation and spaces (Property 1).
- `customers()` with optional Aliases and a `deleted` flag; `score_lists()` for the status decision function (Property 2).
- `bboxes()` including NaN, infinities, booleans, inverted and out-of-range values and the exact full-page box; `image_sizes()` from 1x1 to 4000x4000 (Property 4; the render half uses sizes up to 4000 on a solid-colour image).
- `correction_records()` with Urdu text, quotes, newlines, nullable fields (Property 5); `uuid_sequences()` with deliberate collisions (Property 6).
- `edit_sequences()` of PATCH payloads mixing valid, repeated and invalid values (Properties 7 and 8).
- `read_results()` built through `FakeReader` pages: 0 to 200 rows, unclear and zero amounts, optional written total (Property 10).
- `outcome_sequences()` for the gateway: success or any of the eight kinds, `ImageError`, `ConfigError`, with per-model scripts (Properties 11 to 16).
- `action_sequences()` for row actions and `batch_plans()` for per-page outcomes (Properties 9, 18, 25).
- `audit_rows()` with dates in a bounded window, both types, repeated keys and amounts (Properties 19 to 22), plus an independent reference implementation of the gap rule that loops customers, sorts rows by date and keeps a running balance (Property 20).
- `bad_uploads()` (empty, random bytes, truncated PNG/JPEG, renamed text), `bad_years()`, `bad_page_numbers()`, `bad_paging()` (Properties 17 and 26).
- `secrets()` generating token-like strings (Property 27).

### Property tests

| Test (file) | Property | Requirement 10 id |
| --- | --- | --- |
| `test_pbt_pr_01_name_key.py` | 1 | PBT-PR-1 |
| `test_pbt_pr_02_matching.py` | 2 | PBT-PR-2 |
| `test_pbt_alias_rule.py` | 3 | |
| `test_pbt_pr_03_crop.py` | 4 | PBT-PR-3 |
| `test_pbt_pr_04_record_roundtrip.py` | 5 | PBT-PR-4 |
| `test_pbt_pr_18_correction_files.py` | 6 | PBT-PR-18 |
| `test_pbt_pr_05_corrections.py` | 7 | PBT-PR-5 |
| `test_pbt_edit_validation.py` | 8 | |
| `test_pbt_pr_13_row_transitions.py` | 9 | PBT-PR-13 |
| `test_pbt_row_creation.py` | 10 | |
| `test_pbt_pr_06_busy_retry.py` | 11 | PBT-PR-6 |
| `test_pbt_pr_14_fallback_sequence.py` | 12 | PBT-PR-14 |
| `test_pbt_pr_15_fallback_metadata.py` | 13 | PBT-PR-15 |
| `test_pbt_pr_16_fallback_restriction.py` | 14 | PBT-PR-16 |
| `test_pbt_pr_17_fallback_gating.py` | 15 | PBT-PR-17 |
| `test_pbt_failed_read.py` | 16 | |
| `test_pbt_upload_validation.py` | 17 | |
| `test_pbt_import_independence.py` | 18 | |
| `test_pbt_pr_07_audit_totals.py` | 19 | PBT-PR-7 |
| `test_pbt_pr_08_gaps.py` | 20 | PBT-PR-8 |
| `test_pbt_pr_09_duplicates.py` | 21 | PBT-PR-9 |
| `test_pbt_pr_12_report_purity.py` | 22 | PBT-PR-12 |
| `test_pbt_confirm_atomic.py` | 23 | |
| `test_pbt_pr_10_confirm_all.py` | 24 | PBT-PR-10 |
| `test_pbt_pr_11_balances.py` | 25 | PBT-PR-11 |
| `test_pbt_pagination.py` | 26 | |
| `test_pbt_secrets.py` | 27 | |
| `ghost_reader/tests/test_classify_error_properties.py` | 28 | |

DB-heavy properties (7, 9, 10, 16 to 18, 22 to 25) call services and the API through `make_env()` with the FakeReaderFactory and temp stores, so each example is a few milliseconds of in-memory work.

### Example, integration and smoke tests

- **Reader errors (Requirement 10, criterion 19).** `READER_BUSY`: 503, `Retry-After: 60`, `retry_after_seconds` 60, exact English and Urdu text, `page_id`, photo kept, Page `pending_read`, then a successful `POST /pages/{id}/read` without re-upload. One example per other kind in the mapping table, with status, code and header.
- **Every code.** A parametrised test triggers each `ErrorCode` that has an HTTP status and asserts the shape (`error_code`, `message`, `message_ur`, optional keys). A catalog test (see Catalog test requirement under `messages.py`) asserts the enum and the catalog have the same members, every code has non-empty English and Urdu text, every Urdu text contains Urdu-script characters, and the placeholders match between English and Urdu.
- **Limits.** 10,485,760 versus 10,485,761 bytes, 30 versus 31 import files, the total-size path using a lowered `MAX_IMPORT_BYTES` in settings, and the middleware with a crafted `Content-Length`.
- **Incomplete rows (criterion 20).** An unclear amount, date or type is `ROW_INCOMPLETE`, not eligible for confirm-all, and creates no Entry.
- **Import with one corrupt file and one failing page (criterion 21).** The other pages are stored and reported; `resume` completes the batch.
- **Recovery.** `recover()` turns `reading` import Pages into `queued` and single Pages into `pending_read` with `READ_INTERRUPTED`; the stale-`reading` rule uses a stepping clock; `resume` and `IMPORT_IN_PROGRESS` are exercised with the documented interpretation.
- **Real thread.** One test uses `ThreadImportRunner` with a file-backed SQLite database in `tmp_path`, kicks twice quickly, joins with a timeout, and asserts every Page was read exactly once and that no `kick` was lost.
- **Corrections.** Crop_Copy has the same dimensions as the crop endpoint response; the full-page fallback follows the 1,600 pixel rule; deleting the Page_Image leaves the Crop_Copy; a missing Page_Image produces the `CORRECTION_LOG_FAILED` notice, no JSON file and HTTP 200; link/create-customer actions write no correction.
- **Ledger-core regression (criterion 22).** The whole existing ledger-core suite runs unchanged after the service extraction and the handler change; the new `app_error` parameters get their own small test.
- **Migrations.** The four scenarios under Alembic migration plan.
- **Smoke and static checks.** `.gitignore` contains the three paths; both `.env.example` files list the new variable names; `requirements.txt` and `pyproject.toml` contain the three pinned entries; no `StaticFiles` mount exists; no model-name literal from ghost_reader's `DEFAULT_MODEL` appears under `backend/app`; `MAX_IMAGE_BYTES` equals ghost_reader's; every `ghost_reader.__all__` name resolves.
- **ghost_reader suite.** The updated parametrised tests and Property 28 run with `ghost_reader/.venv`; the MCP test covers the two new error types.

### Not covered by automated tests

- Real Gemini behaviour: handwriting accuracy, real 503 and 404 responses, real latency and quota. The classifier is tested with synthetic status errors only.
- Real Render behaviour: free-tier spin-down, restart timing, filesystem loss (accepted for the demo; local-only corrections), and PostgreSQL-specific behaviour such as `SELECT ... FOR UPDATE` and JSON column handling. Tests run on SQLite; a manual PostgreSQL pass (migration plus one end-to-end import) is part of release verification.
- Urdu wording quality of the Message_Catalog: the texts are written, but must be reviewed by Shehar Bano (native speaker) before release.
- Multi-process deployments (the design assumes one web process).
- Visual quality of crops on real photographs.

---

## Decisions Needing User Review

1. **Audit_Report row set.** The report uses "Auditable_Rows" (valid date, amount and type; non-rejected; customer linked or readable) instead of the literal Complete_Row, because Complete_Row needs a resolved link and fresh imports are mostly unlinked. With the literal definition the gap and duplicate lists stay empty until the shopkeeper links customers. Changing back is one predicate.
2. **`page.upload` plus `page.create`.** Requirement 1 criterion 27 puts `model_used`, `fallback_used` and `models_tried` in the `page.create` record, but the Page is committed before the read. I write `page.upload` at upload and `page.create` at the first successful read (also adding `page.read_failed`, actor `system`). This adds three action types beyond the requirements.
3. **Decided: fallback on `model_unavailable` at any primary attempt**, not only the first. Whenever a primary attempt raises `model_unavailable` (including after earlier `busy` retries), the Reader_Gateway stops retrying the primary and tries the Fallback_Model once (if configured and different). `busy` is retried up to 2 times with backoff, then the fallback once. No other kind triggers the fallback. With `model_unavailable` at primary attempt `k`: exactly `k` primary attempts then 1 fallback attempt; total attempts at most 4. Requirement 8 criterion 22 is reworded to match.
4. **Resume versus `IMPORT_IN_PROGRESS`.** Requirement 5 criteria 14 and 16 conflict for a processing batch with a non-stale `pending_read` Page. I follow criterion 14 and answer 409 only when nothing can be requeued.
5. **Name_Key step 3 uses NFD, strip, NFC** so inserted diacritics on `ا`, `و`, `ی`, `ہ` give the same key (otherwise PBT-PR-1 fails on `آ`/`ؤ` compositions). Side effect: `آ` and `ا` share a key. Step 9 (Roman variant groups) is added to the step list because criterion 3 requires it.
6. **Scoring.** Normalised Levenshtein over Name_Keys, best of plain and token-sorted, capped at 99 unless the keys are equal; own implementation, no new dependency.
7. **PATCH to the same value does nothing**, including no confidence upgrade. A shopkeeper who agrees with a `medium` value confirms the row individually; confirm-all skips it.
8. **`notices` field on the PATCH response** carries `CORRECTION_LOG_FAILED`, kept apart from the row's reader `warnings`.
9. **`model_name` dropped.** Requirement 1 criterion 24 lists both "model name" and `model_used`; they are the same value, so `PageRead` exposes only `model_used`.
10. **Crop endpoint returns PNG**, to keep it pixel-identical to the Crop_Copy. Larger payloads on mobile; a JPEG option can be added later.
11. **Decided: Render free disk is ephemeral and accepted for the hosted demo.** Page images and the corrections folder are lost on every restart or redeploy; only the database is durable. Corrections and the step-5 regression tests are produced locally against a local backend. `PAGE_IMAGE_DIR` and `CORRECTIONS_DIR` stay configurable (defaults under `backend/`, gitignored), a persistent disk can be mounted later by setting the two variables, and the `ImageStore` interface is kept. Details under Packaging and Deployment, Storage durability.
12. **Spin-down.** A background import can be interrupted when the free instance spins down. The frontend should poll `GET /imports/{id}`, and `resume` covers the rest.
13. **`busy_retries` is clamped to 0..2** so the four-attempt ceiling always holds.
14. **Decided: all Urdu messages are written now** in the Message_Catalog section (every code, with HTTP status, English and Urdu). They are to be reviewed by Shehar Bano (native speaker) before release. A required catalog test checks non-empty English and Urdu text, Urdu-script characters in the Urdu text, and matching placeholders.
15. **No CORS configuration exists in `main.py`.** A browser frontend on Vercel will need it; it is outside this spec but blocks the upload flow.
16. **No authentication** in single-shopkeeper mode: page images are readable by anyone who can reach the API.
17. **`ghost_reader` root exports** (helpers, errors, Raw models) are an additive change so the backend never imports private modules.
18. **Decided: refactor first.** The entry and customer logic moves out of `routers/entries.py` and `routers/customers.py` into `services/entry_service.py` and `services/customer_service.py` before page-review uses it; router behaviour and the existing ledger-core tests stay unchanged.
19. **Decided: new dependencies.** Pillow, python-multipart and `ghost_reader` (editable) are added to `backend/.venv` and to the backend `requirements.txt` and `pyproject.toml`, at pinned versions.

Status: items 3, 11, 14, 18 and 19 are decided as written; every other item above is accepted as proposed. No open question remains, except the pre-release native review of the Urdu texts (item 14).
