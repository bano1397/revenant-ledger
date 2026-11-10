"""Smoke test: the app_client fixture wires every seam to temp dirs and fakes."""
from app import dependencies as deps
from app.main import app
from app.services.image_store import LocalImageStore
from tests.helpers import FakeReaderFactory, RecordingSleeper


def test_app_client_overrides_all_seams(app_client, tmp_path):
    for dependency in (
        deps.get_settings,
        deps.get_image_store,
        deps.get_reader_factory,
        deps.get_sleeper,
        deps.get_corrections_logger,
        deps.get_session_factory,
    ):
        assert dependency in app.dependency_overrides
    assert isinstance(app_client.factory, FakeReaderFactory)
    assert isinstance(app_client.sleeper, RecordingSleeper)
    assert isinstance(app_client.store, LocalImageStore)
    assert str(app_client.settings.page_image_dir).startswith(str(tmp_path))
    assert str(app_client.settings.corrections_dir).startswith(str(tmp_path))
    assert app_client.get("/openapi.json").status_code == 200


def test_app_client_overrides_removed_after_test():
    assert deps.get_settings not in app.dependency_overrides
