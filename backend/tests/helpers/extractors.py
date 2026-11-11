"""Fake Intent extractors for the query tests. No network, no real key."""
from __future__ import annotations

import threading
from typing import Any, Callable


class FakeExtractor:
    """Stands in for ``GeminiExtractor``.

    ``outcome`` is returned from ``extract``, unless it is an exception instance,
    which is raised instead. ``release`` (a ``threading.Event``) makes ``extract``
    block until it is set, so a timeout test needs no sleeping.
    """

    def __init__(self, outcome: Any, release: threading.Event | None = None) -> None:
        self.outcome = outcome
        self.release = release
        self.calls = 0
        self.transcripts: list[str] = []

    def extract(self, transcript: str) -> Any:
        self.calls += 1
        self.transcripts.append(transcript)
        if self.release is not None:
            self.release.wait()
        if isinstance(self.outcome, BaseException):
            raise self.outcome
        return self.outcome


class FakeExtractorProvider:
    """Callable like an ``ExtractorProvider``; counts how often it is asked."""

    def __init__(self, extractor: FakeExtractor | None = None) -> None:
        self.extractor = extractor
        self.calls = 0

    def __call__(self) -> FakeExtractor | None:
        self.calls += 1
        return self.extractor


ProviderFactory = Callable[[], FakeExtractor | None]
