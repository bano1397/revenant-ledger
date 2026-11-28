#!/usr/bin/env python
"""Fixture_Recorder: record the Demo_Fixture from a real run of the Backend.

Run from the repository root with the backend virtual environment:

    backend/.venv/bin/python frontend/scripts/record-demo-fixture.py \
        --photo test_data/page3_english.png --yes-fictional

How it works
------------
The script starts the real FastAPI app in-process (``TestClient``) against a
fresh temporary SQLite database, temporary page-image directory and temporary
corrections directory. The real database is never touched.

Mode 1, live: the photo is read by Gemini through the Backend. The key comes
from the ``GEMINI_API_KEY`` environment variable only and is never written to
any file, header or log. The model comes from ``GEMINI_MODEL`` (default
``gemini-3.5-flash-lite``) and is passed to the Backend's reader as
``GHOST_READER_MODEL``. The live-read timeout comes from
``READER_TIMEOUT_SECONDS`` (default 90 seconds; a set value must be a finite
number greater than 0, otherwise the run stops). The recorder sets it in its own
process environment before the Backend starts, so the Backend's reader uses it
instead of the Backend's 60-second default.

Mode 2, fallback: when the live read fails (busy, rate limited, unavailable,
unreachable, timeout, not configured, or no key), the same real Backend runs
with the existing ``ghost_reader.readers.fake.FakeReader`` (through
``FakeReaderFactory`` from ``backend/tests/helpers``) on
``test_data/page3_english.png``. The reader output is a recorded output that
already exists in ``test_data/day1_results*.json``; the script converts it
mechanically and writes no value of its own. The fixture is then labelled
``sample_data`` / "sample data" and is never described as a live read.
With ``--live-only`` there is no fallback: a failed live read stops the run and
nothing is written.

Every value in the fixture is a Backend response. The only values the script
supplies are request inputs (the placeholder phone ``0000000000``, language,
the upload year ``DEMO_PAGE_YEAR`` used for both the demo page and the
"earlier history" page, and the deliberate error calls).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import re
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
TEST_DATA_DIR = REPO_ROOT / "test_data"
DEFAULT_PHOTO = TEST_DATA_DIR / "page3_english.png"
DEFAULT_FIXTURE = REPO_ROOT / "frontend" / "src" / "demo" / "fixtures" / "demo-fixture.json"
DEFAULT_ASSETS = REPO_ROOT / "frontend" / "src" / "demo" / "assets"

SAMPLE_PAGE_KEY = "page3_english"
# Live-read model: GEMINI_MODEL from the environment, else this default. It is
# handed to the Backend's reader through GHOST_READER_MODEL (Mode 1 only).
MODEL_ENV_VAR = "GEMINI_MODEL"
DEFAULT_RECORDER_MODEL = "gemini-3.5-flash-lite"
READER_MODEL_ENV_VAR = "GHOST_READER_MODEL"
# Live-read timeout: READER_TIMEOUT_SECONDS from the environment, else this
# default. Set in the recorder process before the Backend starts (Mode 1 only).
TIMEOUT_ENV_VAR = "READER_TIMEOUT_SECONDS"
DEFAULT_RECORDER_TIMEOUT_SECONDS = 90.0
# The shopkeeper's optional Year field for the demo page: its heading says "Sept 2026".
DEMO_PAGE_YEAR = 2026
PLACEHOLDER_PHONE = "0000000000"  # Requirement 20.21
LIVE_LABEL = "live Gemini read"
SAMPLE_LABEL = "sample data"
SOURCES = ("live_gemini", "sample_data")
MAX_SAFE_INTEGER = 2**53 - 1

# Backend error codes that mean "the live read failed" (Mode 1 -> Mode 2).
LIVE_FAILURE_CODES = frozenset(
    {
        "READER_BUSY",
        "READER_RATE_LIMITED",
        "READER_TIMEOUT",
        "READER_MODEL_UNAVAILABLE",
        "READER_UNREACHABLE",
        "READER_NOT_CONFIGURED",
    }
)

_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_API_KEY_PATTERN = re.compile(r"AIza[0-9A-Za-z_\-]{20,}")
_ROW_FIELDS = ("date", "customer", "item", "amount_paisa", "type")


# --------------------------------------------------------------------------
# Errors
# --------------------------------------------------------------------------
class RecorderError(Exception):
    """A loud, final failure: the script exits non-zero with this message."""


class LiveReadFailed(Exception):
    """The live Gemini read failed in a way that allows the fallback."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


class LanternContentMissing(Exception):
    """The read has no row with an unresolved customer link."""

    def __init__(self, missing: list[str]) -> None:
        super().__init__(", ".join(missing))
        self.missing = missing


# --------------------------------------------------------------------------
# Content and honesty checks (also used by --dry-check)
# --------------------------------------------------------------------------
def lantern_gaps(rows: list[dict[str, Any]]) -> list[str]:
    """Return what Requirement 20.18 needs but ``rows`` do not have.

    The only required review content is a row with an unresolved customer link,
    taken from the read itself. ``low`` and unclear fields get the Lantern_Glow
    when present but are not required.
    """
    has_unresolved = any(row["customer_link"]["link_status"] == "unresolved" for row in rows)
    if has_unresolved:
        return []
    return ["no row with customer_link.link_status 'unresolved'"]


def _walk_paisa(node: Any, path: str, problems: list[str]) -> None:
    if isinstance(node, dict):
        for key, value in node.items():
            here = f"{path}.{key}"
            if key.endswith("_paisa"):
                # A row's `fields.amount_paisa` is a FieldState: check current and ai.
                targets = (
                    [(f"{here}.current", value.get("current")), (f"{here}.ai", value.get("ai"))]
                    if isinstance(value, dict)
                    else [(here, value)]
                )
                for where, number in targets:
                    if number is None:
                        continue
                    ok = (
                        isinstance(number, int)
                        and not isinstance(number, bool)
                        and abs(number) <= MAX_SAFE_INTEGER
                    )
                    if not ok:
                        problems.append(f"{where} is not a safe integer: {number!r}")
            _walk_paisa(value, here, problems)
    elif isinstance(node, list):
        for index, value in enumerate(node):
            _walk_paisa(value, f"{path}[{index}]", problems)


def _metadata_strings(fixture: dict[str, Any]) -> list[str]:
    values: list[str] = []
    for key in ("source_label", "reader_model"):
        value = fixture.get(key)
        if isinstance(value, str):
            values.append(value)
    origin = fixture.get("sample_origin")
    if isinstance(origin, dict):
        values.extend(v for v in origin.values() if isinstance(v, str))
    return values


def check_fixture(fixture: dict[str, Any], assets_dir: Path) -> list[str]:
    """Return a list of problems; an empty list means the fixture may be written."""
    problems: list[str] = []

    source = fixture.get("source")
    if source not in SOURCES:
        problems.append(f"source must be one of {SOURCES}, got {source!r}")
    label = fixture.get("source_label")
    if source == "sample_data":
        if label != SAMPLE_LABEL:
            problems.append(f"sample_data fixture must have source_label {SAMPLE_LABEL!r}")
        for text in _metadata_strings(fixture):
            if re.search(r"live", text, re.IGNORECASE):
                problems.append(f"sample_data metadata claims a live read: {text!r}")
    elif source == "live_gemini":
        if label != LIVE_LABEL:
            problems.append(f"live_gemini fixture must have source_label {LIVE_LABEL!r}")
        if "sample_origin" in fixture:
            problems.append("live_gemini fixture must not carry sample_origin")
    for key in ("recorded_on", "recorded_at", "reference_date"):
        value = fixture.get(key)
        if not (isinstance(value, str) and _ISO_DATE.fullmatch(value)):
            problems.append(f"{key} must be an ISO date, got {value!r}")

    rows = fixture.get("rows")
    if not isinstance(rows, list) or not rows:
        problems.append("rows is missing or empty")
    else:
        problems.extend(lantern_gaps(rows))

    _walk_paisa(fixture, "$", problems)

    assets = fixture.get("assets")
    if not isinstance(assets, dict):
        problems.append("assets is missing")
    else:
        names = [assets.get("page_photo"), assets.get("proof")]
        names.extend((assets.get("crops") or {}).values())
        for name in names:
            if not isinstance(name, str) or not (assets_dir / name).is_file():
                problems.append(f"asset file missing: {name!r} in {assets_dir}")

    serialised = json.dumps(fixture, ensure_ascii=False)
    if _API_KEY_PATTERN.search(serialised):
        problems.append("fixture contains something that looks like an API key")
    env_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if env_key and env_key in serialised:
        problems.append("fixture contains the GEMINI_API_KEY value")
    return problems


# --------------------------------------------------------------------------
# Recorded sample states (fallback)
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class SampleState:
    """One recorded reader output that already exists in the repository."""

    origin: str  # path relative to the repo root
    rows: list[dict[str, Any]]


def load_sample_states() -> list[SampleState]:
    """Every ``test_data/day1_results*.json`` that holds rows for the sample page."""
    states: list[SampleState] = []
    for path in sorted(TEST_DATA_DIR.glob("day1_results*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        rows = (data.get(SAMPLE_PAGE_KEY) or {}).get("rows") if isinstance(data, dict) else None
        if isinstance(rows, list) and rows:
            states.append(SampleState(str(path.relative_to(REPO_ROOT)), rows))
    return states


def to_raw_page(rows: list[dict[str, Any]]) -> Any:
    """Convert recorded rows to a RawPage with the existing ``raw_row`` builder."""
    from tests.helpers import raw_page, raw_row  # backend/tests/helpers

    return raw_page(
        [
            raw_row(
                date=row.get("date"),
                customer=row.get("customer"),
                item=row.get("item"),
                amount_text=None if row.get("amount") is None else str(row["amount"]),
                type=row.get("type"),
                confidence=row.get("confidence"),
            )
            for row in rows
        ]
    )


# --------------------------------------------------------------------------
# Backend sandbox
# --------------------------------------------------------------------------
class Sandbox:
    """The real Backend, bound to a fresh temp directory. Nothing else is touched."""

    def __init__(self, directory: Path) -> None:
        os.environ["DATABASE_URL"] = f"sqlite:///{directory / 'recorder.db'}"
        os.environ["PAGE_IMAGE_DIR"] = str(directory / "page_images")
        os.environ["CORRECTIONS_DIR"] = str(directory / "corrections")
        os.environ["PAGE_REVIEW_RECOVER_ON_STARTUP"] = "false"
        if str(BACKEND_DIR) not in sys.path:
            sys.path.insert(0, str(BACKEND_DIR))

        # Imported only now, after the environment points at the temp directory.
        from fastapi.testclient import TestClient
        from sqlalchemy import create_engine

        import importlib

        from app import database, dependencies
        from app.main import app

        importlib.import_module("app.models")  # registers the tables

        # The module-level engine may belong to an earlier attempt: bind a new one.
        self.engine = create_engine(
            os.environ["DATABASE_URL"], connect_args={"check_same_thread": False}
        )
        database.SessionLocal.configure(bind=self.engine)
        database.Base.metadata.create_all(self.engine)
        self.app = app
        self.deps = dependencies
        self.client = TestClient(app)

    def use_fake_reader(self, factory: Any, sleeper: Any) -> None:
        self.app.dependency_overrides[self.deps.get_reader_factory] = lambda: factory
        self.app.dependency_overrides[self.deps.get_sleeper] = lambda: sleeper

    def close(self) -> None:
        self.app.dependency_overrides.clear()
        self.client.close()
        self.engine.dispose()


# --------------------------------------------------------------------------
# Recording against the Backend
# --------------------------------------------------------------------------
def _body(response: Any) -> Any:
    try:
        return response.json()
    except ValueError:
        return None


def _code(response: Any) -> str:
    body = _body(response)
    return body.get("error_code", "") if isinstance(body, dict) else ""


def expect(response: Any, label: str, ok: tuple[int, ...] = (200, 201)) -> Any:
    """Return the JSON body, or fail loudly. Only status and code are reported."""
    if response.status_code not in ok:
        raise RecorderError(f"{label} answered {response.status_code} {_code(response)}".strip())
    return _body(response)


def upload(sandbox: Sandbox, photo: Path, year: int | None, duplicate: bool, label: str) -> dict:
    data: dict[str, str] = {}
    if year is not None:
        data["year"] = str(year)
    if duplicate:
        data["allow_duplicate"] = "true"
    response = sandbox.client.post(
        "/pages",
        files={"file": (photo.name, photo.read_bytes(), "image/png")},
        data=data,
    )
    if response.status_code != 201:
        code = _code(response)
        if code in LIVE_FAILURE_CODES:
            raise LiveReadFailed(code, f"{label} could not be read")
        raise RecorderError(f"{label} answered {response.status_code} {code}".strip())
    return response.json()


STEP_DEMO = "step 1 (demo page)"
STEP_HISTORY = "step 2 (earlier-history page)"
STEP_SETTINGS = "step 3 (reminder settings)"
STEP_REMINDER = "step 4 (reminder)"
STEP_ERRORS = "step 5 (deliberate error calls)"
STEP_FINAL = "step 6 (final state)"


def _row_diagnosis(row: dict[str, Any], outcome: str) -> str:
    """One line per row for a failure message: no value, only names, flags and codes."""
    fields = row["fields"]
    unclear = [name for name in _ROW_FIELDS if fields[name]["unclear"]]
    confidences = ", ".join(f"{name}={fields[name]['confidence']}" for name in _ROW_FIELDS)
    return (
        f"line {row['line_number']}: status={row['status']}, "
        f"missing_fields={row['missing_fields']}, unclear={unclear}, "
        f"confidence({confidences}), link_status={row['customer_link']['link_status']}, "
        f"eligible_for_confirm_all={row['eligible_for_confirm_all']}, confirm: {outcome}"
    )


def _confirm_row(client: Any, page_id: str, row: dict[str, Any]) -> tuple[bool, str]:
    """Confirm one reviewed row the way the shopkeeper does; return (confirmed, outcome)."""
    if row["status"] != "proposed":
        return False, f"not attempted (status {row['status']})"
    if not row["complete"]:
        return False, "not attempted (incomplete)"
    response = client.post(f"/pages/{page_id}/rows/{row['row_id']}/confirm")
    if response.status_code == 200:
        return True, "confirmed"
    return False, f"{response.status_code} {_code(response)}".strip()


def confirm_history_rows(client: Any, page_id: str) -> list[str]:
    """Per-row confirm of every complete `proposed` row; no value is edited.

    Confirm-all is not used: it skips any row with an unclear field or a
    non-`high` amount, type or date, which a live read often has. Incomplete
    rows stay unconfirmed. Raises RecorderError, with per-row reasons, when no
    row could be confirmed.
    """
    rows = expect(
        client.get(f"/pages/{page_id}/rows", params={"limit": 200}),
        f"{STEP_HISTORY}: GET rows after linking",
    )["items"]
    confirmed: list[str] = []
    report: list[str] = []
    for row in rows:
        ok, outcome = _confirm_row(client, page_id, row)
        if ok:
            confirmed.append(row["row_id"])
        report.append(_row_diagnosis(row, outcome))
    if not confirmed:
        raise RecorderError(
            f"{STEP_HISTORY}: no row could be confirmed\n  " + "\n  ".join(report or ["no rows"])
        )
    return confirmed


def _record_error(errors: dict, response: Any, label: str) -> None:
    if response.status_code < 400:
        raise RecorderError(f"{STEP_ERRORS}: '{label}' unexpectedly succeeded")
    body = _body(response)
    code = body.get("error_code") if isinstance(body, dict) else None
    if not code:
        raise RecorderError(f"{STEP_ERRORS}: '{label}' returned no error_code")
    errors.setdefault(code, {"status": response.status_code, "body": body})


def record(
    sandbox: Sandbox, photo: Path, today: dt.date
) -> tuple[dict[str, Any], dict[str, bytes]]:
    """Drive the real endpoints and return (fixture parts, asset bytes).

    Order matters. The demo page is read first, while no customer exists, so its
    rows keep an unresolved customer link. An "earlier history" page (the same
    photo, uploaded with ``allow_duplicate`` and the demo page year
    ``DEMO_PAGE_YEAR``) is then read, linked and confirmed through the real
    endpoints to create confirmed entries. ``today`` is used only for the
    fixture's ``reference_date``, never for the upload years.
    """
    client = sandbox.client
    history_year = DEMO_PAGE_YEAR

    # 1. The demo page, with the year the shopkeeper would type (the heading says
    #    "Sept 2026"), so day/month dates resolve. The review content (an
    #    unresolved customer link) must still come from the read itself.
    demo_page = upload(sandbox, photo, DEMO_PAGE_YEAR, False, f"{STEP_DEMO}: upload")
    demo_id = demo_page["page_id"]
    gaps = lantern_gaps(demo_page["rows"])
    if gaps:
        raise LanternContentMissing(gaps)

    # 2. Earlier history: read, create the named customers, link, then confirm
    #    each complete row on its own (the shopkeeper's per-row confirm). It is
    #    the same photo with the same year, so its entries share dates with the
    #    demo lines. Linked demo lines may therefore show "possible duplicate"
    #    warnings; they are not refusals, because the source page differs.
    history_page = upload(sandbox, photo, history_year, True, f"{STEP_HISTORY}: upload")
    history_id = history_page["page_id"]
    history_rows = expect(
        client.get(f"/pages/{history_id}/rows", params={"limit": 200}),
        f"{STEP_HISTORY}: GET rows",
    )["items"]

    customers_by_key: dict[str, dict] = {}
    for row in history_rows:
        name = row["fields"]["customer"]["current"]
        if not name:
            continue
        key = " ".join(name.split()).casefold()
        if key not in customers_by_key:
            customers_by_key[key] = expect(
                client.post("/customers", json={"name": name}),
                f"{STEP_HISTORY}: POST /customers",
            )
        expect(
            client.post(
                f"/pages/{history_id}/rows/{row['row_id']}/customer",
                json={"action": "link", "customer_id": customers_by_key[key]["id"]},
            ),
            f"{STEP_HISTORY}: link line {row['line_number']}",
        )
    if not customers_by_key:
        raise RecorderError(f"{STEP_HISTORY}: no row names a readable customer")
    confirm_history_rows(client, history_id)

    # 3. Reminder settings with the placeholder phone.
    reminder_settings: dict[str, Any] = {}
    for customer in customers_by_key.values():
        reminder_settings[customer["id"]] = expect(
            client.put(
                f"/customers/{customer['id']}/reminder-settings",
                json={"do_not_remind": False, "phone": PLACEHOLDER_PHONE},
            ),
            f"{STEP_SETTINGS}: PUT reminder-settings",
        )

    # 4. Reminder candidates, draft, proof, approve.
    candidates = expect(
        client.get("/reminders/candidates", params={"limit": 200}),
        f"{STEP_REMINDER}: GET candidates",
    )
    chosen = next(
        (
            c
            for c in candidates["items"]
            if c["has_phone"] and not c["do_not_remind"] and c["proof_available"]
        ),
        None,
    )
    if chosen is None:
        raise RecorderError(
            f"{STEP_REMINDER}: no reminder candidate with a phone and a proof is available"
        )
    draft = expect(
        client.post(
            "/reminders/drafts", json={"customer_id": chosen["customer_id"], "language": "urdu"}
        ),
        f"{STEP_REMINDER}: POST /reminders/drafts",
    )
    proof = client.get(f"/reminders/{draft['reminder_id']}/proof")
    if proof.status_code != 200:
        raise RecorderError(
            f"{STEP_REMINDER}: GET proof answered {proof.status_code} {_code(proof)}".strip()
        )
    approved = expect(
        client.post(f"/reminders/{draft['reminder_id']}/approve"), f"{STEP_REMINDER}: approve"
    )

    # 5. Deliberate error calls (their real bodies go into `errors`).
    errors: dict[str, Any] = {}
    demo_rows = expect(
        client.get(f"/pages/{demo_id}/rows", params={"limit": 200}),
        f"{STEP_ERRORS}: GET demo rows",
    )["items"]
    incomplete = next((r for r in demo_rows if not r["complete"]), None)
    if incomplete is not None:
        _record_error(
            errors,
            client.post(f"/pages/{demo_id}/rows/{incomplete['row_id']}/confirm"),
            "confirm incomplete row",
        )
    first = demo_rows[0]["row_id"]
    for label, patch in (
        ("float amount", {"amount_paisa": 1.5}),
        ("bad date", {"date": "not-a-date"}),
        ("bad type", {"type": "gift"}),
        ("empty patch", {}),
    ):
        _record_error(
            errors, client.patch(f"/pages/{demo_id}/rows/{first}", json=patch), label
        )
    confirmed_row = next(
        r
        for r in expect(
            client.get(f"/pages/{history_id}/rows"), f"{STEP_ERRORS}: GET history rows"
        )["items"]
        if r["status"] == "confirmed"
    )
    _record_error(
        errors,
        client.post(f"/pages/{history_id}/rows/{confirmed_row['row_id']}/confirm"),
        "confirm confirmed row",
    )
    _record_error(
        errors, client.post(f"/reminders/{draft['reminder_id']}/approve"), "approve twice"
    )

    # 6. Final state of the demo page, assets and the rest of the ledger.
    page_read = expect(client.get(f"/pages/{demo_id}"), f"{STEP_FINAL}: GET demo page")
    rows = expect(
        client.get(f"/pages/{demo_id}/rows", params={"limit": 200}), f"{STEP_FINAL}: GET rows"
    )["items"]
    page = {**page_read, "rows": rows}  # PageWithRows shape from real responses
    matches = {
        row["row_id"]: expect(
            client.get(f"/pages/{demo_id}/rows/{row['row_id']}/customer-matches"),
            f"{STEP_FINAL}: GET customer-matches",
        )
        for row in rows
    }
    assets: dict[str, bytes] = {}
    crops: dict[str, str] = {}
    photo_response = client.get(f"/pages/{demo_id}/image")
    if photo_response.status_code != 200:
        raise RecorderError(
            f"{STEP_FINAL}: GET page image answered {photo_response.status_code}"
        )
    photo_name = f"page-photo{photo.suffix.lower() or '.png'}"
    assets[photo_name] = photo_response.content
    for row in rows:
        crop = client.get(f"/pages/{demo_id}/rows/{row['row_id']}/crop")
        if crop.status_code != 200:
            raise RecorderError(
                f"{STEP_FINAL}: GET crop answered {crop.status_code} {_code(crop)}".strip()
            )
        crop_name = f"crop-{row['line_number']:02d}.png"
        assets[crop_name] = crop.content
        crops[row["row_id"]] = crop_name
    assets["reminder-proof.png"] = proof.content

    entries = expect(
        client.get("/entries", params={"status": "confirmed"}), f"{STEP_FINAL}: GET entries"
    )
    if not entries:
        raise RecorderError(f"{STEP_FINAL}: no confirmed entry was recorded")
    latest = max(entry["entry_date"] for entry in entries)
    summary = expect(
        client.get("/summary", params={"year": latest[:4], "month": str(int(latest[5:7]))}),
        f"{STEP_FINAL}: GET summary",
    )
    fixture_parts = {
        "reference_date": today.isoformat(),
        "page": page,
        "rows": rows,
        "customer_matches": matches,
        "customers": expect(client.get("/customers"), f"{STEP_FINAL}: GET customers"),
        "entries": entries,
        "balances": expect(client.get("/balances"), f"{STEP_FINAL}: GET balances"),
        "summary": summary,
        "reminder_candidates": candidates,
        "reminder_settings": reminder_settings,
        "reminder_draft": draft,
        "reminder_approved": approved,
        "errors": errors,
        "assets": {"page_photo": photo_name, "crops": crops, "proof": "reminder-proof.png"},
    }
    return fixture_parts, assets


def assemble(
    parts: dict[str, Any],
    *,
    source: str,
    today: dt.date,
    sample_origin: dict[str, str] | None,
) -> dict[str, Any]:
    iso = today.isoformat()
    reader_model = parts["page"].get("model_used")
    fixture: dict[str, Any] = {
        "recorded_at": iso,
        "reference_date": parts["reference_date"],
        "source": source,
        "source_label": LIVE_LABEL if source == "live_gemini" else SAMPLE_LABEL,
        "reader_model": reader_model,
        "recorded_on": iso,
    }
    if sample_origin is not None:
        fixture["sample_origin"] = sample_origin
    fixture.update({k: v for k, v in parts.items() if k != "reference_date"})
    return fixture


# --------------------------------------------------------------------------
# Modes
# --------------------------------------------------------------------------
def recorder_model() -> str:
    """The live-read model: a non-blank GEMINI_MODEL, else the default."""
    return os.environ.get(MODEL_ENV_VAR, "").strip() or DEFAULT_RECORDER_MODEL


def recorder_timeout_seconds() -> float:
    """The live-read timeout: READER_TIMEOUT_SECONDS if set, else 90 seconds.

    A set value that is not a finite number greater than 0 is a RecorderError;
    the Backend would otherwise silently fall back to its 60-second default.
    """
    raw = os.environ.get(TIMEOUT_ENV_VAR, "").strip()
    if not raw:
        return DEFAULT_RECORDER_TIMEOUT_SECONDS
    try:
        value = float(raw)
    except ValueError:
        value = math.nan
    if not math.isfinite(value) or value <= 0:
        raise RecorderError(
            f"{TIMEOUT_ENV_VAR} must be a finite number of seconds greater than 0, got {raw!r}"
        )
    return value


def format_seconds(value: float) -> str:
    """``90.0`` -> ``"90"``, ``7.5`` -> ``"7.5"``."""
    return str(int(value)) if value.is_integer() else repr(value)


def run_live(photo: Path, today: dt.date) -> tuple[dict[str, Any], dict[str, bytes]]:
    if not os.environ.get("GEMINI_API_KEY", "").strip():
        raise LiveReadFailed("READER_NOT_CONFIGURED", "GEMINI_API_KEY is not set")
    # The Backend's GeminiReader resolves its model from GHOST_READER_MODEL.
    os.environ[READER_MODEL_ENV_VAR] = recorder_model()
    # backend/app/config.py reads READER_TIMEOUT_SECONDS on every request.
    os.environ[TIMEOUT_ENV_VAR] = format_seconds(recorder_timeout_seconds())
    with tempfile.TemporaryDirectory(prefix="ghost-khata-live-") as tmp:
        sandbox = Sandbox(Path(tmp))
        try:
            parts, assets = record(sandbox, photo, today)
        finally:
            sandbox.close()
    return assemble(parts, source="live_gemini", today=today, sample_origin=None), assets


def run_sample(
    state: SampleState, failure: str, today: dt.date
) -> tuple[dict[str, Any], dict[str, bytes]]:
    with tempfile.TemporaryDirectory(prefix="ghost-khata-sample-") as tmp:
        sandbox = Sandbox(Path(tmp))
        try:
            from tests.helpers import PRIMARY_TEST_MODEL, FakeReaderFactory, RecordingSleeper

            page = to_raw_page(state.rows)
            # The existing test model name; the Backend echoes it as `model_used`.
            factory = FakeReaderFactory({PRIMARY_TEST_MODEL: [page, page]})
            sandbox.use_fake_reader(factory, RecordingSleeper())
            parts, assets = record(sandbox, DEFAULT_PHOTO, today)
        finally:
            sandbox.close()
    origin = {
        "recorded_output_file": state.origin,
        "recorded_output_key": SAMPLE_PAGE_KEY,
        "fallback_reason": failure,
    }
    return assemble(parts, source="sample_data", today=today, sample_origin=origin), assets


def write_outputs(
    fixture: dict[str, Any], assets: dict[str, bytes], out: Path, assets_dir: Path
) -> None:
    assets_dir.mkdir(parents=True, exist_ok=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    for stale in (*assets_dir.glob("crop-*.png"), assets_dir / "reminder-proof.png"):
        stale.unlink(missing_ok=True)
    for stale in assets_dir.glob("page-photo.*"):
        stale.unlink(missing_ok=True)
    for name, data in assets.items():
        (assets_dir / name).write_bytes(data)
    out.write_text(json.dumps(fixture, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def confirm_fictional(args: argparse.Namespace) -> None:
    """Requirement 20.19: the operator vouches that the photo shows fictional names."""
    if args.yes_fictional:
        return
    if sys.stdin.isatty():
        answer = input("Does the sample photo show only fictional names and no real phone? [y/N] ")
        if answer.strip().lower() in {"y", "yes"}:
            return
    raise RecorderError(
        "refusing to record: pass --yes-fictional to confirm the sample photo shows only "
        "fictional customer names and no real phone number"
    )


def record_fixture(args: argparse.Namespace) -> int:
    confirm_fictional(args)
    photos = [Path(p) for p in (args.photo or [DEFAULT_PHOTO])]
    for photo in photos:
        if not photo.is_file():
            raise RecorderError(f"photo not found: {photo}")
    today = dt.date.today()
    failure: LiveReadFailed | None = None
    result: tuple[dict[str, Any], dict[str, bytes]] | None = None
    notes: list[str] = []

    if args.sample_only:
        failure = LiveReadFailed("SAMPLE_ONLY_REQUESTED", "--sample-only was given")
    else:
        timeout_s = recorder_timeout_seconds()  # fails before any read when invalid
        notes.append(f"live model: {recorder_model()} (from {MODEL_ENV_VAR} or the default)")
        notes.append(
            f"live timeout: {format_seconds(timeout_s)}s (from {TIMEOUT_ENV_VAR} or the default)"
        )
        for photo in photos:
            try:
                result = run_live(photo, today)
                notes.append(f"live read of {photo.name}: accepted")
                break
            except LiveReadFailed as exc:
                failure = exc
                notes.append(f"live read of {photo.name} failed: {exc.code}")
                break
            except LanternContentMissing as exc:
                notes.append(f"live read of {photo.name} lacks lantern content: {exc}")
        if result is None and failure is None:
            raise RecorderError(
                "the live read worked but no photo gave lantern content (needs an "
                "unresolved customer link).\n  "
                + "\n  ".join(notes)
                + "\nTry another photo with --photo (it can be repeated)."
            )

    if result is None and failure is not None and getattr(args, "live_only", False):
        raise RecorderError(
            f"the live read failed ({failure.code}) and --live-only was given, so no sample "
            "data was used. Nothing was written.\n  " + "\n  ".join(notes)
        )

    if result is None:
        assert failure is not None
        states = load_sample_states()
        if not states:
            raise RecorderError(f"no recorded output for {SAMPLE_PAGE_KEY} in {TEST_DATA_DIR}")
        for state in states:
            try:
                result = run_sample(state, failure.code, today)
                notes.append(f"sample data from {state.origin}: accepted")
                break
            except LanternContentMissing as exc:
                notes.append(f"sample data from {state.origin} lacks: {exc}")
        if result is None:
            raise RecorderError(
                "the live read failed ("
                + failure.code
                + ") and no existing sample state gives lantern content.\n  "
                + "\n  ".join(notes)
                + "\nNeeded: at least one row with an unresolved customer link. "
                "Nothing was written."
            )

    fixture, assets = result
    out = Path(args.out)
    assets_dir = Path(args.assets_dir)
    with tempfile.TemporaryDirectory(prefix="ghost-khata-check-") as tmp:
        staging = Path(tmp)
        for name, data in assets.items():
            (staging / name).write_bytes(data)
        problems = check_fixture(fixture, staging)
    if problems:
        raise RecorderError("fixture failed its checks, nothing written:\n  " + "\n  ".join(problems))

    write_outputs(fixture, assets, out, assets_dir)
    print_summary(fixture, notes, failure, out, assets_dir)
    return 0


def print_summary(
    fixture: dict[str, Any],
    notes: list[str],
    failure: LiveReadFailed | None,
    out: Path,
    assets_dir: Path,
) -> None:
    print(f"source:        {fixture['source']} ({fixture['source_label']})")
    print(f"recorded_on:   {fixture['recorded_on']}")
    print(f"reader_model:  {fixture['reader_model']}")
    if fixture["source"] == "sample_data":
        origin = fixture["sample_origin"]
        print(
            f"fallback:      the live read failed ({failure.code if failure else '?'}); the real "
            "Backend ran in-process with the existing FakeReader on test_data/page3_english.png"
        )
        print(f"               recorded output: {origin['recorded_output_file']}")
    for note in notes:
        print(f"  - {note}")
    print(
        f"rows: {len(fixture['rows'])}, customers: {len(fixture['customers'])}, "
        f"entries: {len(fixture['entries'])}, errors: {sorted(fixture['errors'])}"
    )
    print(f"wrote {out}")
    print(f"wrote {len(fixture['assets']['crops']) + 2} assets in {assets_dir}")


def dry_check(args: argparse.Namespace) -> int:
    path = Path(args.dry_check)
    try:
        fixture = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise RecorderError(f"cannot read fixture {path}: {type(exc).__name__}") from None
    if not isinstance(fixture, dict):
        raise RecorderError("fixture must be a JSON object")
    assets_dir = Path(args.assets_dir) if args.assets_dir else path.parent.parent / "assets"
    problems = check_fixture(fixture, assets_dir)
    if problems:
        print("fixture check failed:\n  " + "\n  ".join(problems), file=sys.stderr)
        return 1
    print(f"fixture ok: source={fixture['source']} label={fixture['source_label']!r}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="record-demo-fixture.py",
        description=(
            "Record the Demo_Fixture from a real in-process Backend run. Tries a live Gemini "
            "read first (GEMINI_API_KEY from the environment only; model from GEMINI_MODEL, "
            f"default {DEFAULT_RECORDER_MODEL}; timeout from {TIMEOUT_ENV_VAR}, default "
            f"{format_seconds(DEFAULT_RECORDER_TIMEOUT_SECONDS)} seconds); if that fails, falls back "
            "to the existing FakeReader on test_data/page3_english.png and labels the fixture "
            "'sample data' (--live-only stops instead and writes nothing). Run from the "
            "repository root with backend/.venv."
        ),
    )
    parser.add_argument(
        "--photo",
        action="append",
        help="sample page photo; repeatable, the first live read that passes the content "
        "check is used (default: test_data/page3_english.png)",
    )
    parser.add_argument(
        "--yes-fictional",
        action="store_true",
        help="confirm the photo shows only fictional names and no real phone number",
    )
    parser.add_argument("--out", default=str(DEFAULT_FIXTURE), help="fixture output path")
    parser.add_argument(
        "--assets-dir", default=None, help="asset output directory (default: frontend/src/demo/assets)"
    )
    source = parser.add_mutually_exclusive_group()
    source.add_argument(
        "--sample-only",
        action="store_true",
        help="skip the live read and use the sample-data fallback (never contacts Gemini)",
    )
    source.add_argument(
        "--live-only",
        action="store_true",
        help="stop instead of using sample data when the live read fails; nothing is written",
    )
    parser.add_argument(
        "--dry-check",
        metavar="FIXTURE",
        help="validate an existing fixture file and exit; records nothing",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.assets_dir is None and not args.dry_check:
        args.assets_dir = str(DEFAULT_ASSETS)
    try:
        return dry_check(args) if args.dry_check else record_fixture(args)
    except RecorderError as exc:
        print(f"record-demo-fixture: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
