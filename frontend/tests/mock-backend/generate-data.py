"""Generator for frontend/tests/mock-backend/data/*.json (Mock_Backend data).

Run from the repository root:
    backend/.venv/bin/python frontend/tests/mock-backend/generate-data.py


Builds every value with the real Backend helpers (message catalog, reminder
message builder, query answer texts, FIFO, share link, slug) and validates each
response object with the real pydantic models before writing.
"""
import base64, json, sys
from datetime import date
from pathlib import Path

sys.path.insert(0, "backend")
from app.config import MAX_IMAGE_BYTES, MAX_IMPORT_BYTES, MAX_IMPORT_FILES, RETRY_AFTER_SECONDS
from app.services.messages import CATALOG, ErrorCode, render
from app.reminders.message_builder import build_message
from app.reminders.share import build_share_link
from app.reminders.slug import proof_filename
from app.queries import answer_text as at
from app.schemas.page_review import PageWithRows, PageRead, Paginated, PageRowRead, MatchResult
from app.schemas.customer import CustomerRead
from app.schemas.entry import EntryRead
from app.schemas.balance import BalanceRecord
from app.schemas.summary import MonthlySummary
from app.schemas.audit import AuditRecordRead
from app.schemas.reminder import CandidateRead, ReminderRead, ReminderSettingsRead
from app.schemas.query import QueryAnswer
from app.schemas.imports import ImportRead, AuditReportRead, RegenerateReportsResponse
from app.schemas.common import ErrorResponse

OUT = Path("frontend/tests/mock-backend/data")
OUT.mkdir(parents=True, exist_ok=True)
TODAY = date(2025, 11, 20)
SHOP = "Madina Kiryana Store"


def ts(d, t="09:00:00"):
    return f"{d}T{t}Z"


# ------------------------------------------------------------ customers
CUSTOMERS = [
    ("cust-ali", "Ali Raza", "2025-09-01"),
    ("cust-bilal", "Bilal Sheikh", "2025-09-02"),
    ("cust-sana", "ثنا طارق", "2025-09-03"),
    ("cust-ahmed-khan", "Ahmed Khan", "2025-09-04"),
    ("cust-ahmed-ali", "Ahmed Ali", "2025-09-05"),
    ("cust-farah", "Farah Naz", "2025-09-06"),
    ("cust-usman", "Usman Ghani", "2025-09-07"),
]
NAME = {c[0]: c[1] for c in CUSTOMERS}
customers = [
    {"id": i, "name": n, "created_at": ts(d, "08:00:00"), "deleted": False} for i, n, d in CUSTOMERS
]

# ------------------------------------------------------------ entries (confirmed history)
E = [
    ("entry-01", "cust-ali", 150000, "udhaar", "2025-09-15", "page:page-0000:row1", "aata 20 kg"),
    ("entry-02", "cust-ali", 50000, "jama", "2025-10-01", "manual", None),
    ("entry-03", "cust-bilal", 80000, "udhaar", "2025-10-20", "page:page-0000:row2", "ghee 5 kg"),
    ("entry-04", "cust-sana", 30000, "udhaar", "2025-11-01", "page:page-0000:row3", "daal"),
    ("entry-05", "cust-sana", 20000, "udhaar", "2025-11-10", "manual", "chai patti"),
    ("entry-06", "cust-farah", 10000, "udhaar", "2025-10-05", "manual", "sabun"),
    ("entry-07", "cust-farah", 15000, "jama", "2025-10-25", "manual", None),
    ("entry-08", "cust-usman", 40000, "udhaar", "2025-10-10", "manual", "chawal"),
    ("entry-09", "cust-usman", 40000, "jama", "2025-11-05", "manual", None),
    ("entry-10", "cust-ahmed-khan", 60000, "udhaar", "2025-11-12", "manual", "tel 3 litre"),
]
entries = []
for i, cid, amt, typ, d, src, notes in E:
    photo = src != "manual"
    entries.append({
        "id": i, "customer_id": cid, "amount_paisa": amt, "entry_type": typ, "entry_date": d,
        "source": src, "status": "confirmed", "notes": notes, "deleted": False,
        "created_at": ts(d, "18:30:00"),
        "confidence_amount": "high" if photo else None,
        "confidence_type": "high" if photo else None,
        "confidence_date": "high" if photo else None,
    })
entries.sort(key=lambda e: (e["entry_date"], e["created_at"], e["id"]))


def fifo(cid):
    es = [e for e in entries if e["customer_id"] == cid and e["status"] == "confirmed"]
    ud = sorted((e for e in es if e["entry_type"] == "udhaar"),
                key=lambda e: (e["entry_date"], -e["amount_paisa"], e["notes"] is None, e["notes"] or "", e["source"]))
    tu = sum(e["amount_paisa"] for e in ud)
    tj = sum(e["amount_paisa"] for e in es if e["entry_type"] == "jama")
    bal = tu - tj
    oldest = None
    if bal > 0:
        rem = tj
        for u in ud:
            if rem >= u["amount_paisa"]:
                rem -= u["amount_paisa"]
            else:
                oldest = u
                break
    od = oldest["entry_date"] if oldest else None
    days = max(0, (TODAY - date.fromisoformat(od)).days) if od else 0
    return {"customer_id": cid, "customer_name": NAME[cid], "balance_paisa": bal,
            "is_advance": bal < 0, "days_overdue": days, "oldest_unpaid_date": od}, oldest


balances = [fifo(c[0])[0] for c in CUSTOMERS]
balances.sort(key=lambda b: (-b["days_overdue"], b["customer_name"], b["customer_id"]))

# ------------------------------------------------------------ summary (Nov 2025, all customers)
def month_sum(typ, lo, hi):
    return sum(e["amount_paisa"] for e in entries if e["entry_type"] == typ and lo <= e["entry_date"] < hi)

ud = month_sum("udhaar", "2025-11-01", "2025-12-01")
jm = month_sum("jama", "2025-11-01", "2025-12-01")
summary = {
    "year": 2025, "month": 11, "customer_id": None,
    "udhaar_total_paisa": ud, "jama_total_paisa": jm, "net_change_paisa": ud - jm,
    "total_outstanding_paisa": month_sum("udhaar", "0000", "2025-12-01") - month_sum("jama", "0000", "2025-12-01"),
}

# ------------------------------------------------------------ page with 4 rows
PAGE = "page-0001"


def fld(cur, conf="high", unclear=False, raw=None, ai="same"):
    return {"current": cur, "ai": cur if ai == "same" else ai, "confidence": conf,
            "unclear": unclear, "edited": False, "raw_text": raw}


def cand(cid, score):
    return {"customer_id": cid, "customer_name": NAME[cid], "score": score,
            "matched_string": NAME[cid], "matched_via": "name"}


def row(n, fields, bbox, link, match, missing, eligible):
    rid = f"row-0001-{n}"
    return {
        "row_id": rid, "page_id": PAGE, "line_number": n, "status": "proposed", "fields": fields,
        "bbox": dict(zip(("x_min", "y_min", "x_max", "y_max"), bbox)),
        "crop_url": f"/pages/{PAGE}/rows/{rid}/crop", "warnings": [],
        "missing_fields": missing, "complete": not missing, "eligible_for_confirm_all": eligible,
        "customer_link": link, "match": match, "entry_id": None, "entry_status": None,
        "duplicate_of_entry_ids": [],
    }


def linked(cid):
    return {"customer_id": cid, "customer_name": NAME[cid], "link_status": "auto_exact"}


rows = [
    # 1: clean row
    row(1, {"date": fld("2025-11-18", raw="18/11"), "customer": fld("Ali Raza", raw="Ali Raza"),
            "item": fld("doodh 2 kg", raw="doodh 2 kg"), "amount_paisa": fld(45000, raw="450"),
            "type": fld("udhaar", raw="udhaar")},
        (0.04, 0.12, 0.96, 0.2), linked("cust-ali"),
        {"status": "exact", "candidates": [cand("cust-ali", 100)], "suggestion": None}, [], True),
    # 2: low-confidence amount
    row(2, {"date": fld("2025-11-18", raw="18/11"), "customer": fld("Bilal Sheikh", raw="Bilal Sheikh"),
            "item": fld("cheeni 5 kg", raw="cheeni 5 kg"), "amount_paisa": fld(120000, "low", raw="1200?"),
            "type": fld("udhaar", raw="udhaar")},
        (0.04, 0.22, 0.96, 0.3), linked("cust-bilal"),
        {"status": "exact", "candidates": [cand("cust-bilal", 100)], "suggestion": None}, [], False),
    # 3: unclear item
    row(3, {"date": fld("2025-11-19", raw="19/11"), "customer": fld("ثنا طارق", raw="ثنا طارق"),
            "item": fld(None, "low", True, None), "amount_paisa": fld(30000, raw="300"),
            "type": fld("jama", raw="jama")},
        (0.04, 0.32, 0.96, 0.4), linked("cust-sana"),
        {"status": "exact", "candidates": [cand("cust-sana", 100)], "suggestion": None}, [], False),
    # 4: unresolved customer with two candidates
    row(4, {"date": fld("2025-11-19", raw="19/11"), "customer": fld("Ahmed", raw="Ahmed"),
            "item": fld("chawal 5 kg", raw="chawal 5 kg"), "amount_paisa": fld(25000, raw="250"),
            "type": fld("udhaar", raw="udhaar")},
        (0.04, 0.42, 0.96, 0.5), {"customer_id": None, "customer_name": None, "link_status": "unresolved"},
        {"status": "ambiguous", "candidates": [cand("cust-ahmed-khan", 90), cand("cust-ahmed-ali", 90)],
         "suggestion": None}, ["customer"], False),
]
computed = sum(r["fields"]["amount_paisa"]["current"] for r in rows)
written = 230000


def page_read(pid, status, number, batch, created, arithmetic, counts, last_error=None, attempts=1):
    return {
        "page_id": pid, "status": status, "page_number": number, "year": 2025,
        "import_batch_id": batch, "schema_name": "khata", "model_used": "gemini-2.5-flash" if attempts and not last_error else None,
        "fallback_used": False, "models_tried": ["gemini-2.5-flash"] if attempts else [],
        "arithmetic": arithmetic, "warnings": [], "last_error_code": last_error,
        "read_attempts": attempts, "row_counts": counts, "created_at": created,
    }


page = page_read(PAGE, "ready_for_review", 12, None, ts("2025-11-20", "09:15:00"),
                 {"written_total_paisa": written, "computed_total_paisa": computed,
                  "difference_paisa": written - computed, "mismatch": written != computed,
                  "excluded_row_count": 0},
                 {"proposed": 4, "confirmed": 0, "rejected": 0})
page["rows"] = rows

IMPORT = "import-0001"
pages = {
    "items": [
        {k: v for k, v in page.items() if k != "rows"},
        page_read("page-0102", "pending_read", 2, IMPORT, ts("2025-11-19", "16:00:00"), None,
                  {"proposed": 0, "confirmed": 0, "rejected": 0}, "READER_BUSY", 1),
        page_read("page-0101", "ready_for_review", 1, IMPORT, ts("2025-11-19", "16:00:00"), None,
                  {"proposed": 3, "confirmed": 0, "rejected": 0}),
        page_read("page-0000", "reviewed", 11, None, ts("2025-09-15", "18:00:00"),
                  {"written_total_paisa": 380000, "computed_total_paisa": 380000, "difference_paisa": 0,
                   "mismatch": False, "excluded_row_count": 0},
                  {"proposed": 0, "confirmed": 3, "rejected": 1}),
    ],
    "total": 4, "limit": 50, "offset": 0,
}
pages["items"][1]["model_used"] = None

# ------------------------------------------------------------ audit records
audit = [
    {"id": "audit-01", "action_type": "customer.create", "record_id": "cust-ali", "record_type": "customer",
     "actor": "shopkeeper", "timestamp": ts("2025-09-01", "08:00:00"), "snapshot_before": None,
     "snapshot_after": json.dumps({"name": "Ali Raza", "deleted": False}, ensure_ascii=False)},
    {"id": "audit-02", "action_type": "entry.create", "record_id": "entry-01", "record_type": "entry",
     "actor": "shopkeeper", "timestamp": ts("2025-09-15", "18:30:00"), "snapshot_before": None,
     "snapshot_after": json.dumps({"amount_paisa": 150000, "entry_type": "udhaar", "status": "proposed"})},
    {"id": "audit-03", "action_type": "entry.confirm", "record_id": "entry-01", "record_type": "entry",
     "actor": "shopkeeper", "timestamp": ts("2025-09-15", "18:31:00"),
     "snapshot_before": json.dumps({"amount_paisa": 150000, "entry_type": "udhaar", "status": "proposed"}),
     "snapshot_after": json.dumps({"amount_paisa": 150000, "entry_type": "udhaar", "status": "confirmed"})},
    {"id": "audit-04", "action_type": "entry.create", "record_id": "entry-02", "record_type": "entry",
     "actor": "shopkeeper", "timestamp": ts("2025-10-01", "18:30:00"), "snapshot_before": None,
     "snapshot_after": json.dumps({"amount_paisa": 50000, "entry_type": "jama", "status": "confirmed"})},
]

# ------------------------------------------------------------ reminder settings
settings = {
    "cust-ali": ("923004445566", False), "cust-bilal": ("923001112233", False),
    "cust-sana": ("923007778899", False), "cust-ahmed-khan": (None, True),
    "cust-ahmed-ali": (None, False), "cust-farah": (None, False), "cust-usman": (None, False),
}
reminder_settings = {cid: {"customer_id": cid, "do_not_remind": dnr, "phone": ph, "has_phone": ph is not None}
                     for cid, (ph, dnr) in settings.items()}

# ------------------------------------------------------------ reminders
def reminder(rid, cid, lang, status, created, approved_at, proof):
    bal, _ = fifo(cid)
    days = max(0, (date.fromisoformat(created[:10]) - date.fromisoformat(bal["oldest_unpaid_date"])).days)
    text = build_message(lang, customer_name=NAME[cid], amount_paisa=bal["balance_paisa"],
                         oldest_unpaid_date=bal["oldest_unpaid_date"], shop_name=SHOP,
                         include_proof_sentence=proof).text
    fname = proof_filename(NAME[cid], cid) if proof else None
    approved = status == "approved"
    link = build_share_link(text, settings[cid][0]) if approved else None
    share = {"share_link": link, "share_text": text if approved else None,
             "proof_url": f"/reminders/{rid}/proof" if proof else None, "proof_filename": fname,
             "proof_content_type": "image/png" if proof else None}
    return {
        "reminder_id": rid, "customer_id": cid, "customer_name": NAME[cid], "status": status,
        "language": lang, "direction": "rtl" if lang == "urdu" else "ltr", "shop_name": SHOP,
        "include_proof_note": True, "message_text": text, "balance_paisa": bal["balance_paisa"],
        "oldest_unpaid_date": bal["oldest_unpaid_date"], "days_overdue": days, "proof_available": proof,
        "proof_url": share["proof_url"], "proof_filename": fname, "share_link": link, "share": share,
        "approved_at": approved_at if approved else None, "delivery": "manual_share" if approved else None,
        "created_at": created,
    }


reminder_approved = reminder("rem-0001", "cust-bilal", "roman_urdu", "approved",
                             ts("2025-11-15", "10:00:00"), ts("2025-11-15", "10:05:00"), True)
reminder_draft = reminder("rem-0002", "cust-sana", "urdu", "draft", ts("2025-11-20", "08:45:00"), None, True)

PROOF_SOURCE = {"cust-ali": True, "cust-bilal": True, "cust-sana": True}
cands = []
for b in balances:
    cid = b["customer_id"]
    if b["balance_paisa"] <= 0 or settings[cid][1]:
        continue
    cands.append({
        "customer_id": cid, "customer_name": NAME[cid], "balance_paisa": b["balance_paisa"],
        "oldest_unpaid_date": b["oldest_unpaid_date"], "days_overdue": b["days_overdue"],
        "has_phone": settings[cid][0] is not None, "do_not_remind": False,
        "proof_available": PROOF_SOURCE.get(cid, False),
        "last_approved_at": reminder_approved["approved_at"] if cid == "cust-bilal" else None,
        "open_draft_id": "rem-0002" if cid == "cust-sana" else None,
    })
reminder_candidates = {"items": cands, "total": len(cands), "limit": 50, "offset": 0}

# ------------------------------------------------------------ query answers
BAL = {b["customer_id"]: b for b in balances}


def qa(kind, lang, text_fn, cname=None, status=None, candidates=(), record=None, total=None, count=None, items=()):
    return {
        "intent": {"kind": kind, "customer_name": cname}, "parser_used": "fallback",
        "match_status": status, "answer_language": lang, "direction": "rtl" if lang == "urdu" else "ltr",
        "answer_text": text_fn(lang), "message_ur": None if lang == "urdu" else text_fn("urdu"),
        "candidates": list(candidates),
        "customer_id": record["customer_id"] if record else None,
        "customer_name": record["customer_name"] if record else None,
        "balance_paisa": record["balance_paisa"] if record else None,
        "is_advance": record["is_advance"] if record else None,
        "days_overdue": record["days_overdue"] if record else None,
        "oldest_unpaid_date": record["oldest_unpaid_date"] if record else None,
        "total_outstanding_paisa": total, "customer_count": count, "items": list(items),
    }


def bal_text(r):
    def f(lang):
        if r["balance_paisa"] < 0:
            return at.paid_in_advance(lang, r["customer_name"], r["balance_paisa"])
        if r["balance_paisa"] == 0:
            return at.nothing_due(lang, r["customer_name"])
        return at.customer_owes(lang, r["customer_name"], r["balance_paisa"], r["oldest_unpaid_date"])
    return f


positive = [b for b in balances if b["balance_paisa"] > 0]
top = sorted(positive, key=lambda r: (-r["days_overdue"], -r["balance_paisa"], r["customer_name"], r["customer_id"]))[:5]
ali = BAL["cust-ali"]
queries = {
    "customer_balance_exact": {
        "request": {"text": "Ali Raza ka kitna udhaar hai?", "answer_language": "roman_urdu"},
        "answer": qa("customer_balance", "roman_urdu", bal_text(ali), "Ali Raza", "exact",
                     [cand("cust-ali", 100)], ali)},
    "customer_balance_ambiguous": {
        "request": {"text": "Ahmed ka kitna udhaar hai?", "answer_language": "urdu"},
        "answer": qa("customer_balance", "urdu", at.choose_customer, "Ahmed", "ambiguous",
                     [cand("cust-ahmed-khan", 90), cand("cust-ahmed-ali", 90)])},
    "customer_balance_chosen": {
        "request": {"text": "Ahmed ka kitna udhaar hai?", "answer_language": "urdu", "customer_id": "cust-ahmed-khan"},
        "answer": qa("customer_balance", "urdu", bal_text(BAL["cust-ahmed-khan"]), "Ahmed", "exact",
                     [], BAL["cust-ahmed-khan"])},
    "customer_balance_advance": {
        "request": {"text": "Farah Naz ka kitna udhaar hai?", "answer_language": "english"},
        "answer": qa("customer_balance", "english", bal_text(BAL["cust-farah"]), "Farah Naz", "exact",
                     [cand("cust-farah", 100)], BAL["cust-farah"])},
    "customer_balance_none": {
        "request": {"text": "Zubair ka kitna udhaar hai?", "answer_language": "roman_urdu"},
        "answer": qa("customer_balance", "roman_urdu", at.no_customer, "Zubair", "none")},
    "total_outstanding": {
        "request": {"text": "Kul kitna udhaar hai?", "answer_language": "urdu"},
        "answer": qa("total_outstanding", "urdu",
                     lambda l: at.total_outstanding(l, sum(b["balance_paisa"] for b in positive), len(positive)),
                     total=sum(b["balance_paisa"] for b in positive), count=len(positive))},
    "top_overdue": {
        "request": {"text": "Sab se purana udhaar", "answer_language": "roman_urdu"},
        "answer": qa("top_overdue", "roman_urdu",
                     lambda l: at.oldest_debts(l, [(r["customer_name"], r["balance_paisa"], r["days_overdue"]) for r in top]),
                     items=[{k: r[k] for k in ("customer_id", "customer_name", "balance_paisa", "days_overdue")}
                            | {"oldest_unpaid_date": r["oldest_unpaid_date"]} for r in top])},
    "unknown": {
        "request": {"text": "Aaj mausam kaisa hai?", "answer_language": "english"},
        "answer": qa("unknown", "english", at.not_understood)},
}

# ------------------------------------------------------------ import and audit report
import_record = {
    "import_id": IMPORT, "status": "completed_with_errors", "year": 2025,
    "created_at": ts("2025-11-19", "16:00:00"),
    "counts": {"queued": 0, "reading": 0, "pending_read": 1, "ready_for_review": 1, "reviewed": 0},
    "pages": [
        {"page_id": "page-0101", "page_number": 1, "status": "ready_for_review", "last_error_code": None},
        {"page_id": "page-0102", "page_number": 2, "status": "pending_read", "last_error_code": "READER_BUSY"},
    ],
    "rejected_files": [{"position": 3, "error_code": "IMAGE_UNSUPPORTED_FORMAT", "page_id": None}],
}
audit_report = {
    "page_id": "page-0101", "page_number": 1, "import_id": IMPORT, "revision": 1,
    "generated_at": ts("2025-11-19", "16:02:00"), "reference_date": None, "model_used": "gemini-2.5-flash",
    "totals": {"written_total_paisa": None, "computed_total_paisa": 125000, "difference_paisa": None,
               "excluded_row_count": 1, "status": "no_written_total"},
    "suspicious_gaps": [
        {"customer_key": "rashid", "display_name": "Rashid", "customer_id": None, "gap_days": 92,
         "last_jama_date": None, "outstanding_paisa": 75000},
    ],
    "duplicate_lines": [
        {"customer_key": "ali raza", "amount_paisa": 25000, "type": "udhaar", "date": "2024-03-04",
         "occurrences": [
             {"page_id": "page-0101", "page_number": 1, "line_number": 2, "row_id": "row-0101-2"},
             {"page_id": "page-0101", "page_number": 1, "line_number": 5, "row_id": "row-0101-5"},
         ]},
    ],
}

# ------------------------------------------------------------ error bodies
PASS = ("message_ur", "page_id", "retry_after_seconds", "missing_fields", "rejected_files", "reminder_id", "balance_paisa")


def page_body(code, page_id=None, retry=None, missing=None, extra=None, **fmt):
    if page_id is not None:
        fmt.setdefault("page_id", page_id)
    if missing is not None:
        fmt.setdefault("missing_fields", missing)
    en, ur = render(code, **fmt)
    body = {"error_code": str(code), "message": en, "message_ur": ur}
    for k, v in (("page_id", page_id), ("retry_after_seconds", retry), ("missing_fields", missing)):
        if v is not None:
            body[k] = v
    for k, v in (extra or {}).items():
        if k in PASS and v is not None:
            body[k] = v
    return body


C = ErrorCode
errors = {}


def add(key, status, body, headers=None):
    ErrorResponse.model_validate(body)
    errors[key] = {"status": status, "body": body} | ({"headers": headers} if headers else {})


add("PAGE_NOT_FOUND", 404, page_body(C.PAGE_NOT_FOUND))
add("ROW_NOT_FOUND", 404, page_body(C.ROW_NOT_FOUND))
add("PAGE_IMAGE_MISSING", 404, page_body(C.PAGE_IMAGE_MISSING, PAGE))
add("PAGE_ALREADY_UPLOADED", 409, page_body(C.PAGE_ALREADY_UPLOADED, PAGE))
add("PAGE_ALREADY_READ", 409, page_body(C.PAGE_ALREADY_READ, PAGE))
add("PAGE_READ_IN_PROGRESS", 409, page_body(C.PAGE_READ_IN_PROGRESS, PAGE))
add("INVALID_YEAR", 422, page_body(C.INVALID_YEAR))
add("INVALID_PAGE_NUMBER", 422, page_body(C.INVALID_PAGE_NUMBER))
add("MISSING_REQUIRED_FIELD", 422, page_body(C.MISSING_REQUIRED_FIELD))
add("IMAGE_EMPTY", 422, page_body(C.IMAGE_EMPTY))
add("IMAGE_TOO_LARGE", 413, page_body(C.IMAGE_TOO_LARGE, max_mb=MAX_IMAGE_BYTES // (1024 * 1024)))
add("IMAGE_UNSUPPORTED_FORMAT", 422, page_body(C.IMAGE_UNSUPPORTED_FORMAT))
add("IMAGE_UNDECODABLE", 422, page_body(C.IMAGE_UNDECODABLE))
for code, status, retry in [
    (C.READER_BUSY, 503, RETRY_AFTER_SECONDS), (C.READER_RATE_LIMITED, 429, RETRY_AFTER_SECONDS),
    (C.READER_TIMEOUT, 504, RETRY_AFTER_SECONDS), (C.READER_MODEL_UNAVAILABLE, 503, None),
    (C.READER_UNREACHABLE, 502, RETRY_AFTER_SECONDS), (C.READER_INVALID_RESPONSE, 502, None),
    (C.READER_TOO_MANY_ROWS, 422, None), (C.READER_NOT_CONFIGURED, 503, None),
]:
    add(str(code), status, page_body(code, PAGE, retry),
        {"Retry-After": str(retry)} if retry is not None else None)
for code in (C.INVALID_AMOUNT, C.FLOAT_MONEY_VALUE, C.INVALID_DATE_FORMAT, C.INVALID_ENTRY_TYPE,
             C.VALIDATION_ERROR, C.NO_FIELDS_TO_UPDATE, C.INVALID_PAGINATION, C.INVALID_PHONE,
             C.INVALID_LANGUAGE, C.INVALID_REQUEST, C.INVALID_STATUS, C.MESSAGE_TEXT_INVALID,
             C.QUERY_TEXT_INVALID):
    add(str(code), 422, page_body(code))
for code in (C.ROW_ALREADY_CONFIRMED, C.ROW_ALREADY_REJECTED, C.ROW_NOT_REJECTED,
             C.TOTAL_MISMATCH_UNACKNOWLEDGED, C.IMPORT_IN_PROGRESS, C.CUSTOMER_DO_NOT_REMIND,
             C.NO_BALANCE_DUE, C.REMINDER_NOT_DRAFT):
    add(str(code), 409, page_body(code))
add("ROW_INCOMPLETE", 422, page_body(C.ROW_INCOMPLETE, missing=["customer"]))
add("CUSTOMER_NOT_FOUND", 404, page_body(C.CUSTOMER_NOT_FOUND))
add("TOO_MANY_PAGES", 422, page_body(C.TOO_MANY_PAGES, max_pages=MAX_IMPORT_FILES))
add("IMPORT_TOO_LARGE", 413, page_body(C.IMPORT_TOO_LARGE, max_mb=MAX_IMPORT_BYTES // (1024 * 1024)))
add("NO_VALID_PAGES", 422, page_body(C.NO_VALID_PAGES, extra={"rejected_files": [
    {"position": 1, "error_code": "IMAGE_UNSUPPORTED_FORMAT", "page_id": None},
    {"position": 2, "error_code": "PAGE_ALREADY_UPLOADED", "page_id": PAGE}]}))
add("IMPORT_NOT_FOUND", 404, page_body(C.IMPORT_NOT_FOUND))
add("REPORT_NOT_AVAILABLE", 409, page_body(C.REPORT_NOT_AVAILABLE, PAGE))
add("INTERNAL_ERROR", 500, page_body(C.INTERNAL_ERROR))
add("DRAFT_ALREADY_OPEN", 409, page_body(C.DRAFT_ALREADY_OPEN, extra={"reminder_id": "rem-0002"}))
add("REMINDER_NOT_FOUND", 404, page_body(C.REMINDER_NOT_FOUND))
add("REMINDER_STALE", 409, page_body(C.REMINDER_STALE, extra={"balance_paisa": 70000}))
add("PROOF_NOT_AVAILABLE", 404, page_body(C.PROOF_NOT_AVAILABLE))
add("UNSUPPORTED_MEDIA_TYPE", 415, page_body(C.UNSUPPORTED_MEDIA_TYPE))
# ledger-core bodies: no message_ur (app_error without the catalog)
add("DUPLICATE_ENTRY", 409, {"error_code": "DUPLICATE_ENTRY", "message": "Duplicate of confirmed entry entry-01"})
add("ALIAS_ALREADY_EXISTS", 409, {"error_code": "ALIAS_ALREADY_EXISTS", "message": "Alias already exists for this customer"})
add("CUSTOMER_NOT_FOUND_LEDGER", 404, {"error_code": "CUSTOMER_NOT_FOUND", "message": "Customer not found"})
add("ENTRY_NOT_FOUND", 404, {"error_code": "ENTRY_NOT_FOUND", "message": "Entry not found"})
add("INVALID_MONTH_FORMAT", 422, {"error_code": "INVALID_MONTH_FORMAT", "message": "year and month must be integers (month 1-12)"})
add("ALREADY_CONFIRMED", 409, {"error_code": "ALREADY_CONFIRMED", "message": "Entry is already confirmed"})
add("ALREADY_PROPOSED", 409, {"error_code": "ALREADY_PROPOSED", "message": "Entry is already proposed"})
add("MANUAL_UNCONFIRM", 409, {"error_code": "MANUAL_UNCONFIRM", "message": "Manual entries cannot be unconfirmed"})
add("SELF_MERGE", 400, {"error_code": "SELF_MERGE", "message": "Cannot merge a customer into itself"})
add("INTERNAL_ERROR_UNHANDLED", 500, {"error_code": "INTERNAL_ERROR", "message": "Internal server error"})
add("METHOD_NOT_ALLOWED", 405, {"error_code": "METHOD_NOT_ALLOWED", "message": "Method Not Allowed"})
add("NOT_FOUND", 404, {"error_code": "NOT_FOUND", "message": "Not Found"})

missing_codes = [str(c) for c in CATALOG if str(c) not in {e["body"]["error_code"] for e in errors.values()}]
assert set(missing_codes) == {"CORRECTION_LOG_FAILED", "CUSTOMER_UNRESOLVED", "UNCLEAR_FIELD",
                              "LOW_CONFIDENCE", "READ_INTERRUPTED"}, missing_codes

# notice bodies (inside 200 responses)
en, ur = render(C.CORRECTION_LOG_FAILED)
notices = {"CORRECTION_LOG_FAILED": {"code": "CORRECTION_LOG_FAILED", "message": en, "message_ur": ur}}

# ------------------------------------------------------------ validate with the real pydantic models
PageWithRows.model_validate(page)
Paginated[PageRead].model_validate(pages)
for c in customers: CustomerRead.model_validate(c)
for e in entries: EntryRead.model_validate(e)
for b in balances: BalanceRecord.model_validate(b)
MonthlySummary.model_validate(summary)
for a in audit: AuditRecordRead.model_validate(a)
for s in reminder_settings.values(): ReminderSettingsRead.model_validate(s)
Paginated[CandidateRead].model_validate(reminder_candidates)
ReminderRead.model_validate(reminder_draft); ReminderRead.model_validate(reminder_approved)
for q in queries.values(): QueryAnswer.model_validate(q["answer"])
ImportRead.model_validate(import_record)
AuditReportRead.model_validate(audit_report)

def png(w, h, lines):
    from io import BytesIO
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (w, h), (244, 236, 216))
    d = ImageDraw.Draw(im)
    for i in range(lines):
        y = int((i + 1) * h / (lines + 1))
        d.line([(4, y), (w - 4, y)], fill=(60, 50, 90), width=1)
    buf = BytesIO()
    im.save(buf, "PNG", optimize=True)
    return base64.b64encode(buf.getvalue()).decode()


images = {"page_image": png(60, 80, 4), "crop": png(60, 12, 1), "proof": png(60, 24, 2)}
for v in images.values():
    assert base64.b64decode(v)[:8] == b"\x89PNG\r\n\x1a\n"

FILES = {
    "page.json": page, "pages.json": pages, "customers.json": customers, "entries.json": entries,
    "balances.json": balances, "summary.json": summary, "audit-records.json": audit,
    "reminder-settings.json": reminder_settings, "reminder-candidates.json": reminder_candidates,
    "reminder-draft.json": reminder_draft, "reminder-approved.json": reminder_approved,
    "queries.json": queries, "import.json": import_record, "audit-report.json": audit_report,
    "errors.json": errors, "notices.json": notices, "images.json": images,
}
for name, data in FILES.items():
    (OUT / name).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print("wrote", len(FILES), "files; balances:", [(b["customer_name"], b["balance_paisa"], b["days_overdue"]) for b in balances])
print("summary", summary)
