"""Power packaging tests (Requirements 3.12, 13.1-13.7).

Offline only: reads files and package metadata, never touches the network.
"""

from __future__ import annotations

import json
import re
import sys
import tomllib
from importlib import metadata, resources
from pathlib import Path

import pytest
import yaml

PKG_DIR = Path(__file__).parents[1]
REPO_ROOT = Path(__file__).parents[2]
POWER_MD = PKG_DIR / "POWER" / "POWER.md"
MCP_JSON = PKG_DIR / "POWER" / "mcp.json"
PYPROJECT = PKG_DIR / "pyproject.toml"
ENV_EXAMPLE = REPO_ROOT / ".env.example"

CONFIDENCES = {"high", "medium", "low"}
API_KEY_RE = re.compile(r"AIza[0-9A-Za-z_-]{20,}")
ASSIGN_RE = re.compile(r"GEMINI_API_KEY\s*[=:]\s*(\S{8,})")


def _power_text() -> str:
    return POWER_MD.read_text(encoding="utf-8")


def _front_matter_and_body() -> tuple[dict, str]:
    text = _power_text()
    match = re.match(r"\A---\n(.*?)\n---\n(.*)\Z", text, re.DOTALL)
    assert match, "POWER.md must start with YAML front matter"
    return yaml.safe_load(match.group(1)), match.group(2)


def _example_section() -> str:
    _, body = _front_matter_and_body()
    parts = re.split(r"(?m)^#{1,6}\s+Example\b.*$", body)
    assert len(parts) == 2, "exactly one example heading expected"
    return parts[1]


def _example_result() -> dict:
    blocks = re.findall(r"```json\n(.*?)\n```", _example_section(), re.DOTALL)
    parsed = [json.loads(b) for b in blocks]
    results = [p for p in parsed if "result" in p]
    assert len(results) == 1
    return results[0]["result"]


# ---------------------------------------------------------------- POWER.md


def test_front_matter_fields() -> None:
    meta, _ = _front_matter_and_body()
    assert meta["name"] == "ghost-reader"
    desc = meta["description"]
    assert isinstance(desc, str) and desc.strip()
    assert len(desc) <= 300
    assert len(meta["keywords"]) >= 3


def test_body_documents_tools_and_rules() -> None:
    _, body = _front_matter_and_body()
    for tool in ("read_page", "list_schemas", "validate_schema"):
        assert f"`{tool}`" in body or f"### {tool}" in body
    assert "proposed" in body
    assert re.search(r"human|person", body, re.IGNORECASE)
    assert "confirm" in body
    assert "GEMINI_API_KEY" in body and "GHOST_READER_MODEL" in body
    table = {
        m.group(1): m.group(2)
        for m in re.finditer(r"\|\s*`(\w+)`\s*\|\s*(Yes|No)\s*\|", body)
    }
    assert table["GEMINI_API_KEY"] == "Yes"
    assert table["GHOST_READER_MODEL"] == "No"


def test_exactly_one_khata_example() -> None:
    _, body = _front_matter_and_body()
    assert len(re.findall(r"(?m)^#{1,6}\s+Example\b", body)) == 1
    section = _example_section()
    assert section.count('"schema_name": "khata"') >= 1
    assert _example_result()["schema_name"] == "khata"


def test_example_cells_and_rows_are_valid() -> None:
    result = _example_result()
    assert result["rows"]
    for row in result["rows"]:
        assert row["status"] == "proposed"
        for cell in row["cells"].values():
            assert cell["confidence"] in CONFIDENCES
        amount = row["cells"]["amount"]["value"]
        assert amount is None or (
            isinstance(amount, int) and not isinstance(amount, bool)
        )


def test_example_arithmetic_is_consistent() -> None:
    result = _example_result()
    clear = [
        r["cells"]["amount"]["value"]
        for r in result["rows"]
        if not r["cells"]["amount"]["unclear"]
        and r["cells"]["amount"]["value"] is not None
    ]
    arith = result["arithmetic"]
    assert arith["computed_total_paisa"] == sum(clear)
    assert (
        arith["difference_paisa"]
        == arith["written_total_paisa"] - arith["computed_total_paisa"]
    )
    assert arith["mismatch"] == (arith["difference_paisa"] != 0)


def test_power_md_has_no_secrets() -> None:
    text = _power_text()
    assert not API_KEY_RE.search(text)
    for m in ASSIGN_RE.finditer(text):
        assert False, f"key-like assignment in POWER.md: {m.group(0)[:20]}"


# ---------------------------------------------------------------- mcp.json


def test_mcp_json_server_definition() -> None:
    data = json.loads(MCP_JSON.read_text(encoding="utf-8"))
    servers = data["mcpServers"]
    assert list(servers) == ["ghost-reader-mcp"]
    server = servers["ghost-reader-mcp"]
    assert server["command"] == "ghost-reader-mcp"
    assert "url" not in server
    assert server.get("transport", "stdio") == "stdio"
    assert server["env"] == {
        "GEMINI_API_KEY": "${GEMINI_API_KEY}",
        "GHOST_READER_MODEL": "${GHOST_READER_MODEL}",
    }


# ---------------------------------------------------------------- console script


def test_pyproject_declares_script() -> None:
    data = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    assert (
        data["project"]["scripts"]["ghost-reader-mcp"]
        == "ghost_reader.mcp_server:main"
    )


def test_entry_point_resolves() -> None:
    eps = metadata.entry_points(group="console_scripts")
    matches = [ep for ep in eps if ep.name == "ghost-reader-mcp"]
    assert matches, "ghost-reader-mcp entry point not installed"
    assert matches[0].value == "ghost_reader.mcp_server:main"
    assert callable(matches[0].load())


def test_console_script_installed_next_to_interpreter() -> None:
    assert (Path(sys.executable).parent / "ghost-reader-mcp").exists()


# ---------------------------------------------------------------- .env.example


def test_env_example_lists_names_with_empty_values() -> None:
    assigned: dict[str, str] = {}
    for line in ENV_EXAMPLE.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        name, _, value = stripped.partition("=")
        assigned[name.strip()] = value.split("#", 1)[0].strip()
    for name in ("GEMINI_API_KEY", "GHOST_READER_MODEL"):
        assert name in assigned
        assert assigned[name] == ""
    for value in assigned.values():
        assert not API_KEY_RE.search(value)
        assert not re.fullmatch(r"[0-9A-Za-z_-]{32,}", value)


# ---------------------------------------------------------------- package data


@pytest.mark.parametrize("name", ["khata.yaml", "milk_register.yaml"])
def test_bundled_yaml_is_package_data(name: str) -> None:
    res = resources.files("ghost_reader").joinpath("schemas", name)
    assert res.is_file()
    assert isinstance(yaml.safe_load(res.read_text(encoding="utf-8")), dict)


# ---------------------------------------------------------------- audit fixes
def test_power_md_names_the_real_default_model() -> None:
    from ghost_reader.config import DEFAULT_MODEL

    body = _power_text()
    assert f"`{DEFAULT_MODEL}`" in body
    assert "2.5 Flash" not in body


def test_power_md_has_no_package_index_install() -> None:
    assert "package index" not in _power_text().lower()


def test_power_md_documents_every_mcp_error_type() -> None:
    from ghost_reader.mcp_server import INTERNAL_ERROR, INVALID_IMAGE

    body = _power_text()
    for kind in (INVALID_IMAGE, INTERNAL_ERROR, "invalid_input", "config_error"):
        assert f"`{kind}`" in body


def test_pyproject_license_and_readme() -> None:
    import tomllib

    project = tomllib.loads((PKG_DIR / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert project["license"] == "MIT"
    readme = PKG_DIR / project["readme"]
    assert readme.is_file() and "POWER/POWER.md" in readme.read_text(encoding="utf-8")
