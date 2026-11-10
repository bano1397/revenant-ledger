"""Providers and fixtures for the clock and the import runner (task 16.5)."""
from datetime import timedelta

from app import dependencies as deps
from app.main import app
from app.services.import_service import InlineImportRunner, ManualImportRunner, ThreadImportRunner


def test_get_clock_returns_utc_now():
    assert deps.get_clock()().tzinfo is not None


def test_get_import_runner_is_process_wide(session_factory, image_store, gateway, stepping_clock, monkeypatch):
    monkeypatch.setattr(deps, "_runner", None)
    first = deps.get_import_runner(session_factory, image_store, gateway, stepping_clock)
    second = deps.get_import_runner(session_factory, image_store, gateway, stepping_clock)
    assert isinstance(first, ThreadImportRunner) and first is second


def test_stepping_clock_steps_and_advances(stepping_clock):
    a, b = stepping_clock(), stepping_clock()
    assert b - a == timedelta(seconds=1)
    stepping_clock.advance(timedelta(minutes=5))
    assert stepping_clock() - b > timedelta(minutes=5)


def test_runner_fixtures(inline_runner, manual_runner):
    assert isinstance(inline_runner, InlineImportRunner)
    assert isinstance(manual_runner, ManualImportRunner)
    manual_runner.kick()
    assert manual_runner.kicks == 1


def test_app_client_overrides_clock_and_runner(app_client):
    assert app.dependency_overrides[deps.get_clock]() is app_client.clock
    assert app.dependency_overrides[deps.get_import_runner]() is app_client.runner
