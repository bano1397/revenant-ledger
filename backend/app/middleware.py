"""Pure ASGI middleware that rejects oversized uploads before the body is parsed."""

import json
from dataclasses import dataclass

from app.services.messages import ErrorCode, render

DEFAULT_MAX_IMAGE_BYTES = 10 * 1024 * 1024
DEFAULT_MAX_IMPORT_BYTES = 100 * 1024 * 1024
DEFAULT_BODY_SLACK_BYTES = 1024 * 1024


@dataclass(frozen=True)
class _Rule:
    limit_bytes: int
    error_code: str
    message: str
    message_ur: str


def _mb(limit_bytes: int) -> int:
    return limit_bytes // (1024 * 1024)


class BodySizeLimitMiddleware:
    """Answer 413 when `Content-Length` exceeds the limit plus the slack.

    Only `POST /pages` (IMAGE_TOO_LARGE) and `POST /imports` (IMPORT_TOO_LARGE)
    are checked. A missing or malformed `Content-Length` passes through; the
    endpoint enforces the exact limits with bounded reads.
    """

    def __init__(
        self,
        app,
        *,
        max_image_bytes: int = DEFAULT_MAX_IMAGE_BYTES,
        max_import_bytes: int = DEFAULT_MAX_IMPORT_BYTES,
        slack_bytes: int = DEFAULT_BODY_SLACK_BYTES,
    ) -> None:
        self.app = app
        self.slack_bytes = slack_bytes
        # Texts come from the Message_Catalog (services/messages.py).
        image_en, image_ur = render(ErrorCode.IMAGE_TOO_LARGE, max_mb=_mb(max_image_bytes))
        import_en, import_ur = render(ErrorCode.IMPORT_TOO_LARGE, max_mb=_mb(max_import_bytes))
        self._rules = {
            "/pages": _Rule(
                max_image_bytes, str(ErrorCode.IMAGE_TOO_LARGE), image_en, image_ur
            ),
            "/imports": _Rule(
                max_import_bytes, str(ErrorCode.IMPORT_TOO_LARGE), import_en, import_ur
            ),
        }

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http" or scope.get("method") != "POST":
            await self.app(scope, receive, send)
            return
        rule = self._rules.get(scope.get("path", "").rstrip("/"))
        length = self._content_length(scope) if rule else None
        if rule is None or length is None or length <= rule.limit_bytes + self.slack_bytes:
            await self.app(scope, receive, send)
            return
        await self._reject(rule, send)

    @staticmethod
    def _content_length(scope) -> int | None:
        for name, value in scope.get("headers", []):
            if name.lower() == b"content-length":
                text = value.strip()
                if text.isascii() and text.isdigit():
                    return int(text)
                return None
        return None

    @staticmethod
    async def _reject(rule: _Rule, send) -> None:
        body = json.dumps(
            {
                "error_code": rule.error_code,
                "message": rule.message,
                "message_ur": rule.message_ur,
            },
            ensure_ascii=False,
        ).encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": 413,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode("ascii")),
                    (b"connection", b"close"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})
