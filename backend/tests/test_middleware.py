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
