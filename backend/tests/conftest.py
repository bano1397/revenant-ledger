"""Synchronous pytest fixtures: fresh in-memory SQLite per test."""
import importlib
import os

# Must be set before any app module is imported.
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

import pytest
from hypothesis import settings

# Hypothesis does NOT read pyproject.toml; the effective example count lives here.
# Individual tests must not hard-code max_examples so this profile applies.
# Keep in sync with [tool.hypothesis] max_examples in pyproject.toml (documentation only).
settings.register_profile("ghost-khata", max_examples=500, deadline=None)
settings.load_profile("ghost-khata")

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
