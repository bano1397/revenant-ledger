"""Synchronous SQLAlchemy engine, session factory and FastAPI dependency."""
import os
from typing import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

# e.g. sqlite:///./dev.db or postgresql+psycopg2://...
DATABASE_URL: str = os.environ.get("DATABASE_URL", "sqlite:///./dev.db")

_connect_args: dict = (
    {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
)

engine = create_engine(DATABASE_URL, echo=False, connect_args=_connect_args)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
