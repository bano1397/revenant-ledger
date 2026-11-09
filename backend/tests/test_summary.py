"""Unit tests for GET /summary (monthly summary). Req 8."""
import pytest

from app.models.customer import Customer
from app.models.entry import Entry


def _customer(db, name="Ali", deleted=False) -> str:
    c = Customer(name=name, deleted=deleted)
    db.add(c)
    db.commit()
    return c.id


def _add(db, cid, entry_type, amount, entry_date, *, status="confirmed", deleted=False):
    e = Entry(
        customer_id=cid, entry_type=entry_type, amount_paisa=amount,
        entry_date=entry_date, status=status, deleted=deleted, source="manual",
    )
    db.add(e)
    db.commit()
    return e


def _get(client, year, month, customer_id=None):
    params = {"year": year, "month": month}
    if customer_id is not None:
        params["customer_id"] = customer_id
    return client.get("/summary", params=params)


def test_four_fields_for_month_with_known_entries(client, db):
    cid = _customer(db)
    _add(db, cid, "udhaar", 1000, "2025-11-05")
    _add(db, cid, "udhaar", 500, "2025-11-20")
    _add(db, cid, "jama", 400, "2025-11-25")
    resp = _get(client, 2025, 11)
    assert resp.status_code == 200
    body = resp.json()
    assert body["year"] == 2025
    assert body["month"] == 11
    assert body["udhaar_total_paisa"] == 1500
    assert body["jama_total_paisa"] == 400
    assert body["net_change_paisa"] == 1100
    assert body["total_outstanding_paisa"] == 1100


def test_month_without_entries_is_all_zeros(client, db):
    _customer(db)
    body = _get(client, 2025, 3).json()
    assert body["udhaar_total_paisa"] == 0
    assert body["jama_total_paisa"] == 0
    assert body["net_change_paisa"] == 0
    assert body["total_outstanding_paisa"] == 0


def test_total_outstanding_includes_earlier_months_but_not_later(client, db):
    cid = _customer(db)
    _add(db, cid, "udhaar", 2000, "2025-09-10")
    _add(db, cid, "jama", 500, "2025-10-10")
    _add(db, cid, "udhaar", 300, "2025-11-10")
    _add(db, cid, "udhaar", 9999, "2025-12-01")  # after month end
    body = _get(client, 2025, 11).json()
    assert body["udhaar_total_paisa"] == 300
    assert body["jama_total_paisa"] == 0
    assert body["net_change_paisa"] == 300
    assert body["total_outstanding_paisa"] == 1800


def test_empty_month_still_reports_cumulative_outstanding(client, db):
    cid = _customer(db)
    _add(db, cid, "udhaar", 700, "2025-01-15")
    body = _get(client, 2025, 6).json()
    assert body["net_change_paisa"] == 0
    assert body["total_outstanding_paisa"] == 700


def test_negative_net_change_when_jama_exceeds_udhaar(client, db):
    cid = _customer(db)
    _add(db, cid, "udhaar", 100, "2025-11-02")
    _add(db, cid, "jama", 600, "2025-11-03")
    body = _get(client, 2025, 11).json()
    assert body["net_change_paisa"] == -500
    assert body["total_outstanding_paisa"] == -500


def test_proposed_and_soft_deleted_entries_excluded(client, db):
    cid = _customer(db)
    _add(db, cid, "udhaar", 1000, "2025-11-05")
    _add(db, cid, "udhaar", 777, "2025-11-06", status="proposed")
    _add(db, cid, "jama", 555, "2025-11-07", status="proposed")
    _add(db, cid, "udhaar", 333, "2025-11-08", deleted=True)
    _add(db, cid, "jama", 222, "2025-11-09", deleted=True)
    _add(db, cid, "udhaar", 111, "2025-10-09", status="proposed")
    body = _get(client, 2025, 11).json()
    assert body["udhaar_total_paisa"] == 1000
    assert body["jama_total_paisa"] == 0
    assert body["net_change_paisa"] == 1000
    assert body["total_outstanding_paisa"] == 1000


def test_aggregates_across_customers_without_customer_id(client, db):
    a = _customer(db, "Ali")
    b = _customer(db, "Bilal")
    _add(db, a, "udhaar", 1000, "2025-11-05")
    _add(db, b, "udhaar", 400, "2025-11-06")
    _add(db, b, "jama", 100, "2025-11-07")
    body = _get(client, 2025, 11).json()
    assert body["customer_id"] is None
    assert body["udhaar_total_paisa"] == 1400
    assert body["jama_total_paisa"] == 100
    assert body["total_outstanding_paisa"] == 1300


def test_customer_id_filters_to_one_customer(client, db):
    a = _customer(db, "Ali")
    b = _customer(db, "Bilal")
    _add(db, a, "udhaar", 1000, "2025-10-05")
    _add(db, a, "udhaar", 200, "2025-11-05")
    _add(db, a, "jama", 50, "2025-11-06")
    _add(db, b, "udhaar", 9000, "2025-11-06")
    body = _get(client, 2025, 11, a).json()
    assert body["customer_id"] == a
    assert body["udhaar_total_paisa"] == 200
    assert body["jama_total_paisa"] == 50
    assert body["net_change_paisa"] == 150
    assert body["total_outstanding_paisa"] == 1150


def test_december_rollover_boundary(client, db):
    cid = _customer(db)
    _add(db, cid, "udhaar", 100, "2025-12-01")
    _add(db, cid, "udhaar", 200, "2025-12-31")
    _add(db, cid, "udhaar", 5000, "2026-01-01")  # next year, excluded
    _add(db, cid, "udhaar", 7000, "2025-11-30")  # previous month
    dec = _get(client, 2025, 12).json()
    assert dec["udhaar_total_paisa"] == 300
    assert dec["total_outstanding_paisa"] == 7300
    jan = _get(client, 2026, 1).json()
    assert jan["udhaar_total_paisa"] == 5000
    assert jan["total_outstanding_paisa"] == 12300


def test_first_and_last_day_of_month_included(client, db):
    cid = _customer(db)
    _add(db, cid, "udhaar", 10, "2025-02-01")
    _add(db, cid, "jama", 3, "2025-02-28")
    _add(db, cid, "udhaar", 1000, "2025-01-31")
    _add(db, cid, "udhaar", 2000, "2025-03-01")
    body = _get(client, 2025, 2).json()
    assert body["udhaar_total_paisa"] == 10
    assert body["jama_total_paisa"] == 3
    assert body["total_outstanding_paisa"] == 1007


@pytest.mark.parametrize(
    "params",
    [
        {},
        {"year": 2025},
        {"month": 11},
        {"year": 2025, "month": "abc"},
        {"year": "abc", "month": 11},
        {"year": 2025, "month": "1.5"},
        {"year": 2025, "month": 0},
        {"year": 2025, "month": 13},
        {"year": 2025, "month": -1},
        {"year": 0, "month": 5},
    ],
)
def test_invalid_month_format_422(client, params):
    resp = client.get("/summary", params=params)
    assert resp.status_code == 422
    assert "INVALID_MONTH_FORMAT" in resp.text


def test_unknown_customer_404(client):
    resp = _get(client, 2025, 11, "does-not-exist")
    assert resp.status_code == 404
    assert "CUSTOMER_NOT_FOUND" in resp.text


def test_soft_deleted_customer_404(client, db):
    cid = _customer(db, "Gone", deleted=True)
    resp = _get(client, 2025, 11, cid)
    assert resp.status_code == 404
    assert "CUSTOMER_NOT_FOUND" in resp.text


def test_values_are_json_integers(client, db):
    cid = _customer(db)
    _add(db, cid, "udhaar", 12345, "2025-11-05")
    _add(db, cid, "jama", 45, "2025-11-06")
    body = _get(client, 2025, 11).json()
    for key in (
        "udhaar_total_paisa", "jama_total_paisa",
        "net_change_paisa", "total_outstanding_paisa",
    ):
        assert type(body[key]) is int
    # Empty month zeros are integers too.
    empty = _get(client, 2024, 1).json()
    for key in ("udhaar_total_paisa", "jama_total_paisa",
                "net_change_paisa", "total_outstanding_paisa"):
        assert type(empty[key]) is int
