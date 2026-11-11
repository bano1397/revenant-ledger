"""Run a callable with a hard wait limit (used for the Gemini extractor)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from typing import Callable, TypeVar

T = TypeVar("T")


def run_with_timeout(fn: Callable[[], T], timeout_s: float) -> T:
    """Call ``fn`` in a one-worker pool and wait at most ``timeout_s`` seconds.

    Raises ``TimeoutError`` when the wait expires. Any exception raised by
    ``fn`` propagates unchanged. The pool is shut down without waiting, so a
    stuck worker never blocks the request.
    """
    executor = ThreadPoolExecutor(max_workers=1)
    try:
        future = executor.submit(fn)
        try:
            return future.result(timeout=timeout_s)
        except FutureTimeoutError:
            future.cancel()
            raise TimeoutError("extractor timed out") from None
    finally:
        executor.shutdown(wait=False)
