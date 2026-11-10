"""Reader_Gateway: retry, fallback and error mapping around ghost_reader.read_page.

The gateway reads only ``exc.kind`` (and ``ImageError.code``). It never reads,
logs or returns ``message`` or ``details`` of any exception, because those may
echo provider text. It logs kind, attempts and models_tried only.
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass

from ghost_reader import (
    ConfigError,
    ImageError,
    PageReader,
    ReadError,
    ReadResult,
    RegisterSchema,
    read_page,
)

from app.config import RETRY_AFTER_SECONDS, Settings, backoff_for_retry
from app.services.messages import ErrorCode

logger = logging.getLogger(__name__)

ReaderFactory = Callable[[str | None], PageReader]
Sleeper = Callable[[float], None]

DEFAULT_MODEL_NAME = "default"
KIND_CONFIG = "config"
KIND_IMAGE = "image"


@dataclass(frozen=True)
class ReadSuccess:
    result: ReadResult
    model_used: str
    fallback_used: bool
    models_tried: list[str]
    attempts: int


@dataclass(frozen=True)
class ReadFailure:
    error_code: ErrorCode
    http_status: int
    retry_after_seconds: int | None
    kind: str
    models_tried: list[str]
    attempts: int
    fallback_used: bool = False
    model_used: None = None


@dataclass(frozen=True)
class ErrorRow:
    http_status: int
    error_code: ErrorCode
    retry_after_seconds: int | None


_R = RETRY_AFTER_SECONDS

# Single source of truth: ReadError.kind (or "config") -> HTTP status, code, Retry-After.
ERROR_TABLE: dict[str, ErrorRow] = {
    "busy": ErrorRow(503, ErrorCode.READER_BUSY, _R),
    "rate_limit": ErrorRow(429, ErrorCode.READER_RATE_LIMITED, _R),
    "timeout": ErrorRow(504, ErrorCode.READER_TIMEOUT, _R),
    "model_unavailable": ErrorRow(503, ErrorCode.READER_MODEL_UNAVAILABLE, None),
    "network": ErrorRow(502, ErrorCode.READER_UNREACHABLE, _R),
    "invalid_response": ErrorRow(502, ErrorCode.READER_INVALID_RESPONSE, None),
    "too_many_rows": ErrorRow(422, ErrorCode.READER_TOO_MANY_ROWS, None),
    "authentication": ErrorRow(503, ErrorCode.READER_NOT_CONFIGURED, None),
    KIND_CONFIG: ErrorRow(503, ErrorCode.READER_NOT_CONFIGURED, None),
}

UNKNOWN_KIND_ROW = ErrorRow(502, ErrorCode.READER_UNREACHABLE, _R)

# ImageError.code -> row. An unknown image code is treated as undecodable.
IMAGE_ERROR_TABLE: dict[str, ErrorRow] = {
    "empty": ErrorRow(422, ErrorCode.IMAGE_EMPTY, None),
    "too_large": ErrorRow(413, ErrorCode.IMAGE_TOO_LARGE, None),
    "unsupported_format": ErrorRow(422, ErrorCode.IMAGE_UNSUPPORTED_FORMAT, None),
    "undecodable": ErrorRow(422, ErrorCode.IMAGE_UNDECODABLE, None),
}
UNKNOWN_IMAGE_ROW = IMAGE_ERROR_TABLE["undecodable"]


def _model_name(reader: object) -> str:
    name = getattr(reader, "model", None)
    if isinstance(name, str) and name.strip():
        return name.strip()
    return DEFAULT_MODEL_NAME


def _failure(
    exc: Exception, tried: list[str], attempts: int
) -> ReadFailure:
    """Map an exception to a ReadFailure using only its type, kind or code."""
    if isinstance(exc, ReadError):
        kind = exc.kind if isinstance(exc.kind, str) else "read_error"
        row = ERROR_TABLE.get(kind, UNKNOWN_KIND_ROW)
    elif isinstance(exc, ImageError):
        kind = KIND_IMAGE
        row = IMAGE_ERROR_TABLE.get(exc.code, UNKNOWN_IMAGE_ROW)
    else:
        kind = KIND_CONFIG
        row = ERROR_TABLE[KIND_CONFIG]
    logger.warning(
        "reader failed: kind=%s attempts=%d models_tried=%s", kind, attempts, tried
    )
    return ReadFailure(
        error_code=row.error_code,
        http_status=row.http_status,
        retry_after_seconds=row.retry_after_seconds,
        kind=kind,
        models_tried=list(tried),
        attempts=attempts,
    )


class ReaderGateway:
    def __init__(
        self, factory: ReaderFactory, sleeper: Sleeper, settings: Settings
    ) -> None:
        self._factory = factory
        self._sleeper = sleeper
        self._settings = settings

    def read(
        self, image: bytes, schema: RegisterSchema, year: int | None
    ) -> ReadSuccess | ReadFailure:
        cfg = self._settings
        tried: list[str] = []
        attempts = 0
        retries_used = 0
        primary_name: str | None = None
        last: Exception | None = None

        # Primary model: at most 1 + busy_retries attempts. Only busy is retried;
        # model_unavailable ends the primary loop at any attempt.
        while True:
            try:
                reader = self._factory(None)
            except ConfigError as exc:
                return _failure(exc, tried, attempts)
            name = _model_name(reader)
            if primary_name is None:
                primary_name = name
                tried.append(name)
            attempts += 1
            try:
                result = read_page(image, schema, reader, year)
                return ReadSuccess(result, result.model or name, False, tried, attempts)
            except ReadError as exc:
                last = exc
                if exc.kind == "busy" and retries_used < cfg.busy_retries:
                    retries_used += 1
                    self._sleeper(backoff_for_retry(cfg, retries_used))
                    continue
                break
            except (ImageError, ConfigError) as exc:
                return _failure(exc, tried, attempts)

        # Single fallback attempt: after busy (retries used up) or model_unavailable.
        fallback = (cfg.fallback_model or "").strip()
        if (
            isinstance(last, ReadError)
            and last.kind in ("busy", "model_unavailable")
            and fallback
            and fallback != (primary_name or "").strip()
        ):
            tried.append(fallback)
            attempts += 1
            try:
                result = read_page(image, schema, self._factory(fallback), year)
                return ReadSuccess(result, result.model or fallback, True, tried, attempts)
            except (ReadError, ImageError, ConfigError):
                pass  # the last primary error wins; the fallback failure is not surfaced

        assert last is not None
        return _failure(last, tried, attempts)
