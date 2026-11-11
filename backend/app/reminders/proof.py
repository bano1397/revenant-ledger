"""Proof resolution and PNG rendering for reminders.

The proof is the Crop of the Page_Row named by the Oldest_Unpaid_Entry's
source string (``page:<page_id>:row<line_number>``).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.page import Page
from app.models.page_row import PageRow
from app.services.cropping import render_crop
from app.services.image_store import ImageStore

_SOURCE = re.compile(r"^page:(?P<page_id>[^:\s]+):row(?P<line>[1-9][0-9]*)$")
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def parse_page_source(source: str) -> tuple[str, int] | None:
    """Return ``(page_id, line_number)`` or ``None`` for any other source."""
    if not isinstance(source, str):
        return None
    m = _SOURCE.fullmatch(source)
    if m is None:
        return None
    return m["page_id"], int(m["line"])


@dataclass(frozen=True)
class ProofRef:
    page: Page
    row: PageRow


def resolve_proof(db: Session, store: ImageStore, source: str) -> ProofRef | None:
    """Return the proof reference, or ``None`` when no proof is available.

    Requires the page-form source, an existing Page_Row and Page, and the
    image present in the store.
    """
    parsed = parse_page_source(source)
    if parsed is None:
        return None
    page_id, line = parsed
    page = db.get(Page, page_id)
    if page is None:
        return None
    row = db.scalars(
        select(PageRow).where(PageRow.page_id == page_id, PageRow.line_number == line)
    ).first()
    if row is None:
        return None
    if not store.exists(page.image_key):
        return None
    return ProofRef(page=page, row=row)


def render_proof_png(store: ImageStore, ref: ProofRef) -> bytes:
    """Render the proof Crop as PNG bytes.

    May raise ``ImageNotFoundError``, ``UnidentifiedImageError`` or ``OSError``;
    callers treat these as "proof not available".
    """
    data = store.load(ref.page.image_key)
    bbox = (ref.row.bbox_x_min, ref.row.bbox_y_min, ref.row.bbox_x_max, ref.row.bbox_y_max)
    png = render_crop(data, bbox).png
    assert png.startswith(_PNG_SIGNATURE)
    return png
