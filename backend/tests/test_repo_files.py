"""Repo hygiene: ignore rules and .env.example variable names (no values, no keys)."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
ENV_EXAMPLES = [ROOT / ".env.example", ROOT / "backend" / ".env.example"]
IGNORE_PATHS = ["backend/corrections/", "backend/page_images/", ".pytest_tmp/"]
PAGE_REVIEW_VARS = [
    "PAGE_IMAGE_DIR",
    "CORRECTIONS_DIR",
    "GHOST_READER_FALLBACK_MODEL",
    "READER_BUSY_RETRIES",
    "READER_BUSY_BACKOFF_SECONDS",
    "READER_TIMEOUT_SECONDS",
    "PAGE_REVIEW_RECOVER_ON_STARTUP",
    "DEFAULT_COUNTRY_CODE",
    "QUERY_USE_GEMINI",
    "QUERY_GEMINI_TIMEOUT_SECONDS",
    "GEMINI_QUERY_MODEL",
    "CORS_ALLOW_ORIGINS",
    "SHOP_TIMEZONE",
    "APP_ACCESS_TOKEN",
]
# Non-secret defaults that backend/.env.example may show; every other value stays empty.
ALLOWED_DEFAULTS = {
    "CORS_ALLOW_ORIGINS": "http://localhost:3000",
    "SHOP_TIMEZONE": "Asia/Karachi",
}


def _assignments(path: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip().startswith("#") or "=" not in line:
            continue
        name, _, value = line.partition("=")
        result[name.strip()] = value.strip()
    return result


def test_gitignore_lists_runtime_paths():
    lines = {
        line.strip()
        for line in (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    }
    for entry in IGNORE_PATHS:
        assert entry in lines
    assert ".kiro/" not in lines


@pytest.mark.parametrize("path", ENV_EXAMPLES, ids=lambda p: str(p.relative_to(ROOT)))
def test_env_example_lists_names_with_empty_values(path: Path):
    assignments = _assignments(path)
    for name in PAGE_REVIEW_VARS:
        assert name in assignments, f"{name} missing from {path}"
        allowed = {"", ALLOWED_DEFAULTS.get(name, "")}
        assert assignments[name] in allowed, f"{name} must have no value in {path}"


@pytest.mark.parametrize("path", ENV_EXAMPLES, ids=lambda p: str(p.relative_to(ROOT)))
def test_env_example_has_no_key_like_text(path: Path):
    text = path.read_text(encoding="utf-8")
    assert not re.search(r"AIza[0-9A-Za-z_\-]{20,}", text)
    assert not re.search(r"(?im)^[^#\n]*(api[_-]?key|secret|token)[^=\n]*=[ \t]*\S", text)
