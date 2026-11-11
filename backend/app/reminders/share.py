"""Share_Link and Share_Object for approved reminders.

The backend never sends anything. It only builds a ``wa.me`` link with the
approved text prefilled, and the Share_Object the client uses for the Web
Share API (``navigator.share({text, files})``) or the ``wa.me`` fallback.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Literal, Protocol
from urllib.parse import quote

PROOF_CONTENT_TYPE: Literal["image/png"] = "image/png"


class _ReminderLike(Protocol):
    id: str
    status: str
    message_text: str
    share_link: str | None
    proof_filename: str | None


@dataclass(frozen=True)
class ShareObject:
    """The ``share`` object of a Reminder response (Req 5.20 to 5.22)."""

    share_link: str | None
    share_text: str | None
    proof_url: str | None
    proof_filename: str | None
    proof_content_type: Literal["image/png"] | None

    def as_dict(self) -> dict[str, str | None]:
        return asdict(self)


def build_share_link(text: str, phone: str | None) -> str:
    """Return ``https://wa.me/<phone>?text=<encoded>`` (no phone: ``wa.me/?text=``).

    ``text`` is UTF-8 encoded and percent-encoded per RFC 3986 with no safe
    characters, so ``&``, ``=``, ``#``, ``+``, ``%``, ``/`` and line breaks are
    all escaped and decoding returns the exact text. ``phone`` must already be
    a Normalised_Phone (digits only).
    """
    path = phone if phone else ""
    return f"https://wa.me/{path}?text={quote(text, safe='')}"


def proof_url_for(reminder_id: str) -> str:
    return f"/reminders/{reminder_id}/proof"


def build_share_object(reminder: _ReminderLike) -> ShareObject:
    """Build the Share_Object; link and text exist only for approved Reminders."""
    approved = reminder.status == "approved"
    has_proof = reminder.proof_filename is not None
    return ShareObject(
        share_link=reminder.share_link if approved else None,
        share_text=reminder.message_text if approved else None,
        proof_url=proof_url_for(reminder.id) if has_proof else None,
        proof_filename=reminder.proof_filename if has_proof else None,
        proof_content_type=PROOF_CONTENT_TYPE if has_proof else None,
    )


__all__ = [
    "PROOF_CONTENT_TYPE",
    "ShareObject",
    "build_share_link",
    "build_share_object",
    "proof_url_for",
]
