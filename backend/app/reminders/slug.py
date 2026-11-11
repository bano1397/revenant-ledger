"""Customer_Slug, Proof_Filename and Content-Disposition helpers."""

from __future__ import annotations

import re
import unicodedata
from typing import Literal
from urllib.parse import quote


def _slug(text: str) -> str:
    ascii_text = (
        unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii").lower()
    )
    s = re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")
    return s[:40].strip("-")


def customer_slug(name: str, customer_id: str) -> str:
    return _slug(name) or _slug(customer_id) or "customer"


def proof_filename(name: str, customer_id: str) -> str:
    return f"reminder-{customer_slug(name, customer_id)}-proof.png"


def content_disposition(disposition: Literal["inline", "attachment"], filename: str) -> str:
    if disposition == "inline":
        return f'inline; filename="{filename}"'
    return (
        f'attachment; filename="{filename}"; '
        f"filename*=UTF-8''{quote(filename, safe='')}"
    )
