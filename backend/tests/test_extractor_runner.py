import threading

import pytest

from app.queries import extractor_runner
from app.queries.extractor_runner import run_with_timeout


def test_fast_function_returns_value():
    assert run_with_timeout(lambda: 42, 1.0) == 42


def test_exception_propagates():
    def boom():
        raise ValueError("bad")

    with pytest.raises(ValueError):
        run_with_timeout(boom, 1.0)


def test_blocked_function_times_out():
    release = threading.Event()
    try:
        with pytest.raises(TimeoutError):
            run_with_timeout(release.wait, 0.05)
    finally:
        release.set()


def _spy_executor(monkeypatch):
    created = []
    real = extractor_runner.ThreadPoolExecutor

    class Spy(real):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self.shutdown_calls = []
            created.append(self)

        def shutdown(self, wait=True, **k):
            self.shutdown_calls.append(wait)
            return super().shutdown(wait=wait, **k)

    monkeypatch.setattr(extractor_runner, "ThreadPoolExecutor", Spy)
    return created


def test_executor_shut_down_on_success_and_timeout(monkeypatch):
    created = _spy_executor(monkeypatch)
    run_with_timeout(lambda: 1, 1.0)
    release = threading.Event()
    try:
        with pytest.raises(TimeoutError):
            run_with_timeout(release.wait, 0.05)
    finally:
        release.set()
    assert len(created) == 2
    assert all(ex.shutdown_calls == [False] for ex in created)
