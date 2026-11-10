"""Reader and sleeper test doubles."""
from __future__ import annotations

from collections.abc import Mapping, Sequence

from ghost_reader.readers.base import RawPage
from ghost_reader.readers.fake import FakeReader

PRIMARY_TEST_MODEL = "primary-test-model"

Outcome = RawPage | Exception


class RecordingSleeper:
    """No-op Sleeper that records each requested wait."""

    def __init__(self) -> None:
        self.waits: list[float] = []

    def __call__(self, seconds: float) -> None:
        self.waits.append(seconds)


class FakeReaderFactory:
    """Callable ``factory(model)`` returning a FakeReader named after the model.

    ``script`` maps a model name to the ordered outcomes of its calls. A
    ``None`` model resolves to ``primary``. Every resolved name is appended to
    ``calls``; resolving a model whose script is used up (or missing) raises
    AssertionError, so "at most N calls" checks are strict.
    """

    def __init__(
        self,
        script: Mapping[str, Sequence[Outcome]],
        primary: str = PRIMARY_TEST_MODEL,
    ) -> None:
        self.primary = primary
        self._remaining: dict[str, list[Outcome]] = {
            name: list(outcomes) for name, outcomes in script.items()
        }
        self.calls: list[str] = []
        self.readers: list[FakeReader] = []

    def __call__(self, model: str | None) -> FakeReader:
        name = model if model is not None else self.primary
        self.calls.append(name)
        queue = self._remaining.get(name)
        if not queue:
            raise AssertionError(f"Unscripted reader call for model {name!r}")
        outcome = queue.pop(0)
        if isinstance(outcome, Exception):
            reader = FakeReader(error=outcome, model=name)
        else:
            reader = FakeReader(page=outcome, model=name)
        self.readers.append(reader)
        return reader
