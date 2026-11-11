"""Property test for the oldest unpaid entry and proof presence.

# Feature: reminders-and-voice, Property 7: Oldest unpaid entry and proof presence match the ledger
# PBT-RV-7

**Validates: Requirements 2.6, 4.1, 4.2, 4.3, 11.11**
"""
from __future__ import annotations

from datetime import date

from hypothesis import assume, given, strategies as st

from app.models.customer import Customer
from app.models.entry import Entry
from app.reminders.reminder_service import draft
from app.services.balance import compute_balance_and_overdue
from app.services.image_store import LocalImageStore
from tests.helpers import make_env, make_settings
from tests.helpers.pages import make_page_with_row

TODAY = date(2026, 6, 15)

# Source kinds; the first one resolves to a real Proof_Crop.
SOURCE_KINDS = (
    "page_ok",
    "manual",
    "malformed",
    "photo_form",
    "row_missing",
    "page_missing",
    "image_missing",
)


@st.composite
def _entries(draw):
    """1 to 12 confirmed entries: (type, amount, ISO date, source kind)."""
    n = draw(st.integers(min_value=1, max_value=12))
    items = []
    for i in range(n):
        # The first entry is always Udhaar so a debt can exist.
        kind = "udhaar" if i == 0 else draw(st.sampled_from(("udhaar", "jama")))
        amount = (
            draw(st.integers(1_000, 100_000))
            if kind == "udhaar"
            else draw(st.integers(1, 5_000))
        )
        day = draw(st.dates(min_value=date(2026, 1, 1), max_value=date(2026, 6, 15)))
        source = draw(st.sampled_from(SOURCE_KINDS))
        items.append((kind, amount, day.isoformat(), source))
    return items


@given(_entries())
def test_oldest_unpaid_and_proof_presence_match_ledger(tmp_path_factory, items) -> None:
    base = tmp_path_factory.mktemp("rv07")
    cfg = make_settings(base)
    store = LocalImageStore(cfg.page_image_dir)

    with make_env() as env:
        db = env.session
        ok_page = make_page_with_row(db, store, "png", line_number=1)
        no_image = make_page_with_row(db, store, "png", line_number=1, store_image=False)
        sources = {
            "page_ok": ok_page.source,
            "manual": "manual",
            "malformed": "page:x",
            "photo_form": "photo:page3:row7",
            "row_missing": f"page:{ok_page.page_id}:row99",
            "page_missing": "page:no-such-page:row1",
            "image_missing": no_image.source,
        }

        customer = Customer(name="Ahmed Ali")
        db.add(customer)
        db.flush()
        by_source: dict[str, str] = {}
        seen: set[tuple] = set()
        for kind, amount, day, source_kind in items:
            # The entries table forbids exact duplicates; skip them.
            key = (kind, amount, day, source_kind)
            if key in seen:
                continue
            seen.add(key)
            db.add(
                Entry(
                    customer_id=customer.id,
                    amount_paisa=amount,
                    entry_type=kind,
                    entry_date=day,
                    status="confirmed",
                    deleted=False,
                    source=sources[source_kind],
                )
            )
            by_source[sources[source_kind]] = source_kind
        db.commit()

        ledger = compute_balance_and_overdue(customer.id, db, TODAY)
        assume(ledger.balance_paisa > 0)

        reminder = draft(
            db,
            store,
            TODAY,
            {"customer_id": customer.id, "language": "roman_urdu"},
        )

        # The chosen Oldest_Unpaid_Entry has the ledger's oldest_unpaid_date.
        chosen = db.get(Entry, reminder.oldest_unpaid_entry_id)
        assert chosen is not None
        assert chosen.entry_type == "udhaar"
        assert chosen.entry_date == ledger.oldest_unpaid_date
        assert reminder.oldest_unpaid_date == ledger.oldest_unpaid_date
        assert reminder.proof_source == chosen.source

        # Proof is present exactly when the chosen source resolves to a real crop.
        expect_proof = by_source[chosen.source] == "page_ok"
        assert reminder.proof_available is expect_proof
        assert (reminder.proof_filename is not None) is expect_proof
