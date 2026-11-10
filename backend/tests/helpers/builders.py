"""Image, page and settings builders."""
from __future__ import annotations

import io
import random
from decimal import Decimal
from pathlib import Path
from typing import Any

from PIL import Image

from app.config import Settings
from ghost_reader.readers.base import RawCell, RawPage, RawRow

from tests.helpers.fakes import PRIMARY_TEST_MODEL

__all__ = [
    "PRIMARY_TEST_MODEL",
    "jpeg_bytes",
    "make_settings",
    "png_bytes",
    "raw_page",
    "raw_row",
    "rupees_to_paisa",
]

_EXIF_ORIENTATION_TAG = 0x0112


def _noisy_image(width: int, height: int, seed: int) -> Image.Image:
    """Solid colour plus a few seeded pixels so distinct seeds give distinct bytes."""
    rng = random.Random(seed)
    colour = tuple(rng.randrange(256) for _ in range(3))
    image = Image.new("RGB", (width, height), colour)
    for _ in range(min(16, width * height)):
        x, y = rng.randrange(width), rng.randrange(height)
        image.putpixel((x, y), tuple(rng.randrange(256) for _ in range(3)))
    return image


def png_bytes(width: int = 64, height: int = 48, seed: int = 0) -> bytes:
    buffer = io.BytesIO()
    _noisy_image(width, height, seed).save(buffer, format="PNG")
    return buffer.getvalue()


def jpeg_bytes(
    width: int = 64, height: int = 48, orientation: int = 1, seed: int = 0
) -> bytes:
    """JPEG with the given EXIF orientation (1..8)."""
    exif = Image.Exif()
    exif[_EXIF_ORIENTATION_TAG] = orientation
    buffer = io.BytesIO()
    _noisy_image(width, height, seed).save(buffer, format="JPEG", exif=exif)
    return buffer.getvalue()


def rupees_to_paisa(amount_text: str) -> int:
    """Convert rupee text such as ``"1,250"`` or ``"99.50"`` to integer paisa."""
    return int(Decimal(amount_text.replace(",", "").strip()) * 100)


def _cell(text: str | None, confidence: str | None) -> RawCell:
    return RawCell(text=text, confidence=confidence)


def raw_row(
    date: str | None = "2024-11-05",
    customer: str | None = "Ali",
    item: str | None = "Sugar",
    amount_text: str | None = "100",
    type: str | None = "udhaar",
    box_2d: Any = None,
    confidence: str | None = "high",
) -> RawRow:
    cells = {
        "date": _cell(date, confidence),
        "customer": _cell(customer, confidence),
        "item": _cell(item, confidence),
        "amount": _cell(amount_text, confidence),
        "type": _cell(type, confidence),
    }
    return RawRow(cells=cells, box_2d=box_2d)


def raw_page(
    rows: list[RawRow] | None = None, written_total: str | None = None
) -> RawPage:
    total = _cell(written_total, "high") if written_total is not None else None
    return RawPage(rows=list(rows or []), written_total=total)


def make_settings(tmp_path: Path, **overrides: Any) -> Settings:
    """Frozen Settings with directories under ``tmp_path`` and default retry values."""
    values: dict[str, Any] = {
        "page_image_dir": tmp_path / "page_images",
        "corrections_dir": tmp_path / "corrections",
        "fallback_model": "fallback-test-model",
        "busy_retries": 2,
        "busy_backoff_seconds": (2.0, 6.0),
        "reader_timeout_seconds": 60.0,
        "recover_on_startup": False,
    }
    values.update(overrides)
    return Settings(**values)
