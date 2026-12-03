"""Optional shared-token guard for a public deploy.

When ``APP_ACCESS_TOKEN`` is set and not blank, every request except the
exempt paths (``/health``) and CORS preflights must send the same value in the
``X-Access-Token`` header, or it gets a 401. When the variable is unset or
blank the guard is off. The token value is never logged or echoed.
"""
from __future__ import annotations

import hmac
import os

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

TOKEN_ENV_VAR = "APP_ACCESS_TOKEN"
TOKEN_HEADER = "X-Access-Token"
EXEMPT_PATHS: frozenset[str] = frozenset({"/health"})


def expected_token() -> str | None:
    """The configured token, or None when the guard is off."""
    value = os.environ.get(TOKEN_ENV_VAR, "").strip()
    return value or None


def _sent_token(scope: Scope) -> str | None:
    wanted = TOKEN_HEADER.lower().encode("latin-1")
    for name, value in scope.get("headers", []):
        if name == wanted:
            return value.decode("latin-1")
    return None


def token_matches(sent: str | None, expected: str) -> bool:
    if sent is None:
        return False
    return hmac.compare_digest(sent.encode("utf-8"), expected.encode("utf-8"))


class AccessTokenMiddleware:
    """Pure ASGI middleware, so it also guards streaming and file responses."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not self._needs_token(scope):
            await self.app(scope, receive, send)
            return
        expected = expected_token()
        if expected is None or token_matches(_sent_token(scope), expected):
            await self.app(scope, receive, send)
            return
        response = JSONResponse(
            status_code=401,
            content={"error_code": "UNAUTHORIZED", "message": "Access token missing or invalid"},
        )
        await response(scope, receive, send)

    @staticmethod
    def _needs_token(scope: Scope) -> bool:
        return scope.get("path") not in EXEMPT_PATHS and scope.get("method") != "OPTIONS"
