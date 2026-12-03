"""Per-IP sliding-window limit for the routes that call Gemini.

The limiter lives in process memory (one worker on Render, see README), so it
resets on restart. Tests replace it through ``get_reader_rate_limiter``.
"""
from __future__ import annotations

import math
import threading
import time
from collections import deque
from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Request

from app.services.messages import ErrorCode, page_error

READER_LIMIT_PER_MINUTE = 10
WINDOW_SECONDS = 60.0


class SlidingWindowLimiter:
    """Allows ``limit`` calls per key in any ``window_seconds`` span."""

    def __init__(
        self,
        limit: int,
        window_seconds: float = WINDOW_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._limit = limit
        self._window = window_seconds
        self._clock = clock
        self._calls: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def hit(self, key: str) -> int | None:
        """Record one call. Return None if allowed, else whole seconds to wait."""
        now = self._clock()
        with self._lock:
            calls = self._calls.setdefault(key, deque())
            while calls and calls[0] <= now - self._window:
                calls.popleft()
            if len(calls) >= self._limit:
                return max(1, math.ceil(calls[0] + self._window - now))
            calls.append(now)
            return None


_reader_limiter = SlidingWindowLimiter(READER_LIMIT_PER_MINUTE)


def get_reader_rate_limiter() -> SlidingWindowLimiter:
    return _reader_limiter


def client_key(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def enforce_reader_rate_limit(
    request: Request,
    limiter: Annotated[SlidingWindowLimiter, Depends(get_reader_rate_limiter)],
) -> None:
    """429 with Retry-After once a client passes the per-minute limit."""
    wait = limiter.hit(client_key(request))
    if wait is not None:
        raise page_error(
            429,
            ErrorCode.READER_RATE_LIMITED,
            retry_after_seconds=wait,
            headers={"Retry-After": str(wait)},
        )
