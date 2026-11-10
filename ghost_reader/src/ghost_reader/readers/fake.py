"""A deterministic reader for tests: no network, no environment access."""
from __future__ import annotations

from ghost_reader.readers.base import RawPage
from ghost_reader.schema import RegisterSchema


class FakeReader:
    """Returns a configured RawPage or raises a configured error."""

    def __init__(
        self,
        page: RawPage | None = None,
        error: Exception | None = None,
        model: str | None = None,
    ) -> None:
        self._page = page
        self._error = error
        self.model: str | None = model
        self.calls: int = 0
        self.last_image: bytes | None = None
        self.last_schema: RegisterSchema | None = None

    def read(self, image: bytes, schema: RegisterSchema) -> RawPage:
        self.calls += 1
        self.last_image = image
        self.last_schema = schema
        if self._error is not None:
            raise self._error
        if self._page is None:
            return RawPage(rows=[])
        return self._page
