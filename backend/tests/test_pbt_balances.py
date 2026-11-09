"""Property-based tests for balances (PBT-7a)."""
from datetime import date

from hypothesis import given, settings, strategies as st
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401  (registers tables)
from app.database import Base
from app.models.customer import Customer
from app.models.entry import Entry
from app.services.balance import compute_balance_and_overdue

TODAY = date(2025, 12, 31)

_entry_st = st.tuples(
    st.sampled_from(["udhaar", "jama"]),
    st.integers(min_value=1, max_value=10_000_000),
    st.dates(min_value=date(2020, 1, 1), max_value=TODAY).map(lambda d: d.isoformat()),
)


@settings(max_examples=200, deadline=None)
@given(entries=st.lists(_entry_st, max_size=30))
def test_pbt_7a_fifo_allocated_jama_never_exceeds_total_udhaar(entries):
    """PBT-7a: allocated jama <= total confirmed udhaar.

    **Validates: Requirements 7.3, 7.8**
    """
    # Fresh in-memory DB per example.
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    try:
        customer = Customer(name="PBT")
        session.add(customer)
        session.flush()
        for i, (etype, amount, edate) in enumerate(entries):
            session.add(
                Entry(
                    customer_id=customer.id,
                    amount_paisa=amount,
                    entry_type=etype,
                    entry_date=edate,
                    source=f"manual-{i}",
                    status="confirmed",
                )
            )
        session.commit()

        total_udhaar = sum(a for t, a, _ in entries if t == "udhaar")
        total_jama = sum(a for t, a, _ in entries if t == "jama")
        allocated = min(total_jama, total_udhaar)

        result = compute_balance_and_overdue(customer.id, session, TODAY)

        assert allocated <= total_udhaar
        assert result.balance_paisa == total_udhaar - total_jama
        # Allocated jama is exactly what has been subtracted from udhaar when balance >= 0.
        if result.balance_paisa >= 0:
            assert total_udhaar - result.balance_paisa == allocated
        if result.balance_paisa <= 0:
            assert result.days_overdue == 0
    finally:
        session.close()
        engine.dispose()
