"""Per-example database environment for Hypothesis tests."""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401  (registers tables on Base.metadata)
from app.database import Base, get_db
from app.main import app


@dataclass(frozen=True)
class Env:
    engine: Engine
    session: Session
    session_factory: sessionmaker


@contextmanager
def make_env() -> Iterator[Env]:
    """Fresh in-memory engine and session, with ``get_db`` overridden to it.

    Dependency overrides are restored on exit, so examples never share state.
    """
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    session = factory()

    def _override_get_db() -> Iterator[Session]:
        yield session

    previous = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = _override_get_db
    try:
        yield Env(engine=engine, session=session, session_factory=factory)
    finally:
        if previous is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = previous
        session.close()
        Base.metadata.drop_all(engine)
        engine.dispose()
