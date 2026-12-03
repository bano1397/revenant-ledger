"""Static and independence checks for Ghost Reader.

**Validates: Requirements 13.7, 14.1, 14.2, 14.4, 14.5, 15.8**
"""

from __future__ import annotations

import ast
import os
import re
import socket
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
from hypothesis import settings

from ghost_reader.config import DEFAULT_MODEL

ROOT = Path(__file__).resolve().parent.parent  # ghost_reader/
REPO = ROOT.parent
THIS_FILE = Path(__file__).resolve()
SKIP_DIRS = {".venv", ".pytest_tmp", ".hypothesis", "__pycache__", ".pytest_cache", ".git"}

# The one obviously fake key used by tests; allowlisted by exact literal.
ALLOWED_FAKE_KEYS = {"AIzaFAKE-key-for-tests-0123456789"}

FORBIDDEN_PACKAGES = {"app", "backend"}
AIZA_RE = re.compile(r"AIza[0-9A-Za-z_-]{30,}")
ASSIGN_RE = re.compile(r"GEMINI_API_KEY\s*[=:]\s*['\"]?[A-Za-z0-9_\-]{16,}")
MAX_EXAMPLES_RE = re.compile(r"max_examples\s*=\s*(\d+)")


def _files(base: Path, suffixes: tuple[str, ...] | None = None) -> list[Path]:
    found: list[Path] = []
    for path in base.rglob("*"):
        if not path.is_file() or SKIP_DIRS & set(path.relative_to(base).parts):
            continue
        if path.suffix == ".pyc" or path.name.endswith(".egg-info"):
            continue
        if suffixes is None or path.suffix in suffixes:
            found.append(path)
    return found


def _py_files() -> list[Path]:
    return _files(ROOT / "src", (".py",)) + _files(ROOT / "tests", (".py",))


def _root_name(module: str) -> str:
    return module.split(".")[0]


def _forbidden_refs(tree: ast.AST) -> list[str]:
    bad: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            bad += [a.name for a in node.names if _root_name(a.name) in FORBIDDEN_PACKAGES]
        elif isinstance(node, ast.ImportFrom):
            if node.level > 0 and node.module and _root_name(node.module) in FORBIDDEN_PACKAGES:
                bad.append("." * node.level + node.module)
            elif node.level == 0 and node.module and _root_name(node.module) in FORBIDDEN_PACKAGES:
                bad.append(node.module)
        elif isinstance(node, ast.Call):
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
            if name in {"import_module", "__import__"} and node.args:
                arg = node.args[0]
                if (
                    isinstance(arg, ast.Constant)
                    and isinstance(arg.value, str)
                    and _root_name(arg.value) in FORBIDDEN_PACKAGES
                ):
                    bad.append(arg.value)
    return bad


# ---------------------------------------------------------------- independence


def test_scanner_detects_forbidden_imports() -> None:
    """Guard the guard: the scanner must flag every import form."""
    src = (
        "import app\nimport backend.app.main\nfrom app.models import x\n"
        "from backend.app import y\nimport importlib\n"
        "importlib.import_module('app.database')\n__import__('backend')\n"
        "from ghost_reader import config\nimport os\n"
    )
    assert len(_forbidden_refs(ast.parse(src))) == 6


def test_no_python_file_imports_ghost_khata_app() -> None:
    offenders: dict[str, list[str]] = {}
    files = _py_files()
    assert files, "expected python files under src and tests"
    for path in files:
        refs = _forbidden_refs(ast.parse(path.read_text(encoding="utf-8"), filename=str(path)))
        if refs:
            offenders[str(path.relative_to(ROOT))] = refs
    assert offenders == {}


def test_no_sys_path_manipulation_towards_backend() -> None:
    offenders: list[str] = []
    for path in _py_files():
        if path == THIS_FILE:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                continue
            if node.func.attr not in {"insert", "append", "extend"}:
                continue
            if "sys.path" not in ast.unparse(node.func.value):
                continue
            if "backend" in ast.unparse(node).lower() or ".." in ast.unparse(node):
                offenders.append(str(path.relative_to(ROOT)))
    assert offenders == []


def test_no_python_file_mentions_backend_in_import_context() -> None:
    pattern = re.compile(r"^\s*(?:from|import)\s+backend\b|sys\.path[^\n]*backend", re.M)
    offenders = [
        str(p.relative_to(ROOT))
        for p in _py_files()
        if p != THIS_FILE and pattern.search(p.read_text(encoding="utf-8"))
    ]
    assert offenders == []


# --------------------------------------------------------------------- secrets


def _secret_scan_files() -> list[Path]:
    files = [p for p in _files(ROOT) if p != THIS_FILE]
    for extra in (REPO / ".env.example", REPO / "README.md"):
        if extra.exists():
            files.append(extra)
    if (REPO / ".kiro").is_dir():
        files += _files(REPO / ".kiro")
    return files


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return None


def test_secret_regexes_match_what_they_should() -> None:
    assert AIZA_RE.search("AIza" + "a" * 35)
    assert not AIZA_RE.search("AIzaFAKE-key-for-tests-0123456789".replace("AIza", "AIz"))
    assert ASSIGN_RE.search('GEMINI_API_KEY = "abcdefghijklmnop1234"')
    assert not ASSIGN_RE.search("GEMINI_API_KEY=")
    assert not ASSIGN_RE.search("GEMINI_API_KEY=${GEMINI_API_KEY}")


def test_no_key_like_values_in_repo_files() -> None:
    offenders: list[str] = []
    for path in _secret_scan_files():
        text = _read_text(path)
        if text is None:
            continue
        in_tests = ROOT / "tests" in path.parents
        for match in AIZA_RE.finditer(text):
            if match.group(0) not in ALLOWED_FAKE_KEYS:
                offenders.append(f"{path}: {match.group(0)[:8]}...")
        if not in_tests:
            for match in ASSIGN_RE.finditer(text):
                offenders.append(f"{path}: {match.group(0)[:20]}...")
    assert offenders == []


def test_no_dotenv_file_inside_ghost_reader() -> None:
    dotenvs = [p for p in _files(ROOT) if p.name == ".env" or p.name.startswith(".env.") and p.name != ".env.example"]
    assert dotenvs == []


# ------------------------------------------------------------------- pyproject

BOUNDED_RE = re.compile(r"^[A-Za-z0-9_.\-]+(\[[^\]]+\])?\s*(?:==\s*[0-9][^,\s]*|>=\s*[0-9][^,\s]*\s*,\s*<\s*[0-9][^,\s]*)$")


@pytest.fixture(scope="module")
def pyproject() -> dict:
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def test_pyproject_dependencies_have_lower_and_upper_bounds(pyproject: dict) -> None:
    deps = list(pyproject["project"]["dependencies"])
    test_deps = list(pyproject["project"]["optional-dependencies"]["test"])
    assert deps and test_deps
    unbounded = [d for d in deps + test_deps if not BOUNDED_RE.match(d.strip())]
    assert unbounded == []


def test_bounded_regex_rejects_loose_specs() -> None:
    for bad in ("pydantic", "pydantic>=2", "pydantic<3", "pydantic>2,<3", "pydantic~=2.6"):
        assert not BOUNDED_RE.match(bad)
    for good in ("pydantic>=2.6,<3", "pydantic==2.6.1", "hypothesis>=6.100,<7"):
        assert BOUNDED_RE.match(good)


def test_pyproject_metadata(pyproject: dict) -> None:
    project = pyproject["project"]
    assert project["name"] == "ghost-reader"
    assert project["requires-python"].replace(" ", "") == ">=3.12"
    names = {re.split(r"[<>=!~\[ ]", d, maxsplit=1)[0].lower() for d in project["optional-dependencies"]["test"]}
    assert {"pytest", "hypothesis"} <= names


# --------------------------------------------------------------- model literal


def test_default_model_only_in_src_config() -> None:
    src_hits = [
        p.relative_to(ROOT).as_posix()
        for p in _files(ROOT / "src")
        if p.suffix != ".pyc" and DEFAULT_MODEL in (_read_text(p) or "")
    ]
    assert src_hits == ["src/ghost_reader/config.py"]
    # POWER.md names the default for users; test_power checks it matches config.py.
    for power_file in _files(ROOT / "POWER"):
        if power_file.name != "POWER.md":
            assert DEFAULT_MODEL not in (_read_text(power_file) or ""), power_file
    test_hits = [
        p.name for p in _files(ROOT / "tests", (".py",)) if p != THIS_FILE and DEFAULT_MODEL in (_read_text(p) or "")
    ]
    assert test_hits == []


# ------------------------------------------------------------ network / no key


def test_network_guard_is_active() -> None:
    from conftest import NetworkAccessError

    with pytest.raises(NetworkAccessError):
        socket.create_connection(("example.invalid", 443))
    s = socket.socket()
    try:
        with pytest.raises(NetworkAccessError):
            s.connect(("127.0.0.1", 9))
    finally:
        s.close()


def test_suite_runs_without_key_in_this_process() -> None:
    if os.environ.get("GEMINI_API_KEY"):
        pytest.skip("suite was started with GEMINI_API_KEY set")
    assert "GEMINI_API_KEY" not in os.environ


def test_suite_subset_passes_without_key_or_model() -> None:
    env = {k: v for k, v in os.environ.items() if k not in {"GEMINI_API_KEY", "GHOST_READER_MODEL"}}
    proc = subprocess.run(
        [
            sys.executable, "-m", "pytest", "-q", "-x",
            "tests/test_config.py", "tests/test_digits_properties.py",
            "-p", "no:cacheprovider",
        ],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=100,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr


# ------------------------------------------------------------ hypothesis settings


def test_hypothesis_profile_has_at_least_100_examples() -> None:
    assert settings.get_profile("ghost_reader").max_examples >= 100


def test_no_test_sets_max_examples_below_100() -> None:
    offenders: list[str] = []
    for path in _files(ROOT / "tests", (".py",)):
        if path == THIS_FILE:
            continue
        for match in MAX_EXAMPLES_RE.finditer(path.read_text(encoding="utf-8")):
            if int(match.group(1)) < 100:
                offenders.append(f"{path.name}: max_examples={match.group(1)}")
    assert offenders == []
