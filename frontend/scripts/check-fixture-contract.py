"""Mock_Backend and demo fixture contract check (Requirements 18.11, 20.23).

Loads every JSON file under ``frontend/tests/mock-backend/data/`` and
``frontend/src/demo/fixtures/`` and validates each response object against
the real pydantic response models of the Backend. Run it from the
repository root with the Backend virtualenv:

    backend/.venv/bin/python frontend/scripts/check-fixture-contract.py

or from ``frontend/`` with ``npm run check:contract``.

Beyond pydantic validation, a response object must carry exactly the keys
the Backend sends: a key the model does not declare is drift (the Frontend
would read a field that never arrives), and so is a declared key that is
absent. Error bodies are the exception: the Backend passes extra keys
through (``message_ur``, ``missing_fields``, ...), so only extra keys are
allowed there. Exits 1 with the failing file and field on any problem.
"""
from __future__ import annotations

import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
MOCK_DATA_DIR = REPO_ROOT / "frontend" / "tests" / "mock-backend" / "data"
DEMO_DIR = REPO_ROOT / "frontend" / "src" / "demo" / "fixtures"

sys.path.insert(0, str(BACKEND_DIR))

from pydantic import BaseModel, TypeAdapter, ValidationError  # noqa: E402

from app.schemas.audit import AuditRecordRead  # noqa: E402
from app.schemas.balance import BalanceRecord  # noqa: E402
from app.schemas.common import ErrorResponse  # noqa: E402
from app.schemas.customer import CustomerRead  # noqa: E402
from app.schemas.entry import EntryRead  # noqa: E402
from app.schemas.imports import AuditReportRead, ImportRead  # noqa: E402
from app.schemas.page_review import (  # noqa: E402
    Notice,
    PageRead,
    PageRowRead,
    PageWithRows,
    Paginated,
)
from app.schemas.query import QueryAnswer, QueryRequest  # noqa: E402
from app.schemas.reminder import CandidateRead, ReminderRead, ReminderSettingsRead  # noqa: E402
from app.schemas.summary import MonthlySummary  # noqa: E402
from app.services.name_matcher import MatchResult  # noqa: E402

Problems = list[str]
Checker = Callable[[Any, str, Problems], None]

# --------------------------------------------------------------------------
# Core validation
# --------------------------------------------------------------------------


def _fmt_loc(prefix: str, loc: tuple[Any, ...]) -> str:
    parts = [prefix] + [f"[{p}]" if isinstance(p, int) else f".{p}" for p in loc]
    return "".join(parts).replace(".[", "[")


def _compare_keys(given: Any, dumped: Any, path: str, problems: Problems, allow_missing: bool) -> None:
    """Report keys in ``given`` the Backend never sends, and (unless allowed)
    keys the Backend always sends that ``given`` lacks."""
    if isinstance(given, dict) and isinstance(dumped, dict):
        for key in given:
            if key not in dumped:
                problems.append(f"{path}.{key}: field not in the Backend model")
        if not allow_missing:
            for key in dumped:
                if key not in given:
                    problems.append(f"{path}.{key}: field missing (the Backend always sends it)")
        for key in given.keys() & dumped.keys():
            _compare_keys(given[key], dumped[key], f"{path}.{key}", problems, allow_missing)
    elif isinstance(given, list) and isinstance(dumped, list):
        for index, (g, d) in enumerate(zip(given, dumped)):
            _compare_keys(g, d, f"{path}[{index}]", problems, allow_missing)


def validate(tp: Any, value: Any, path: str, problems: Problems, *, allow_missing: bool = False) -> None:
    """Validate ``value`` as the JSON the Backend would emit for type ``tp``."""
    adapter = TypeAdapter(tp)
    try:
        parsed = adapter.validate_json(json.dumps(value), strict=True)
    except ValidationError as exc:
        for err in exc.errors():
            problems.append(f"{_fmt_loc(path, tuple(err['loc']))}: {err['msg']}")
        return
    _compare_keys(value, adapter.dump_python(parsed, mode="json"), path, problems, allow_missing)


def model(tp: Any) -> Checker:
    return lambda value, path, problems: validate(tp, value, path, problems)


def mapping_of(tp: Any) -> Checker:
    """A ``{key: tp}`` map built by the fixture author, not a Backend body."""

    def check(value: Any, path: str, problems: Problems) -> None:
        if not isinstance(value, dict):
            problems.append(f"{path}: expected an object map")
            return
        for key, item in value.items():
            validate(tp, item, f"{path}.{key}", problems)

    return check


def check_error_body(body: Any, path: str, problems: Problems) -> None:
    # The Backend passes extra keys through on error bodies.
    adapter = TypeAdapter(ErrorResponse)
    try:
        adapter.validate_json(json.dumps(body), strict=True)
    except ValidationError as exc:
        for err in exc.errors():
            problems.append(f"{_fmt_loc(path, tuple(err['loc']))}: {err['msg']}")


def check_errors(value: Any, path: str, problems: Problems) -> None:
    """``{name: {status, body, headers?}}``; ``body`` is an ErrorResponse."""
    if not isinstance(value, dict):
        problems.append(f"{path}: expected an object map")
        return
    for name, item in value.items():
        item_path = f"{path}.{name}"
        if not isinstance(item, dict):
            problems.append(f"{item_path}: expected {{status, body}}")
            continue
        extra = set(item) - {"status", "body", "headers"}
        if extra:
            problems.append(f"{item_path}: unexpected keys {sorted(extra)}")
        status = item.get("status")
        if not isinstance(status, int) or isinstance(status, bool) or not 400 <= status <= 599:
            problems.append(f"{item_path}.status: expected an HTTP error status, got {status!r}")
        headers = item.get("headers")
        if headers is not None and not (
            isinstance(headers, dict) and all(isinstance(v, str) for v in headers.values())
        ):
            problems.append(f"{item_path}.headers: expected a map of strings")
        if "body" not in item:
            problems.append(f"{item_path}.body: field missing")
        else:
            check_error_body(item["body"], f"{item_path}.body", problems)


def check_queries(value: Any, path: str, problems: Problems) -> None:
    """``{name: {request: QueryRequest, answer: QueryAnswer}}``."""
    if not isinstance(value, dict):
        problems.append(f"{path}: expected an object map")
        return
    declared = set(QueryRequest.model_fields)
    for name, item in value.items():
        item_path = f"{path}.{name}"
        if not isinstance(item, dict) or set(item) != {"request", "answer"}:
            problems.append(f"{item_path}: expected exactly {{request, answer}}")
            continue
        request = item["request"]
        # QueryRequest allows extra keys and optional fields; a fixture request
        # should still only use the declared ones.
        validate(QueryRequest, request, f"{item_path}.request", problems, allow_missing=True)
        if isinstance(request, dict):
            for key in set(request) - declared:
                problems.append(f"{item_path}.request.{key}: field not in the Backend model")
        validate(QueryAnswer, item["answer"], f"{item_path}.answer", problems)


def skip(value: Any, path: str, problems: Problems) -> None:
    return None


# --------------------------------------------------------------------------
# File and key tables
# --------------------------------------------------------------------------

MOCK_FILES: dict[str, Checker] = {
    "page.json": model(PageWithRows),
    "pages.json": model(Paginated[PageRead]),
    "customers.json": model(list[CustomerRead]),
    "entries.json": model(list[EntryRead]),
    "balances.json": model(list[BalanceRecord]),
    "summary.json": model(MonthlySummary),
    "audit-records.json": model(list[AuditRecordRead]),
    "reminder-settings.json": mapping_of(ReminderSettingsRead),
    "reminder-candidates.json": model(Paginated[CandidateRead]),
    "reminder-draft.json": model(ReminderRead),
    "reminder-approved.json": model(ReminderRead),
    "queries.json": check_queries,
    "import.json": model(ImportRead),
    "audit-report.json": model(AuditReportRead),
    "errors.json": check_errors,
    "notices.json": mapping_of(Notice),
    "images.json": skip,  # base64 PNG bytes, not a Backend model
}

DEMO_METADATA_KEYS = {
    "source",
    "source_label",
    "recorded_on",
    "recorded_at",
    "reader_model",
    "reference_date",
    "sample_origin",
    "assets",
}

DEMO_KEYS: dict[str, Checker] = {
    "page": model(PageWithRows),
    "rows": model(list[PageRowRead]),
    "customer_matches": mapping_of(MatchResult),
    "customers": model(list[CustomerRead]),
    "entries": model(list[EntryRead]),
    "balances": model(list[BalanceRecord]),
    "summary": model(MonthlySummary),
    "reminder_candidates": model(Paginated[CandidateRead]),
    "reminder_settings": mapping_of(ReminderSettingsRead),
    "reminder_draft": model(ReminderRead),
    "reminder_approved": model(ReminderRead),
    "errors": check_errors,
}


# --------------------------------------------------------------------------
# Runner
# --------------------------------------------------------------------------


def _load(path: Path, problems: Problems) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        problems.append(f"{path.name}: cannot read JSON ({exc})")
        return None


def check_mock_dir(directory: Path) -> Problems:
    problems: Problems = []
    files = sorted(directory.glob("*.json"))
    if not files:
        problems.append(f"{directory}: no Mock_Backend data files found")
    for path in files:
        checker = MOCK_FILES.get(path.name)
        if checker is None:
            problems.append(f"{path.name}: no Backend model mapped for this file")
            continue
        value = _load(path, problems)
        if value is not None:
            checker(value, path.name, problems)
    return problems


def check_demo_fixture(path: Path) -> Problems:
    problems: Problems = []
    value = _load(path, problems)
    if value is None:
        return problems
    if not isinstance(value, dict):
        return [f"{path.name}: expected a JSON object"]
    for key, item in value.items():
        if key in DEMO_METADATA_KEYS:
            continue
        checker = DEMO_KEYS.get(key)
        if checker is None:
            problems.append(f"{path.name}.{key}: no Backend model mapped for this key")
            continue
        checker(item, f"{path.name}.{key}", problems)
    return problems


def main() -> int:
    problems = check_mock_dir(MOCK_DATA_DIR)
    demo_files = sorted(DEMO_DIR.glob("*.json")) if DEMO_DIR.is_dir() else []
    for path in demo_files:
        problems.extend(check_demo_fixture(path))
    checked = len(list(MOCK_DATA_DIR.glob("*.json"))) + len(demo_files)
    if problems:
        print(f"Contract check FAILED ({len(problems)} problem(s)):", file=sys.stderr)
        for problem in problems:
            print(f"  {problem}", file=sys.stderr)
        return 1
    print(f"Contract check passed: {checked} file(s) match the Backend models.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
