"""Unit tests for BodySizeLimitMiddleware using a tiny raw ASGI app."""

import asyncio

from app.middleware import BodySizeLimitMiddleware

IMAGE_LIMIT = 1000
IMPORT_LIMIT = 5000
SLACK = 100


def make_app(calls: list):
    async def inner(scope, receive, send):
        calls.append(scope["path"])
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    return BodySizeLimitMiddleware(
        inner,
        max_image_bytes=IMAGE_LIMIT,
        max_import_bytes=IMPORT_LIMIT,
        slack_bytes=SLACK,
    )


def call(path: str, headers: list, method: str = "POST"):
    calls: list = []
    app = make_app(calls)
    sent: list = []
    receive_count = 0

    async def receive():
        nonlocal receive_count
        receive_count += 1
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        sent.append(message)

    scope = {"type": "http", "method": method, "path": path, "headers": headers}
    asyncio.run(app(scope, receive, send))
    status = sent[0]["status"]
    body = sent[1]["body"]
    return status, body, calls, receive_count


def cl(value: bytes) -> list:
    return [(b"content-length", value)]


def test_oversize_pages_rejected_without_reading_body():
    status, body, calls, reads = call("/pages", cl(str(IMAGE_LIMIT + SLACK + 1).encode()))
    assert status == 413
    assert calls == [] and reads == 0
    import json

    data = json.loads(body)
    assert data["error_code"] == "IMAGE_TOO_LARGE"
    assert data["message"] and data["message_ur"]


def test_oversize_imports_uses_import_code():
    status, body, calls, _ = call("/imports", cl(str(IMPORT_LIMIT + SLACK + 1).encode()))
    assert status == 413 and calls == []
    assert b"IMPORT_TOO_LARGE" in body


def test_exact_limit_passes():
    status, _, calls, _ = call("/pages", cl(str(IMAGE_LIMIT + SLACK).encode()))
    assert status == 200 and calls == ["/pages"]


def test_malformed_content_length_passes_through():
    for bad in (b"abc", b"-5", b"1.5", b""):
        status, _, calls, _ = call("/pages", cl(bad))
        assert status == 200 and calls == ["/pages"]


def test_missing_content_length_passes_through():
    status, _, calls, _ = call("/imports", [])
    assert status == 200 and calls == ["/imports"]


def test_other_paths_and_methods_untouched():
    huge = cl(b"999999999")
    assert call("/customers", huge)[0] == 200
    assert call("/pages/abc/read", huge)[0] == 200
    assert call("/pages", huge, method="GET")[0] == 200


# ---------------------------------------------------------------- MediaTypeGuard

import json  # noqa: E402

import pytest  # noqa: E402

from app.middleware import MediaTypeGuardMiddleware  # noqa: E402


def guard_call(path: str, content_type: bytes | None, method: str = "POST"):
    calls: list = []

    async def inner(scope, receive, send):
        calls.append(scope["path"])
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    reads = 0

    async def receive():
        nonlocal reads
        reads += 1
        return {"type": "http.request", "body": b"", "more_body": False}

    sent: list = []

    async def send(message):
        sent.append(message)

    headers = [] if content_type is None else [(b"content-type", content_type)]
    scope = {"type": "http", "method": method, "path": path, "headers": headers}
    asyncio.run(MediaTypeGuardMiddleware(inner)(scope, receive, send))
    return sent[0]["status"], sent[1]["body"], calls, reads


def test_guard_audio_never_reads_body_or_reaches_app():
    status, body, calls, reads = guard_call("/reminders/drafts", b"AUDIO/Ogg; codecs=opus")
    assert status == 415 and calls == [] and reads == 0
    data = json.loads(body)
    assert data["error_code"] == "UNSUPPORTED_MEDIA_TYPE"
    assert data["message"] and data["message_ur"]


def test_guard_non_json_query_rejected_and_json_passes():
    for ct in (b"text/plain", None, b"multipart/form-data"):
        status, _, calls, reads = guard_call("/queries", ct)
        assert status == 415 and calls == [] and reads == 0
    status, _, calls, _ = guard_call("/queries", b"Application/JSON; charset=utf-8")
    assert status == 200 and calls == ["/queries"]


def test_guard_other_requests_pass():
    assert guard_call("/pages", b"multipart/form-data; boundary=x")[0] == 200
    assert guard_call("/customers", b"text/plain")[0] == 200
    assert guard_call("/queries", b"text/plain", method="GET")[0] == 200


@pytest.mark.parametrize("ct", ["audio/webm", "AUDIO/Ogg; codecs=opus", "audio/mpeg"])
def test_real_app_rejects_audio(app_client, ct):
    resp = app_client.post(
        "/reminders/drafts", content=b"\x00\x01", headers={"Content-Type": ct}
    )
    assert resp.status_code == 415
    assert resp.json()["error_code"] == "UNSUPPORTED_MEDIA_TYPE"


def test_real_app_json_passes_guard(app_client):
    resp = app_client.post("/reminders/drafts", json={})
    assert resp.status_code != 415


def test_real_app_415_carries_cors_header(app_client):
    resp = app_client.post(
        "/reminders/drafts",
        content=b"\x00",
        headers={"Content-Type": "audio/webm", "Origin": "http://localhost:3000"},
    )
    assert resp.status_code == 415
    assert resp.headers["access-control-allow-origin"] == "http://localhost:3000"
