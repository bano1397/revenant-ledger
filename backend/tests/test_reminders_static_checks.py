"""Import guard and static checks for reminders and queries (Req 5.13-5.15, 7.8, 7.12, 10.2-10.6, 11.18)."""
import ast
import re
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
ROOT = BACKEND.parent
APP = BACKEND / "app"
SCANNED = [APP / "reminders", APP / "queries"]
BRIDGE = APP / "queries" / "gemini_extractor.py"
FORBIDDEN = {"httpx", "requests", "urllib.request", "http.client", "aiohttp", "socket", "google"}
NEW_ENV_NAMES = (
    "DEFAULT_COUNTRY_CODE",
    "QUERY_USE_GEMINI",
    "QUERY_GEMINI_TIMEOUT_SECONDS",
    "GEMINI_QUERY_MODEL",
    "CORS_ALLOW_ORIGINS",
)


def _py(*roots: Path) -> list[Path]:
    return sorted(p for r in roots for p in r.rglob("*.py") if "__pycache__" not in p.parts)


def _imports(path: Path) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
            found.update(f"{node.module}.{a.name}" for a in node.names)
    return found


def _forbidden(mod: str) -> bool:
    return any(mod == f or mod.startswith(f + ".") for f in FORBIDDEN)


def test_scanned_packages_exist() -> None:
    assert len(_py(*SCANNED)) > 20


def test_no_http_client_imports() -> None:
    bad = [
        f"{p.name}:{m}"
        for p in _py(*SCANNED)
        if p.resolve() != BRIDGE.resolve()
        for m in _imports(p)
        if _forbidden(m)
    ]
    assert bad == []


def test_gemini_bridge_uses_ghost_reader_only() -> None:
    mods = _imports(BRIDGE)
    assert any(m.startswith("ghost_reader") for m in mods)
    # Only the lazy google.genai `types` import is allowed; no other client library.
    assert {m for m in mods if _forbidden(m)} <= {"google.genai", "google.genai.types"}
    assert not {m for m in mods if m.split(".")[0] in {"httpx", "requests", "aiohttp", "socket", "urllib", "http"}}


def test_no_analytics_or_float_money() -> None:
    files = _py(*SCANNED)
    rx_bad = re.compile(r"(?i)analytics|telemetry|tracking|mixpanel|sentry|posthog|amplitude|segment\.")
    rx_float = re.compile(r"(?i)(paisa|amount|balance|rupee).*(\bfloat\b|\bDecimal\b)|(\bfloat\b|\bDecimal\b).*(paisa|amount|balance)")
    hits = []
    for p in files:
        for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            # validation.py legitimately names float to REJECT float money (Req 7.2).
            float_hit = p.name != "validation.py" and rx_float.search(line)
            if rx_bad.search(line) or float_hit:
                hits.append(f"{p.name}:{n}")
    assert hits == []


def test_no_key_like_values_in_new_files() -> None:
    rx = re.compile(r"AIza[0-9A-Za-z_\-]{20,}|sk-[A-Za-z0-9]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY")
    files = _py(*SCANNED) + [Path(__file__)]
    assert [p.name for p in files if rx.search(p.read_text(encoding="utf-8"))] == []


@pytest.fixture(scope="module")
def openapi_paths() -> dict:
    from app.main import app

    return app.openapi()["paths"]


def test_no_bulk_approve_or_send_routes(openapi_paths: dict) -> None:
    assert any(p.startswith("/reminders") for p in openapi_paths)
    assert [p for p in openapi_paths if re.search(r"approve-all|bulk|send", p, re.I)] == []


def test_approve_is_per_reminder_only(openapi_paths: dict) -> None:
    assert [p for p in openapi_paths if "approve" in p] == ["/reminders/{reminder_id}/approve"]


def test_no_audio_upload_routes(openapi_paths: dict) -> None:
    for path, ops in openapi_paths.items():
        if not path.startswith(("/queries", "/reminders", "/customers/{customer_id}/reminder-settings")):
            continue
        assert not re.search(r"audio|voice|speech", path, re.I), path
        for op in ops.values():
            content = (op.get("requestBody") or {}).get("content", {})
            assert set(content) <= {"application/json"}, (path, set(content))
    src = "\n".join(
        p.read_text(encoding="utf-8")
        for p in _py(APP / "routers")
        if p.name in {"queries.py", "reminders.py", "reminder_settings.py"}
    )
    assert "UploadFile" not in src


@pytest.mark.parametrize("env_file", [BACKEND / ".env.example", ROOT / ".env.example"])
def test_env_examples_list_new_names_without_values(env_file: Path) -> None:
    lines = [ln.strip() for ln in env_file.read_text(encoding="utf-8").splitlines()]
    # CORS_ALLOW_ORIGINS may show its non-secret local default (backend/.env.example).
    allowed = {"CORS_ALLOW_ORIGINS": "http://localhost:3000"}
    for name in NEW_ENV_NAMES:
        ok = f"{name}=" in lines or (name in allowed and f"{name}={allowed[name]}" in lines)
        assert ok, f"{name} missing or has a value in {env_file}"
