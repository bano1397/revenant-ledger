"""Synchronous pytest fixtures: fresh in-memory SQLite per test."""
import importlib
import os
import socket

# Must be set before any app module is imported.
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ["CORS_ALLOW_ORIGINS"] = "http://localhost:3000"

import pytest
from hypothesis import settings

# Hypothesis does NOT read pyproject.toml; the effective example count lives here.
# Individual tests must not hard-code max_examples so this profile applies.
# Keep in sync with [tool.hypothesis] max_examples in pyproject.toml (documentation only).
# CI=true loads the smaller "ci" profile so the GitHub Actions job stays fast.
settings.register_profile("ghost-khata", max_examples=500, deadline=None)
settings.register_profile("ci", max_examples=25, deadline=None)
settings.load_profile("ci" if os.environ.get("CI", "").lower() == "true" else "ghost-khata")

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app

try:  # Registers all tables on Base.metadata once models exist (task 2.4).
    importlib.import_module("app.models")
except ImportError:
    pass


class NetworkAccessError(RuntimeError):
    """Raised when a test tries to open a network connection."""


def _describe(address: object) -> str:
    if isinstance(address, tuple) and len(address) >= 2:
        return f"host={address[0]!r} port={address[1]!r}"
    return f"address={address!r}"


@pytest.fixture(autouse=True)
def network_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail any test that tries to open a socket connection."""

    def blocked_connect(self: socket.socket, address: object) -> None:
        raise NetworkAccessError(f"Network access blocked in tests: {_describe(address)}")

    def blocked_create_connection(address: object, *args: object, **kwargs: object) -> None:
        raise NetworkAccessError(f"Network access blocked in tests: {_describe(address)}")

    monkeypatch.setattr(socket.socket, "connect", blocked_connect)
    monkeypatch.setattr(socket, "create_connection", blocked_create_connection)


_SCRUBBED_ENV = (
    "GEMINI_API_KEY",
    "GHOST_READER_MODEL",
    "GHOST_READER_FALLBACK_MODEL",
    "PAGE_IMAGE_DIR",
    "CORRECTIONS_DIR",
    "READER_BUSY_RETRIES",
    "READER_BUSY_BACKOFF_SECONDS",
    "READER_TIMEOUT_SECONDS",
    "DEFAULT_COUNTRY_CODE",
    "QUERY_USE_GEMINI",
    "QUERY_GEMINI_TIMEOUT_SECONDS",
    "GEMINI_QUERY_MODEL",
    "APP_ACCESS_TOKEN",
    "SHOP_TIMEZONE",
)


@pytest.fixture(autouse=True)
def unlimited_reader_rate(monkeypatch: pytest.MonkeyPatch) -> None:
    """Most tests upload many pages; tests of the limit install their own limiter."""
    from app import rate_limit

    monkeypatch.setattr(rate_limit, "_reader_limiter", rate_limit.SlidingWindowLimiter(10**9))


@pytest.fixture(autouse=True)
def scrub_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Remove reader/page-review variables so tests never see real settings or keys."""
    for name in _SCRUBBED_ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("PAGE_REVIEW_RECOVER_ON_STARTUP", "false")


@pytest.fixture
def db():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture
def client(db):
    def _override_get_db():
        yield db

    app.dependency_overrides[get_db] = _override_get_db
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


# --- page-review fixtures (task 12.3) -------------------------------------------------
from dataclasses import dataclass  # noqa: E402
from datetime import datetime, timedelta, timezone  # noqa: E402
from pathlib import Path  # noqa: E402

from app import dependencies as deps  # noqa: E402
from app.config import Settings  # noqa: E402
from app.services.corrections_logger import CorrectionsLogger  # noqa: E402
from app.services.image_store import LocalImageStore  # noqa: E402
from app.services.import_service import InlineImportRunner, ManualImportRunner  # noqa: E402
from app.services.reader_gateway import ReaderGateway  # noqa: E402
from tests.helpers import FakeReaderFactory, RecordingSleeper, make_settings  # noqa: E402


@dataclass(frozen=True)
class AppClient:
    """A TestClient plus the fakes wired behind its dependency overrides."""

    client: TestClient
    factory: FakeReaderFactory
    sleeper: RecordingSleeper
    store: LocalImageStore
    settings: Settings
    corrections_logger: CorrectionsLogger
    session_factory: sessionmaker
    db: object
    clock: "SteppingClock"  # defined below; quoted for Python 3.12
    runner: object

    def __getattr__(self, name: str):
        # Delegate HTTP verbs (get, post, patch, ...) to the TestClient.
        return getattr(self.client, name)


@pytest.fixture
def app_settings(tmp_path: Path) -> Settings:
    """Settings whose image and corrections directories live under tmp_path."""
    return make_settings(tmp_path)


@pytest.fixture
def reader_factory() -> FakeReaderFactory:
    """Empty-script FakeReaderFactory; tests script outcomes per model as needed."""
    return FakeReaderFactory({})


@pytest.fixture
def sleeper() -> RecordingSleeper:
    return RecordingSleeper()


class SteppingClock:
    """Deterministic clock: each call returns the current time; ``advance`` moves it."""

    def __init__(self, start: datetime | None = None, step: timedelta | None = None) -> None:
        self.now = start or datetime(2025, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
        self.step = step or timedelta(seconds=1)

    def __call__(self) -> datetime:
        value = self.now
        self.now = value + self.step
        return value

    def advance(self, delta: timedelta) -> None:
        self.now = self.now + delta


@pytest.fixture
def stepping_clock() -> SteppingClock:
    return SteppingClock()


@pytest.fixture
def session_factory(db) -> sessionmaker:
    return sessionmaker(bind=db.get_bind(), expire_on_commit=False)


@pytest.fixture
def gateway(reader_factory, sleeper, app_settings) -> ReaderGateway:
    return ReaderGateway(reader_factory, sleeper, app_settings)


@pytest.fixture
def image_store(app_settings) -> LocalImageStore:
    return LocalImageStore(app_settings.page_image_dir)


@pytest.fixture
def inline_runner(session_factory, image_store, gateway, stepping_clock) -> InlineImportRunner:
    """Drain runs in the calling thread on each ``kick()``."""
    return InlineImportRunner(session_factory, image_store, gateway, stepping_clock)


@pytest.fixture
def manual_runner(session_factory, image_store, gateway, stepping_clock) -> ManualImportRunner:
    """Records kicks; the test calls ``drain()`` itself."""
    return ManualImportRunner(session_factory, image_store, gateway, stepping_clock)


@pytest.fixture
def app_client(
    db, app_settings, reader_factory, sleeper, session_factory, image_store,
    stepping_clock, inline_runner,
):
    """TestClient with every page-review seam overridden to temp dirs and fakes.

    Exposes ``factory``, ``sleeper``, ``store``, ``settings``, ``corrections_logger``,
    ``session_factory``, ``db``, ``clock`` and ``runner`` (inline by default) as
    attributes; other attributes go to the client. Tests may override
    ``deps.get_import_runner`` with ``manual_runner`` themselves.
    """
    store = image_store
    logger = CorrectionsLogger(app_settings.corrections_dir)

    def _override_get_db():
        yield db

    overrides = {
        get_db: _override_get_db,
        deps.get_settings: lambda: app_settings,
        deps.get_image_store: lambda: store,
        deps.get_reader_factory: lambda: reader_factory,
        deps.get_sleeper: lambda: sleeper,
        deps.get_corrections_logger: lambda: logger,
        deps.get_session_factory: lambda: session_factory,
        deps.get_clock: lambda: stepping_clock,
        deps.get_import_runner: lambda: inline_runner,
    }
    app.dependency_overrides.update(overrides)
    try:
        yield AppClient(
            client=TestClient(app),
            factory=reader_factory,
            sleeper=sleeper,
            store=store,
            settings=app_settings,
            corrections_logger=logger,
            session_factory=session_factory,
            db=db,
            clock=stepping_clock,
            runner=inline_runner,
        )
    finally:
        for dependency in overrides:
            app.dependency_overrides.pop(dependency, None)


# --- reminders-and-voice fixtures (task 5.1) ------------------------------------------
from datetime import date  # noqa: E402

REMINDER_TODAY = date(2026, 6, 15)


class ProviderHolder:
    """Mutable extractor provider; ``None`` extractor means Gemini unavailable.

    Defaults to a ``FakeExtractorProvider`` with no extractor; tests may assign any
    callable returning an extractor or ``None`` to ``extractor_provider``.
    """

    def __init__(self) -> None:
        from tests.helpers.extractors import FakeExtractorProvider

        self.extractor_provider = FakeExtractorProvider(None)

    def __call__(self):
        return self.extractor_provider()


@dataclass(frozen=True)
class ReminderClient:
    """``app_client`` plus a fixed clock date and a swappable extractor provider."""

    app: AppClient
    today: date
    provider: ProviderHolder

    def __getattr__(self, name: str):
        return getattr(self.app, name)


@pytest.fixture
def reminder_client(app_client):
    """app_client with ``get_today`` fixed and ``get_extractor_provider`` overridden."""
    holder = ProviderHolder()
    overrides = {
        deps.get_today: lambda: REMINDER_TODAY,
        deps.get_extractor_provider: lambda: holder,
    }
    app.dependency_overrides.update(overrides)
    try:
        yield ReminderClient(app=app_client, today=REMINDER_TODAY, provider=holder)
    finally:
        for dependency in overrides:
            app.dependency_overrides.pop(dependency, None)
