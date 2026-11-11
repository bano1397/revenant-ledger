"""Create a stored Page image plus a confirmed Page_Row for proof tests."""
from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass

from PIL import Image
from sqlalchemy.orm import Session

from app.models.page import Page
from app.models.page_row import PageRow
from app.services.image_store import ImageStore, image_key
from tests.helpers.builders import jpeg_bytes, png_bytes

SUPPORTED_FORMATS = ("png", "jpeg", "webp")


@dataclass(frozen=True)
class PageWithRow:
    page_id: str
    row_id: str
    line_number: int
    image_key: str
    source: str  # "page:<page_id>:row<line_number>"


def _webp_bytes(width: int = 64, height: int = 48) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), (200, 120, 40)).save(buffer, format="WEBP")
    return buffer.getvalue()


def image_bytes(fmt: str) -> bytes:
    if fmt == "png":
        return png_bytes(200, 120)
    if fmt == "jpeg":
        return jpeg_bytes(200, 120)
    if fmt == "webp":
        return _webp_bytes(200, 120)
    raise ValueError(f"unsupported image format: {fmt!r}")


def make_page_with_row(
    session: Session,
    store: ImageStore,
    fmt: str = "png",
    line_number: int = 1,
    store_image: bool = True,
) -> PageWithRow:
    """Store an image in ``store`` and add a Page and a confirmed Page_Row."""
    data = image_bytes(fmt)
    page = Page(
        status="reviewed",
        image_key="pending",
        image_format=fmt,
        image_sha256=hashlib.sha256(data).hexdigest(),
    )
    session.add(page)
    session.flush()
    key = image_key(page.id, fmt)
    page.image_key = key
    if store_image:
        store.save(key, data)
    row = PageRow(
        page_id=page.id,
        line_number=line_number,
        status="confirmed",
        date_confidence="high", date_unclear=False,
        customer_confidence="high", customer_unclear=False,
        item_confidence="high", item_unclear=False,
        amount_paisa_confidence="high", amount_paisa_unclear=False,
        type_confidence="high", type_unclear=False,
        bbox_x_min=0.1, bbox_y_min=0.2, bbox_x_max=0.9, bbox_y_max=0.4,
    )
    session.add(row)
    session.commit()
    return PageWithRow(
        page_id=page.id,
        row_id=row.id,
        line_number=line_number,
        image_key=key,
        source=f"page:{page.id}:row{line_number}",
    )
