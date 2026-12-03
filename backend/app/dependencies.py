"""Injectable seams (FastAPI dependencies) for the page-review feature.

Production values live here; tests replace them through
``app.dependency_overrides``.
"""
from __future__ import annotations

import os
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Annotated, Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import Depends, Query
from sqlalchemy.orm import Session, sessionmaker

from app import config, database
from app.config import Settings
from app.services.corrections_logger import CorrectionsLogger
from app.services.image_store import ImageStore, LocalImageStore
from app.services.import_service import ImportRunner, ThreadImportRunner
from app.services.messages import ErrorCode, page_error
from app.services.reader_gateway import ReaderFactory, ReaderGateway, Sleeper

DEFAULT_LIMIT = 50
MAX_LIMIT = 200

_DIGITS = re.compile(r"[0-9]+")


def get_settings() -> Settings:
    """Re-export of ``config.get_settings`` so tests can override one name."""
    return config.get_settings()


SettingsDep = Annotated[Settings, Depends(get_settings)]


def get_image_store(settings: SettingsDep) -> ImageStore:
    return LocalImageStore(settings.page_image_dir)


def get_reader_factory(settings: SettingsDep) -> ReaderFactory:
    """Return a factory ``model -> GeminiReader``.

    ``ghost_reader`` is imported lazily and the model is passed through as
    given (``None`` lets the package resolve its own default), so no model
    literal appears here and no key is needed until a reader is built.
    """
    timeout_s = settings.reader_timeout_seconds

    def factory(model: str | None):
        from ghost_reader import GeminiReader

        return GeminiReader(model=model, timeout_s=timeout_s)

    return factory


def get_sleeper() -> Sleeper:
    return time.sleep


def get_gateway(
    factory: Annotated[ReaderFactory, Depends(get_reader_factory)],
    sleeper: Annotated[Sleeper, Depends(get_sleeper)],
    settings: SettingsDep,
) -> ReaderGateway:
    return ReaderGateway(factory, sleeper, settings)


def get_corrections_logger(settings: SettingsDep) -> CorrectionsLogger:
    return CorrectionsLogger(settings.corrections_dir)


def get_session_factory() -> sessionmaker[Session]:
    return database.SessionLocal


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def get_clock():
    """Return a zero-argument callable giving the current UTC time."""
    return _utc_now


_runner_lock = threading.Lock()
_runner: ThreadImportRunner | None = None


def get_import_runner(
    session_factory: Annotated[sessionmaker[Session], Depends(get_session_factory)],
    store: Annotated[ImageStore, Depends(get_image_store)],
    gateway: Annotated[ReaderGateway, Depends(get_gateway)],
    clock: Annotated[Callable[[], datetime], Depends(get_clock)],
) -> ImportRunner:
    """Return the process-wide ``ThreadImportRunner`` (created on first use)."""
    global _runner
    with _runner_lock:
        if _runner is None:
            _runner = ThreadImportRunner(session_factory, store, gateway, clock)
        return _runner


SHOP_TIMEZONE_ENV_VAR = "SHOP_TIMEZONE"
DEFAULT_SHOP_TIMEZONE = "Asia/Karachi"


def shop_zone() -> ZoneInfo:
    """The shop's time zone from SHOP_TIMEZONE; an unknown name falls back to Karachi."""
    name = os.environ.get(SHOP_TIMEZONE_ENV_VAR, DEFAULT_SHOP_TIMEZONE).strip() or DEFAULT_SHOP_TIMEZONE
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo(DEFAULT_SHOP_TIMEZONE)


def get_today() -> date:
    """Today's date in the shop's time zone, not the server's. Tests override this."""
    return datetime.now(shop_zone()).date()


ExtractorProvider = Callable[[], Any]


def get_extractor_provider(settings: SettingsDep) -> ExtractorProvider:
    """Return a callable yielding a GeminiExtractor, or None when Gemini is off.

    None when ``query_use_gemini`` is false or ``GEMINI_API_KEY`` is unset or
    blank. The key is read here from the environment, never stored on Settings.
    """

    def provider():
        if not settings.query_use_gemini:
            return None
        api_key = os.environ.get("GEMINI_API_KEY", "").strip()
        if not api_key:
            return None
        from app.queries.gemini_extractor import GeminiExtractor

        return GeminiExtractor(
            api_key,
            settings.gemini_query_model,
            settings.query_gemini_timeout_seconds,
        )

    return provider


@dataclass(frozen=True)
class Pagination:
    limit: int
    offset: int


def _parse(raw: str | None, default: int, minimum: int, maximum: int | None) -> int:
    if raw is None:
        return default
    if not _DIGITS.fullmatch(raw):
        raise page_error(422, ErrorCode.INVALID_PAGINATION)
    value = int(raw)
    if value < minimum or (maximum is not None and value > maximum):
        raise page_error(422, ErrorCode.INVALID_PAGINATION)
    return value


def get_pagination(
    limit: Annotated[str | None, Query()] = None,
    offset: Annotated[str | None, Query()] = None,
) -> Pagination:
    """Parse ``limit`` (1..200, default 50) and ``offset`` (>= 0, default 0).

    Values arrive as raw strings so ``1.5``, ``abc``, ``-1`` and an empty
    value all raise ``INVALID_PAGINATION`` (422) instead of a generic error.
    """
    return Pagination(
        limit=_parse(limit, DEFAULT_LIMIT, 1, MAX_LIMIT),
        offset=_parse(offset, 0, 0, None),
    )
