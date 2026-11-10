"""Ghost Reader: turns photos of handwritten ledger pages into structured entries."""

from ghost_reader.bundled import list_bundled_schemas, load_bundled_schema
from ghost_reader.decisions import CellInput, decide
from ghost_reader.dates import parse_date_text
from ghost_reader.digits import normalise_digits
from ghost_reader.errors import ConfigError, ImageError, ReadError
from ghost_reader.images import prepare_image
from ghost_reader.models import ArithmeticFlag, BBox, Cell, ProposedRow, ReadResult
from ghost_reader.pipeline import read_page
from ghost_reader.readers.base import PageReader, RawCell, RawPage, RawRow
from ghost_reader.readers.fake import FakeReader
from ghost_reader.schema import RegisterSchema, validate_schema_yaml

__all__ = [
    "GeminiReader",
    "ArithmeticFlag",
    "BBox",
    "Cell",
    "CellInput",
    "ConfigError",
    "FakeReader",
    "ImageError",
    "PageReader",
    "ProposedRow",
    "RawCell",
    "RawPage",
    "RawRow",
    "ReadError",
    "ReadResult",
    "RegisterSchema",
    "decide",
    "list_bundled_schemas",
    "load_bundled_schema",
    "normalise_digits",
    "parse_date_text",
    "prepare_image",
    "read_page",
    "validate_schema_yaml",
]


def __getattr__(name: str):  # lazy: keep google.genai out of import time
    if name == "GeminiReader":
        from ghost_reader.readers.gemini import GeminiReader

        return GeminiReader
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
