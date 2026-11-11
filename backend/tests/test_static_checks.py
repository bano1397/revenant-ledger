"""Privacy and static checks over backend source (Requirements 2.13, 2.14, 8.30, 9.4, 9.6, 9.18)."""
import re
from pathlib import Path

import ghost_reader
from ghost_reader import config as reader_config

BACKEND = Path(__file__).resolve().parents[1]
APP = BACKEND / "app"
TESTS = BACKEND / "tests"
THIS_FILE = Path(__file__).resolve()


def _py(root: Path) -> list[Path]:
    return [p for p in root.rglob("*.py") if "__pycache__" not in p.parts]


def _hits(files: list[Path], pattern: str) -> list[str]:
    rx = re.compile(pattern)
    return [f"{p.name}:{n}" for p in files for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1) if rx.search(line)]


def test_no_static_files_or_mounts() -> None:
    assert _hits(_py(APP), r"StaticFiles|\.mount\(|\bmount\(") == []


def test_no_model_literals_in_app() -> None:
    model = reader_config.DEFAULT_MODEL
    assert model
    assert _hits(_py(APP), re.escape(model)) == []
    assert _hits(_py(APP), r"gemini-") == []


def test_no_tmp_paths() -> None:
    files = [p for p in _py(APP) + _py(TESTS) if p.resolve() != THIS_FILE]
    assert _hits(files, r"""["']/tmp\b""") == []


def test_no_hardcoded_keys() -> None:
    assert _hits(_py(APP), r"AIza[0-9A-Za-z_\-]{20,}|sk-[A-Za-z0-9]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY") == []


def test_no_analytics_or_third_party_urls() -> None:
    urls = _hits(_py(APP), r"https?://(?!((localhost|127\.0\.0\.1|testserver)\b|wa\.me/))")
    assert urls == []
    assert _hits(_py(APP), r"(?i)google-analytics|segment\.|mixpanel|sentry|posthog|amplitude") == []


def test_pinned_entries_present() -> None:
    req = (BACKEND / "requirements.txt").read_text(encoding="utf-8")
    proj = (BACKEND / "pyproject.toml").read_text(encoding="utf-8")
    assert "-e ../ghost_reader" in req
    assert "python-multipart==0.0.33" in req and "Pillow==12.3.0" in req
    for pin in ("ghost-reader==0.1.0", "python-multipart==0.0.33", "Pillow==12.3.0"):
        assert pin in proj


def test_ghost_reader_all_resolves() -> None:
    assert ghost_reader.__all__
    for name in ghost_reader.__all__:
        assert hasattr(ghost_reader, name), name


def test_page_review_migration_exists() -> None:
    text = "\n".join(p.read_text(encoding="utf-8") for p in (BACKEND / "alembic" / "versions").glob("*.py"))
    for table in ("import_batches", "pages", "page_rows", "audit_reports"):
        assert f"op.create_table('{table}'" in text or f'op.create_table("{table}"' in text
