"""Alembic migration tests on file-backed SQLite under pytest tmp_path.

Requirements: 9.14
"""
from __future__ import annotations

from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text

import app.models  # noqa: F401  (registers tables on Base.metadata)
from app.database import Base

BACKEND_DIR = Path(__file__).resolve().parents[1]
INITIAL_REVISION = "d376991b72f7"
OLD_TABLES = {"audit_records", "customers", "customer_aliases", "entries"}
NEW_TABLES = {"import_batches", "pages", "page_rows", "audit_reports"}
PAGE_REVIEW_REVISION = "5f9913f07bfa"
REMINDER_TABLES = {"reminder_settings", "reminders"}


@pytest.fixture
def db_url(tmp_path, monkeypatch) -> str:
    url = f"sqlite:///{tmp_path / 'migration.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    return url


@pytest.fixture
def cfg() -> Config:
    return Config(str(BACKEND_DIR / "alembic.ini"))


def _tables(url: str) -> set[str]:
    engine = create_engine(url)
    try:
        return set(inspect(engine).get_table_names()) - {"alembic_version"}
    finally:
        engine.dispose()


def test_upgrade_head_creates_all_tables(db_url, cfg):
    command.upgrade(cfg, "head")
    assert _tables(db_url) == OLD_TABLES | NEW_TABLES | REMINDER_TABLES


def test_upgrade_keeps_existing_data_and_new_tables_are_empty(db_url, cfg):
    command.upgrade(cfg, INITIAL_REVISION)
    engine = create_engine(db_url)
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO customers (id, name, created_at, deleted) "
                "VALUES ('c1', 'Ali', '2025-01-01 00:00:00', 0)"
            )
        )
        conn.execute(
            text(
                "INSERT INTO entries (id, customer_id, amount_paisa, entry_type, entry_date, "
                "source, status, deleted, created_at) "
                "VALUES ('e1', 'c1', 5000, 'udhaar', '2025-01-02', 'manual', 'confirmed', 0, "
                "'2025-01-02 00:00:00')"
            )
        )
    engine.dispose()

    command.upgrade(cfg, "head")

    engine = create_engine(db_url)
    try:
        with engine.connect() as conn:
            assert conn.execute(text("SELECT name FROM customers")).scalars().all() == ["Ali"]
            row = conn.execute(text("SELECT amount_paisa, status FROM entries WHERE id='e1'")).one()
            assert tuple(row) == (5000, "confirmed")
            for table in NEW_TABLES:
                assert conn.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar_one() == 0
    finally:
        engine.dispose()


def test_downgrade_removes_only_new_tables_and_upgrade_works_again(db_url, cfg):
    command.upgrade(cfg, "head")
    command.downgrade(cfg, INITIAL_REVISION)
    assert _tables(db_url) == OLD_TABLES
    command.upgrade(cfg, "head")
    assert _tables(db_url) == OLD_TABLES | NEW_TABLES | REMINDER_TABLES


def test_reminders_upgrade_keeps_existing_rows_and_downgrade_drops_only_its_tables(db_url, cfg):
    command.upgrade(cfg, PAGE_REVIEW_REVISION)
    engine = create_engine(db_url)
    with engine.begin() as conn:
        conn.execute(text(
            "INSERT INTO customers (id, name, created_at, deleted) "
            "VALUES ('c1', 'Ali', '2025-01-01 00:00:00', 0)"))
        conn.execute(text(
            "INSERT INTO entries (id, customer_id, amount_paisa, entry_type, entry_date, "
            "source, status, deleted, created_at) "
            "VALUES ('e1', 'c1', 5000, 'udhaar', '2025-01-02', 'manual', 'confirmed', 0, "
            "'2025-01-02 00:00:00')"))
        conn.execute(text(
            "INSERT INTO import_batches (id, submitted_count, rejected_files, created_at) "
            "VALUES ('b1', 1, '[]', '2025-01-01 00:00:00')"))
    engine.dispose()

    command.upgrade(cfg, "head")
    assert _tables(db_url) == OLD_TABLES | NEW_TABLES | REMINDER_TABLES
    engine = create_engine(db_url)
    try:
        with engine.connect() as conn:
            assert conn.execute(text("SELECT name FROM customers")).scalars().all() == ["Ali"]
            assert conn.execute(text("SELECT amount_paisa FROM entries")).scalars().all() == [5000]
            assert conn.execute(text("SELECT id FROM import_batches")).scalars().all() == ["b1"]
            for table in REMINDER_TABLES:
                assert conn.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar_one() == 0
    finally:
        engine.dispose()

    command.downgrade(cfg, PAGE_REVIEW_REVISION)
    assert _tables(db_url) == OLD_TABLES | NEW_TABLES
    engine = create_engine(db_url)
    try:
        with engine.connect() as conn:
            assert conn.execute(text("SELECT name FROM customers")).scalars().all() == ["Ali"]
    finally:
        engine.dispose()


def test_models_and_migrations_have_no_differences(db_url, cfg):
    command.upgrade(cfg, "head")
    engine = create_engine(db_url)
    try:
        with engine.connect() as conn:
            ctx = MigrationContext.configure(conn, opts={"compare_type": True})
            diff = compare_metadata(ctx, Base.metadata)
    finally:
        engine.dispose()
    assert diff == []
