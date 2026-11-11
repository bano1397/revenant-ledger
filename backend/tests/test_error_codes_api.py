"""Error-code coverage through the API (page-review, task 18.4).

Every catalog ErrorCode that is returned with an HTTP status is triggered through the API and
its ``error_code``, ``message`` and ``message_ur`` are compared with the catalog text
(placeholders filled), plus the optional ``page_id``, ``retry_after_seconds`` and
``missing_fields`` keys where specified. Notice and skip-reason codes are asserted in their own
response fields.

Covers Requirements 8.18, 9.8, 9.9, 10.19 and 10.30.
"""
import pytest
from ghost_reader import ReadError

from app.models.page import Page
from app.services.messages import CATALOG, ErrorCode, render
from app.services.reader_gateway import RETRY_AFTER_SECONDS
from tests.helpers import PRIMARY_TEST_MODEL, png_bytes, raw_page, raw_row

OPTIONAL_KEYS = ("page_id", "retry_after_seconds", "missing_fields")
MAX_IMAGE_BYTES = 10 * 1024 * 1024


# --- helpers -------------------------------------------------------------------------------
def _script(app_client, *outcomes):
    app_client.factory._remaining.setdefault(PRIMARY_TEST_MODEL, []).extend(outcomes)


def _upload(app_client, seed=1, rows=None, written_total=None, **form):
    """Upload and read one page with the given rows (default: one good row)."""
    _script(app_client, raw_page(rows if rows is not None else [raw_row()], written_total))
    files = {"file": ("p.png", png_bytes(seed=seed), "image/png")}
    resp = app_client.post("/pages", files=files, data=form)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _post_raw(app_client, data: bytes, **form):
    files = {"file": ("p.png", data, "image/png")}
    return app_client.post("/pages", files=files, data=form)


def _customer(app_client, name="Ali"):
    resp = app_client.post("/customers", json={"name": name})
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _row_url(page, index=0):
    return f"/pages/{page['page_id']}/rows/{page['rows'][index]['row_id']}"


def _padded_png(size: int) -> bytes:
    base = png_bytes(seed=7)
    return base + b"\x00" * (size - len(base))


def _reader_failure(app_client, kind):
    object.__setattr__(app_client.settings, "fallback_model", None)
    _script(app_client, *[ReadError(kind=kind) for _ in range(3)])
    return _post_raw(app_client, png_bytes(seed=11))


def _import(app_client, *blobs):
    files = [("files", (f"p{i}.png", b, "image/png")) for i, b in enumerate(blobs)]
    return app_client.post("/imports", files=files)


# --- triggers: each returns (response, format_values, expected optional keys) --------------
# format_values may be a callable of the response body for values only known afterwards.
def t_page_not_found(c):
    return c.get("/pages/nope"), {}, {}


def t_row_not_found(c):
    page = _upload(c)
    return c.get(f"/pages/{page['page_id']}/rows/nope"), {}, {}


def t_page_image_missing(c):
    page = _upload(c)
    for path in c.store._root.iterdir():
        path.unlink()
    pid = page["page_id"]
    return c.get(f"/pages/{pid}/image"), {}, {"page_id": pid}


def t_page_already_uploaded(c):
    first = _upload(c, seed=21)
    resp = _post_raw(c, png_bytes(seed=21))
    pid = first["page_id"]
    return resp, {"page_id": pid}, {"page_id": pid}


def t_page_already_read(c):
    page = _upload(c)
    pid = page["page_id"]
    return c.post(f"/pages/{pid}/read"), {"page_id": pid}, {"page_id": pid}


def t_page_read_in_progress(c):
    page = _upload(c)
    pid = page["page_id"]
    row = c.db.get(Page, pid)
    row.status = "reading"
    row.reading_started_at = c.clock.now
    c.db.commit()
    return c.post(f"/pages/{pid}/read"), {"page_id": pid}, {"page_id": pid}


def t_invalid_year(c):
    return _post_raw(c, png_bytes(seed=2), year="1800"), {}, {}


def t_invalid_page_number(c):
    return _post_raw(c, png_bytes(seed=3), page_number="0"), {}, {}


def t_missing_required_field(c):
    return c.post("/pages", data={"year": "2024"}), {}, {}


def t_image_empty(c):
    return _post_raw(c, b""), {}, {}


def t_image_too_large(c):
    return _post_raw(c, _padded_png(MAX_IMAGE_BYTES + 1)), {"max_mb": 10}, {}


def t_image_unsupported_format(c):
    return _post_raw(c, b"GIF89a" + b"\x00" * 64), {}, {}


def t_image_undecodable(c):
    return _post_raw(c, png_bytes(width=200, height=200, seed=5)[:40]), {}, {}


def _reader_trigger(kind):
    def trigger(c):
        resp = _reader_failure(c, kind)
        optional = {"page_id": resp.json().get("page_id")}
        if kind in ("busy", "rate_limit", "timeout", "network"):
            optional["retry_after_seconds"] = RETRY_AFTER_SECONDS
        return resp, {}, optional

    return trigger


def _patch_trigger(body):
    def trigger(c):
        page = _upload(c)
        return c.patch(_row_url(page), json=body), {}, {}

    return trigger


def t_row_already_confirmed(c):
    _customer(c)
    page = _upload(c)
    assert c.post(f"{_row_url(page)}/confirm").status_code == 200
    return c.post(f"{_row_url(page)}/confirm"), {}, {}


def t_row_already_rejected(c):
    page = _upload(c)
    assert c.post(f"{_row_url(page)}/reject").status_code == 200
    return c.post(f"{_row_url(page)}/reject"), {}, {}


def t_row_not_rejected(c):
    page = _upload(c)
    return c.post(f"{_row_url(page)}/restore"), {}, {}


def t_row_incomplete(c):
    page = _upload(c, rows=[raw_row(customer="Nobody")])  # customer not linked
    resp = c.post(f"{_row_url(page)}/confirm")
    return resp, {"missing_fields": resp.json().get("missing_fields")}, {
        "missing_fields": resp.json().get("missing_fields")
    }


def t_customer_not_found(c):
    cid = _customer(c)
    page = _upload(c)
    assert c.delete(f"/customers/{cid}").status_code in (200, 204)
    return c.post(f"{_row_url(page)}/confirm"), {}, {}


def t_total_mismatch(c):
    _customer(c)
    page = _upload(c, rows=[raw_row(amount_text="100")], written_total="999")
    return c.post(f"/pages/{page['page_id']}/confirm-all"), {}, {}


def t_too_many_pages(c):
    return _import(c, *[png_bytes(8, 8, s) for s in range(31)]), {"max_pages": 30}, {}


def t_import_too_large(c, monkeypatch):
    monkeypatch.setattr("app.services.import_service.MAX_IMPORT_BYTES", 2 * 1024 * 1024)
    return _import(c, _padded_png(3 * 1024 * 1024)), {"max_mb": 2}, {}


def t_no_valid_pages(c):
    return _import(c, b""), {}, {}


def t_import_not_found(c):
    return c.get("/imports/nope"), {}, {}


def t_import_in_progress(c, manual_runner):
    from app import dependencies as deps
    from app.main import app

    app.dependency_overrides[deps.get_import_runner] = lambda: manual_runner
    body = _import(c, png_bytes(8, 8, 1)).json()
    return c.post(f"/imports/{body['import_id']}/resume"), {}, {}


def t_report_not_available(c):
    page = _upload(c)
    pid = page["page_id"]
    return c.get(f"/pages/{pid}/audit-report"), {"page_id": pid}, {"page_id": pid}


def t_invalid_pagination(c):
    return c.get("/pages", params={"limit": "0"}), {}, {}


# (code, expected HTTP status, trigger)
CASES = [
    (ErrorCode.PAGE_NOT_FOUND, 404, t_page_not_found),
    (ErrorCode.ROW_NOT_FOUND, 404, t_row_not_found),
    (ErrorCode.PAGE_IMAGE_MISSING, 404, t_page_image_missing),
    (ErrorCode.PAGE_ALREADY_UPLOADED, 409, t_page_already_uploaded),
    (ErrorCode.PAGE_ALREADY_READ, 409, t_page_already_read),
    (ErrorCode.PAGE_READ_IN_PROGRESS, 409, t_page_read_in_progress),
    (ErrorCode.INVALID_YEAR, 422, t_invalid_year),
    (ErrorCode.INVALID_PAGE_NUMBER, 422, t_invalid_page_number),
    (ErrorCode.MISSING_REQUIRED_FIELD, 422, t_missing_required_field),
    (ErrorCode.IMAGE_EMPTY, 422, t_image_empty),
    (ErrorCode.IMAGE_TOO_LARGE, 413, t_image_too_large),
    (ErrorCode.IMAGE_UNSUPPORTED_FORMAT, 422, t_image_unsupported_format),
    (ErrorCode.IMAGE_UNDECODABLE, 422, t_image_undecodable),
    (ErrorCode.READER_BUSY, 503, _reader_trigger("busy")),
    (ErrorCode.READER_RATE_LIMITED, 429, _reader_trigger("rate_limit")),
    (ErrorCode.READER_TIMEOUT, 504, _reader_trigger("timeout")),
    (ErrorCode.READER_MODEL_UNAVAILABLE, 503, _reader_trigger("model_unavailable")),
    (ErrorCode.READER_UNREACHABLE, 502, _reader_trigger("network")),
    (ErrorCode.READER_INVALID_RESPONSE, 502, _reader_trigger("invalid_response")),
    (ErrorCode.READER_TOO_MANY_ROWS, 422, _reader_trigger("too_many_rows")),
    (ErrorCode.READER_NOT_CONFIGURED, 503, _reader_trigger("authentication")),
    (ErrorCode.INVALID_AMOUNT, 422, _patch_trigger({"amount_paisa": 0})),
    (ErrorCode.FLOAT_MONEY_VALUE, 422, _patch_trigger({"amount_paisa": 100.5})),
    (ErrorCode.INVALID_DATE_FORMAT, 422, _patch_trigger({"date": "2024-02-30"})),
    (ErrorCode.INVALID_ENTRY_TYPE, 422, _patch_trigger({"type": "gift"})),
    (ErrorCode.VALIDATION_ERROR, 422, _patch_trigger({"customer": "   "})),
    (ErrorCode.NO_FIELDS_TO_UPDATE, 422, _patch_trigger({})),
    (ErrorCode.ROW_ALREADY_CONFIRMED, 409, t_row_already_confirmed),
    (ErrorCode.ROW_ALREADY_REJECTED, 409, t_row_already_rejected),
    (ErrorCode.ROW_NOT_REJECTED, 409, t_row_not_rejected),
    (ErrorCode.ROW_INCOMPLETE, 422, t_row_incomplete),
    (ErrorCode.CUSTOMER_NOT_FOUND, 404, t_customer_not_found),
    (ErrorCode.TOTAL_MISMATCH_UNACKNOWLEDGED, 409, t_total_mismatch),
    (ErrorCode.TOO_MANY_PAGES, 422, t_too_many_pages),
    (ErrorCode.IMPORT_TOO_LARGE, 413, t_import_too_large),
    (ErrorCode.NO_VALID_PAGES, 422, t_no_valid_pages),
    (ErrorCode.IMPORT_NOT_FOUND, 404, t_import_not_found),
    (ErrorCode.IMPORT_IN_PROGRESS, 409, t_import_in_progress),
    (ErrorCode.REPORT_NOT_AVAILABLE, 409, t_report_not_available),
    (ErrorCode.INVALID_PAGINATION, 422, t_invalid_pagination),
]

# Codes that are not page-review API errors served from the catalog.
OTHER_FIELDS = {
    ErrorCode.CORRECTION_LOG_FAILED,  # notice in a 200 response
    ErrorCode.CUSTOMER_UNRESOLVED,  # confirm-all skip reasons
    ErrorCode.UNCLEAR_FIELD,
    ErrorCode.LOW_CONFIDENCE,
    ErrorCode.READ_INTERRUPTED,  # stored as last_error_code only
}
# Emitted by ledger-core / the global handlers with fixed English text and no message_ur.
NOT_CATALOG_SERVED = {
    ErrorCode.DUPLICATE_ENTRY,
    ErrorCode.ALIAS_ALREADY_EXISTS,
    ErrorCode.INTERNAL_ERROR,
}
# Added by reminders-and-voice (task 1.3). The endpoints that emit them arrive in later
# tasks, which add their own API tests; until then they are accounted for here by name.
REMINDERS_AND_VOICE_CODES = {
    ErrorCode.INVALID_PHONE,
    ErrorCode.CUSTOMER_DO_NOT_REMIND,
    ErrorCode.NO_BALANCE_DUE,
    ErrorCode.DRAFT_ALREADY_OPEN,
    ErrorCode.INVALID_LANGUAGE,
    ErrorCode.INVALID_REQUEST,
    ErrorCode.INVALID_STATUS,
    ErrorCode.REMINDER_NOT_FOUND,
    ErrorCode.REMINDER_NOT_DRAFT,
    ErrorCode.REMINDER_STALE,
    ErrorCode.MESSAGE_TEXT_INVALID,
    ErrorCode.PROOF_NOT_AVAILABLE,
    ErrorCode.QUERY_TEXT_INVALID,
    ErrorCode.UNSUPPORTED_MEDIA_TYPE,
}


@pytest.mark.parametrize("code,status,trigger", CASES, ids=[str(c[0]) for c in CASES])
def test_error_response_matches_catalog(app_client, manual_runner, monkeypatch, code, status, trigger):
    kwargs = {"monkeypatch": monkeypatch, "manual_runner": manual_runner}
    names = trigger.__code__.co_varnames[1 : trigger.__code__.co_argcount]
    resp, values, optional = trigger(app_client, *[kwargs[n] for n in names])

    assert resp.status_code == status, resp.text
    body = resp.json()
    en, ur = render(code, **values)
    assert body["error_code"] == str(code)
    assert body["message"] == en
    assert body["message_ur"] == ur
    assert "{" not in body["message"] and "{" not in body["message_ur"]
    for key in OPTIONAL_KEYS:
        if key in optional:
            assert body.get(key) == optional[key], key
            assert body.get(key) is not None, key
        else:
            assert key not in body, key


@pytest.mark.parametrize(
    "kind", ["busy", "rate_limit", "timeout", "network"]
)
def test_retryable_reader_errors_carry_retry_after(app_client, kind):
    resp = _reader_failure(app_client, kind)
    assert resp.json()["retry_after_seconds"] == RETRY_AFTER_SECONDS
    assert resp.headers["Retry-After"] == str(RETRY_AFTER_SECONDS)


def test_non_retryable_reader_errors_have_no_retry_after(app_client):
    resp = _reader_failure(app_client, "invalid_response")
    assert "retry_after_seconds" not in resp.json()
    assert "Retry-After" not in resp.headers


def test_rejected_files_listed_for_no_valid_pages(app_client):
    body = _import(app_client, b"").json()
    assert body["rejected_files"] == [
        {"position": 1, "error_code": "IMAGE_EMPTY", "page_id": None}
    ]


def test_correction_log_failed_is_a_notice_in_a_200_response(app_client):
    page = _upload(app_client)
    for path in app_client.store._root.iterdir():
        path.unlink()  # no photo, so the correction record cannot be written
    resp = app_client.patch(_row_url(page), json={"item": "Rice"})
    assert resp.status_code == 200, resp.text
    (notice,) = resp.json()["notices"]
    en, ur = render(ErrorCode.CORRECTION_LOG_FAILED)
    assert notice == {"code": "CORRECTION_LOG_FAILED", "message": en, "message_ur": ur}


def test_confirm_all_skip_reasons_use_catalog_codes(app_client):
    _customer(app_client)
    page = _upload(
        app_client,
        seed=39,
        rows=[
            raw_row(customer="Stranger", amount_text="200"),
            raw_row(amount_text="300", confidence="medium"),
        ],
    )
    resp = app_client.post(f"/pages/{page['page_id']}/confirm-all")
    assert resp.status_code == 200, resp.text
    reasons = [s["reason"] for s in resp.json()["skipped"]]
    assert reasons[0] == "CUSTOMER_UNRESOLVED"
    assert reasons[1] in {"LOW_CONFIDENCE", "UNCLEAR_FIELD"}
    for reason in reasons:
        assert ErrorCode(reason) in CATALOG


def test_every_error_code_is_accounted_for():
    covered = (
        {code for code, _, _ in CASES}
        | OTHER_FIELDS
        | NOT_CATALOG_SERVED
        | REMINDERS_AND_VOICE_CODES
    )
    assert covered == set(ErrorCode)
    assert set(CATALOG) == set(ErrorCode)
