"""CORS on the proof endpoint (task 5.6, Req 4.16, 11.22)."""
from __future__ import annotations

import pytest

from tests.helpers.pages import make_page_with_row
from tests.test_proof_endpoint import PNG_SIGNATURE, _make_reminder

ALLOWED = "http://localhost:3000"


@pytest.mark.parametrize("suffix", ["", "?download=true"])
def test_proof_readable_from_allowed_origin(reminder_client, suffix):
    c = reminder_client
    page = make_page_with_row(c.db, c.store, "png")
    _, _, reminder = _make_reminder(c.db, page.source)

    r = c.get(f"/reminders/{reminder.id}/proof{suffix}", headers={"Origin": ALLOWED})

    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == ALLOWED
    exposed = r.headers["access-control-expose-headers"]
    assert "Content-Disposition" in exposed
    assert "Content-Type" in exposed
    # Body is raw PNG bytes, so a browser can read it as a Blob.
    assert r.content.startswith(PNG_SIGNATURE)


def test_proof_disallowed_origin_gets_no_allow_header(reminder_client):
    c = reminder_client
    page = make_page_with_row(c.db, c.store, "png")
    _, _, reminder = _make_reminder(c.db, page.source)

    r = c.get(
        f"/reminders/{reminder.id}/proof", headers={"Origin": "https://evil.example"}
    )

    assert "access-control-allow-origin" not in r.headers
