"""End-to-end flow: upload, match, edit, corrections, confirm, balances, import, audit report.

Covers Requirements 1.1, 3.6, 3.17, 3.27, 3.33, 4.9, 4.16, 4.17, 5.1, 6.2, 7.1, 7.6, 9.3.
"""
import json

from ghost_reader import RawCell, RawRow
from sqlalchemy import select

from app.models.audit import AuditRecord
from app.models.entry import Entry
from tests.helpers import PRIMARY_TEST_MODEL, png_bytes, raw_page, raw_row

BOX = [100, 100, 300, 500]


def _script(app_client, *pages):
    app_client.factory._remaining.setdefault(PRIMARY_TEST_MODEL, []).extend(pages)


def _customer(app_client, name):
    resp = app_client.post("/customers", json={"name": name})
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _medium_date_row():
    """Unclear amount and a medium-confidence date on an otherwise clear row."""
    base = raw_row(date="2024-11-06", amount_text=None, box_2d=BOX)
    cells = {**base.cells, "date": RawCell(text="2024-11-06", confidence="medium")}
    return RawRow(cells=cells, box_2d=BOX)


def _audit(app_client, action):
    app_client.db.expire_all()
    return app_client.db.scalars(
        select(AuditRecord).where(AuditRecord.action_type == action)
    ).all()


def _balance(app_client, cid):
    resp = app_client.get(f"/balances/{cid}")
    assert resp.status_code == 200, resp.text
    return resp.json()["balance_paisa"]


def test_upload_review_confirm_import_and_audit_report(app_client):
    ali = _customer(app_client, "Ali")
    zainab = _customer(app_client, "Zainab Bibi")

    # --- upload -------------------------------------------------------------
    _script(
        app_client,
        raw_page(
            [
                raw_row(amount_text="100", box_2d=BOX),  # 0: Ali, clear
                _medium_date_row(),  # 1: Ali, unclear amount, medium date
                raw_row(customer="Zeenat B", amount_text="300", box_2d=BOX),  # 2
                raw_row(customer="Kareem", amount_text="50", type="jama", box_2d=BOX),  # 3
                raw_row(customer="Stranger", amount_text="700", box_2d=BOX),  # 4
            ]
        ),
    )
    files = {"file": ("p.png", png_bytes(400, 300, seed=9001), "image/png")}
    resp = app_client.post("/pages", files=files, data={"year": "2024"})
    assert resp.status_code == 201, resp.text
    page = resp.json()
    pid = page["page_id"]
    assert page["status"] == "ready_for_review"
    assert len(page["rows"]) == 5

    # --- list rows ----------------------------------------------------------
    listed = app_client.get(f"/pages/{pid}/rows").json()
    rows = listed["items"]
    ids = [r["row_id"] for r in rows]
    assert [r["line_number"] for r in rows] == [1, 2, 3, 4, 5]
    assert rows[0]["customer_link"] == {
        "customer_id": ali, "customer_name": "Ali", "link_status": "auto_exact",
    }
    assert rows[1]["fields"]["amount_paisa"]["unclear"] is True
    assert rows[1]["eligible_for_confirm_all"] is False
    assert rows[2]["customer_link"]["link_status"] == "unresolved"

    # --- match and link customers ------------------------------------------
    base = f"/pages/{pid}/rows"
    linked = app_client.post(
        f"{base}/{ids[2]}/customer",
        json={"action": "link", "customer_id": zainab, "save_alias": True},
    )
    assert linked.status_code == 200, linked.text
    assert linked.json()["alias_saved"] is True
    assert [a["alias"] for a in app_client.get(f"/customers/{zainab}/aliases").json()] == [
        "Zeenat B"
    ]

    created = app_client.post(f"{base}/{ids[3]}/customer", json={"action": "create_new"})
    assert created.status_code == 201, created.text
    kareem = created.json()["customer_id"]
    assert created.json()["customer_created"] is True

    # --- edit the unclear and medium fields ---------------------------------
    amount = app_client.patch(f"{base}/{ids[1]}", json={"amount_paisa": 25000})
    assert amount.status_code == 200, amount.text
    assert amount.json()["notices"] == []
    assert amount.json()["fields"]["amount_paisa"]["current"] == 25000
    date = app_client.patch(f"{base}/{ids[1]}", json={"date": "2024-11-07"})
    assert date.status_code == 200, date.text
    assert date.json()["fields"]["date"]["current"] == "2024-11-07"

    # --- correction JSON and PNG files --------------------------------------
    root = app_client.settings.corrections_dir
    files_on_disk = sorted(root.iterdir())
    assert len([p for p in files_on_disk if p.suffix == ".json"]) == 2
    assert len([p for p in files_on_disk if p.suffix == ".png"]) == 2
    records = {
        r["field"]: r
        for r in (json.loads(p.read_text(encoding="utf-8")) for p in files_on_disk if p.suffix == ".json")
    }
    assert records["amount_paisa"]["ai_value"] is None
    assert records["amount_paisa"]["corrected_value"] == 25000
    assert records["date"]["ai_value"] == "2024-11-06"
    assert records["date"]["corrected_value"] == "2024-11-07"
    for record in records.values():
        assert (root / record["crop_file"]).read_bytes().startswith(b"\x89PNG")
        assert record["model_used"] == PRIMARY_TEST_MODEL

    # --- confirm one row, then confirm-all ----------------------------------
    one = app_client.post(f"{base}/{ids[0]}/confirm")
    assert one.status_code == 200, one.text
    assert one.json()["status"] == "confirmed"

    result = app_client.post(f"/pages/{pid}/confirm-all")
    assert result.status_code == 200, result.text
    body = result.json()
    assert body["confirmed"] == [ids[1], ids[2], ids[3]]
    assert [s["row_id"] for s in body["skipped"]] == [ids[4]]
    assert body["skipped"][0]["reason"] == "CUSTOMER_UNRESOLVED"

    # --- entries, audit records, row states, balances -----------------------
    app_client.db.expire_all()
    entries = app_client.db.scalars(select(Entry).order_by(Entry.source)).all()
    assert len(entries) == 4
    assert all(e.status == "confirmed" for e in entries)
    assert {e.source for e in entries} == {f"page:{pid}:row{n}" for n in (1, 2, 3, 4)}
    assert len(_audit(app_client, "entry.create")) == 4
    assert len(_audit(app_client, "entry.confirm")) == 4
    assert len(_audit(app_client, "page_row.confirm")) == 4
    assert len(_audit(app_client, "page_row.update")) >= 2
    assert len(_audit(app_client, "page_row.link_customer")) >= 3

    statuses = [r["status"] for r in app_client.get(f"/pages/{pid}/rows").json()["items"]]
    assert statuses == ["confirmed"] * 4 + ["proposed"]
    assert app_client.get(f"/pages/{pid}").json()["status"] == "ready_for_review"

    # Balance is the sum of confirmed rows only; the unresolved row adds nothing.
    assert _balance(app_client, ali) == 10000 + 25000
    assert _balance(app_client, zainab) == 30000
    assert _balance(app_client, kareem) == -5000

    # --- import a small batch and read its audit report ---------------------
    _script(
        app_client,
        raw_page([raw_row(customer="Hamid", date="2024-01-01", amount_text="500")], written_total="500"),
        raw_page([raw_row(customer="Hamid", date="2024-01-01", amount_text="500")]),
    )
    imp = app_client.post(
        "/imports",
        files=[
            ("files", ("a.png", png_bytes(64, 48, seed=9101), "image/png")),
            ("files", ("b.png", png_bytes(64, 48, seed=9102), "image/png")),
        ],
        data={"year": "2024"},
    )
    assert imp.status_code == 202, imp.text
    import_id = imp.json()["import_id"]
    done = app_client.get(f"/imports/{import_id}").json()
    assert done["status"] == "completed"
    page_a = done["pages"][0]["page_id"]

    regenerated = app_client.post(
        f"/imports/{import_id}/audit-reports", params={"reference_date": "2024-06-01"}
    )
    assert regenerated.status_code == 200, regenerated.text
    assert regenerated.json()["reference_date"] == "2024-06-01"

    report = app_client.get(f"/pages/{page_a}/audit-report")
    assert report.status_code == 200, report.text
    data = report.json()
    assert data["totals"]["status"] == "match"
    assert data["totals"]["computed_total_paisa"] == 50000
    assert data["suspicious_gaps"][0]["display_name"] == "Hamid"
    assert data["suspicious_gaps"][0]["outstanding_paisa"] == 100000
    assert data["suspicious_gaps"][0]["gap_days"] >= 60
    (dup,) = data["duplicate_lines"]
    assert dup["amount_paisa"] == 50000 and len(dup["occurrences"]) == 2

    # Importing confirms nothing and creates no Entry.
    app_client.db.expire_all()
    assert len(app_client.db.scalars(select(Entry)).all()) == 4
    assert _balance(app_client, ali) == 35000
