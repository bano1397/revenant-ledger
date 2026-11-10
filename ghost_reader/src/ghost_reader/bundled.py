"""Bundled Register_Schemas: list and load them from package data."""
from __future__ import annotations

from importlib import resources
from importlib.resources.abc import Traversable
from typing import Sequence

from pydantic import BaseModel, Field

from ghost_reader.errors import SchemaValidationError
from ghost_reader.schema import RegisterSchema, validate_schema_yaml

BUNDLED_PACKAGE = "ghost_reader.schemas"
EXPECTED_NAMES: tuple[str, ...] = ("khata", "milk_register")
_SUFFIX = ".yaml"


class BundledInfo(BaseModel):
    name: str
    description: str


class BundledList(BaseModel):
    items: list[BundledInfo] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


def _root(package: str | Traversable) -> Traversable:
    if isinstance(package, str):
        return resources.files(package)
    return package


def _read_schema(root: Traversable, name: str) -> RegisterSchema:
    """Read and validate one bundled file. Raises SchemaValidationError naming it."""
    try:
        text = (root / f"{name}{_SUFFIX}").read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise SchemaValidationError(f"bundled schema '{name}' could not be read: {type(exc).__name__}") from exc
    result = validate_schema_yaml(text)
    if result.schema_ is None:
        detail = "; ".join(f"{e.path}: {e.message}" for e in result.errors) or "invalid"
        raise SchemaValidationError(f"bundled schema '{name}' is invalid: {detail}")
    return result.schema_


def _discover(root: Traversable, expected: Sequence[str]) -> list[str]:
    names = list(expected)
    try:
        for child in sorted(root.iterdir(), key=lambda c: c.name):
            if child.name.endswith(_SUFFIX):
                stem = child.name[: -len(_SUFFIX)]
                if stem not in names:
                    names.append(stem)
    except (OSError, ValueError, FileNotFoundError, ModuleNotFoundError):
        pass
    return names


def list_bundled_schemas(
    package: str | Traversable = BUNDLED_PACKAGE,
    expected: Sequence[str] = EXPECTED_NAMES,
) -> BundledList:
    """List valid bundled schemas; report missing or invalid ones by name in ``errors``."""
    try:
        root = _root(package)
    except (ModuleNotFoundError, TypeError, ValueError) as exc:
        return BundledList(
            items=[],
            errors=[f"bundled schema '{n}' is missing: {type(exc).__name__}" for n in expected],
        )
    out = BundledList()
    for name in _discover(root, expected):
        try:
            schema = _read_schema(root, name)
        except SchemaValidationError as exc:
            out.errors.append(str(exc))
            continue
        except Exception as exc:  # never let one file hide the others
            out.errors.append(f"bundled schema '{name}' failed: {type(exc).__name__}")
            continue
        out.items.append(BundledInfo(name=name, description=schema.description or ""))
    return out


def load_bundled_schema(
    name: str,
    package: str | Traversable = BUNDLED_PACKAGE,
    expected: Sequence[str] = EXPECTED_NAMES,
) -> RegisterSchema:
    """Load one bundled schema by name ("khata" or "khata.yaml")."""
    stem = name.strip()
    if stem.endswith(_SUFFIX):
        stem = stem[: -len(_SUFFIX)]
    try:
        root = _root(package)
        available = _discover(root, expected)
    except (ModuleNotFoundError, TypeError, ValueError):
        root, available = None, list(expected)
    if root is None or stem not in available or "/" in stem or "\\" in stem:
        raise SchemaValidationError(
            f"unknown bundled schema '{name}'. Available: {', '.join(available)}"
        )
    return _read_schema(root, stem)
