"""PBT-7b: FIFO balance/overdue result is independent of insertion order.

**Validates: Requirements 7.3, 7.9**
"""
from datetime import date, timedelta

from hypothesis import given, settings, strategies as st
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401  (registers all tables on Base.metadata)
from app.database import Base
from app.models.customer import Customer
from app.models.entry import Entry
from app.services.balance import compute_balance_and_overdue

CUSTOMER_ID = "cust-1"
TODAY = date(2025, 12, 31)

_dates = st.dates(min_value=date(2024, 1, 1), max_value=date(2025, 12, 31))
_entry = st.fixed_dictionaries(
    {
        "entry_type": st.sampled_from(["udhaar", "jama"]),
        "amount_paisa": st.integers(min_value=1, max_value=10_000_000),
        "entry_date": _dates.map(lambda d: d.isoformat()),
        "notes": st.one_of(st.none(), st.text(max_size=10)),
        "photo": st.booleans(),
    }
)


def _populate(rows: list[dict]) -> tuple:
    """Fresh in-memory engine + session holding the rows in the given order."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    session.add(Customer(id=CUSTOMER_ID, name="Ali"))
    session.commit()
    for r in rows:
        session.add(
            Entry(
                customer_id=CUSTOMER_ID,
                amount_paisa=r["amount_paisa"],
                entry_type=r["entry_type"],
                entry_date=r["entry_date"],
                source=r["source"],
                status="confirmed",
                notes=r["notes"],
                deleted=False,
            )
        )
        session.commit()  # commit per row so insertion order is real
    return engine, session


def _result(rows: list[dict]):
    engine, session = _populate(rows)
    try:
        return compute_balance_and_overdue(CUSTOMER_ID, session, TODAY)
    finally:
        session.close()
        engine.dispose()


@settings(max_examples=200, deadline=None)
@given(data=st.data(), raw=st.lists(_entry, min_size=0, max_size=15))
def test_fifo_result_is_insertion_order_independent(data, raw):
    # Unique source per photo entry avoids the confirmed-photo unique index.
    rows = [
        {**r, "source": f"page:p{i}:row{i}" if r["photo"] else "manual"}
        for i, r in enumerate(raw)
    ]
    shuffled = data.draw(st.permutations(rows))

    a = _result(rows)
    b = _result(list(shuffled))

    assert a.oldest_unpaid_date == b.oldest_unpaid_date
    assert a.balance_paisa == b.balance_paisa
    assert a.days_overdue == b.days_overdue
    assert a.is_advance == b.is_advance
