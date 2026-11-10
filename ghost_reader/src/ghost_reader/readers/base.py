"""Raw reader output models and the PageReader protocol.

These models are deliberately loose: box, status and confidence are ``Any`` so
junk from a model (NaN, wrong shapes, bad strings) survives construction and is
repaired or discarded per row later, instead of failing the whole page.
"""
from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict

from ghost_reader.schema import RegisterSchema


class RawCell(BaseModel):
    """One cell as the reader saw it: text and a self-reported confidence."""

    model_config = ConfigDict(extra="ignore")

    text: str | None = None
    confidence: Any = None  # validated later; may be missing or junk


class RawRow(BaseModel):
    """One raw row keyed by column name."""

    model_config = ConfigDict(extra="ignore")

    cells: dict[str, RawCell]
    box_2d: Any = None  # Gemini native [y_min, x_min, y_max, x_max], 0-1000; may be junk
    bbox: Any = None  # optional already-0..1 box; may be junk
    status: Any = None  # ignored and discarded by the pipeline


class RawPage(BaseModel):
    """Everything a reader returns for one page."""

    model_config = ConfigDict(extra="ignore")

    rows: list[RawRow]
    written_total: RawCell | None = None


@runtime_checkable
class PageReader(Protocol):
    """Anything that can turn image bytes plus a schema into a RawPage."""

    def read(self, image: bytes, schema: RegisterSchema) -> RawPage: ...
