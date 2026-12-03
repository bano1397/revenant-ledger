"""FastAPI application entry point for ledger-core."""

import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import dependencies
from app.access import TOKEN_HEADER, AccessTokenMiddleware
from app.config import BODY_SLACK_BYTES, MAX_IMAGE_BYTES, MAX_IMPORT_BYTES
from app.middleware import BodySizeLimitMiddleware, MediaTypeGuardMiddleware
from app.services import import_service
from app.routers import (
    audit,
    balances,
    customers,
    entries,
    imports,
    matches,
    pages,
    queries,
    reminder_settings,
    reminders,
    summary,
)

logger = logging.getLogger("ghost_khata")

@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Startup recovery of interrupted page reads; never blocks startup."""
    try:
        settings = dependencies.get_settings()
        if settings.recover_on_startup:
            session_factory = dependencies.get_session_factory()
            import_service.recover(session_factory)
            runner = dependencies.get_import_runner(
                session_factory,
                dependencies.get_image_store(settings),
                dependencies.get_gateway(
                    dependencies.get_reader_factory(settings),
                    dependencies.get_sleeper(),
                    settings,
                ),
                dependencies.get_clock(),
            )
            runner.kick()
    except Exception as exc:  # a missing schema or config only logs
        logger.warning("startup recovery skipped: %s", type(exc).__name__)
    yield


app = FastAPI(
    title="Revenant Ledger API",
    description="Revenant Ledger — brings dead paper khata registers back to life.",
    lifespan=lifespan,
)
app.add_middleware(
    BodySizeLimitMiddleware,
    max_image_bytes=MAX_IMAGE_BYTES,
    max_import_bytes=MAX_IMPORT_BYTES,
    slack_bytes=BODY_SLACK_BYTES,
)
app.add_middleware(MediaTypeGuardMiddleware)
# Before CORS is added, so a 401 still carries CORS headers.
app.add_middleware(AccessTokenMiddleware)


@app.get("/health", include_in_schema=False)
def health() -> dict[str, bool]:
    """Liveness check for the host; needs no access token and touches no database."""
    return {"ok": True}


app.include_router(pages.router)
app.include_router(imports.router)
app.include_router(matches.router)
app.include_router(customers.router)
app.include_router(entries.router)
app.include_router(balances.router)
app.include_router(summary.router)
app.include_router(audit.router)
app.include_router(reminder_settings.router)
app.include_router(reminders.router)
app.include_router(queries.router)


def parse_cors_origins(raw: str | None) -> list[str]:
    """Comma separated origins; unset means the local frontend, empty means none.

    A wildcard ``*`` is refused: the API holds private ledger data, so every
    allowed frontend origin must be named.
    """
    if raw is None:
        raw = "http://localhost:3000"
    origins = [o.strip() for o in raw.split(",") if o.strip()]
    if "*" in origins:
        raise ValueError("CORS_ALLOW_ORIGINS must list origins by name; '*' is not allowed")
    return origins


def add_cors(target: FastAPI, raw: str | None) -> None:
    target.add_middleware(
        CORSMiddleware,
        allow_origins=parse_cors_origins(raw),
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", TOKEN_HEADER],
        expose_headers=["Content-Disposition", "Content-Type"],
    )


_PASS_THROUGH_KEYS = (
    "message_ur",
    "page_id",
    "retry_after_seconds",
    "missing_fields",
    "rejected_files",
    "reminder_id",
    "balance_paisa",
)
_PAGE_REVIEW_PREFIXES = ("/pages", "/imports", "/customer-matches")


def _error_body(
    error_code: str, message: str, extra: dict[str, Any] | None = None
) -> dict[str, Any]:
    body: dict[str, Any] = {"error_code": error_code, "message": message}
    if extra:
        for key in _PASS_THROUGH_KEYS:
            if key in extra and extra[key] is not None:
                body[key] = extra[key]
    return body


def _catalog_message_ur(error_code: str) -> str | None:
    """Urdu text for a code, or None when the catalog is unavailable or lacks it."""
    try:
        from app.services.messages import CATALOG
    except ImportError:
        return None
    for code, message in CATALOG.items():
        if str(code) == error_code:
            return message.ur
    return None


def _generic_code(status_code: int) -> str:
    try:
        return HTTPStatus(status_code).name  # e.g. NOT_FOUND
    except ValueError:
        return "HTTP_ERROR"


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(
    request: Request, exc: StarletteHTTPException
) -> JSONResponse:
    detail = exc.detail
    if (
        isinstance(detail, dict)
        and isinstance(detail.get("error_code"), str)
        and isinstance(detail.get("message"), str)
    ):
        body = _error_body(detail["error_code"], detail["message"], detail)
    else:
        message = detail if isinstance(detail, str) else "Request failed"
        body = _error_body(_generic_code(exc.status_code), message)
    return JSONResponse(status_code=exc.status_code, content=body, headers=exc.headers)


def _is_money_field(loc: tuple[Any, ...]) -> bool:
    return bool(loc) and isinstance(loc[-1], str) and loc[-1].endswith("paisa")


def _field_name(loc: tuple[Any, ...]) -> str:
    parts = [str(p) for p in loc if p not in ("body", "query", "path")]
    return ".".join(parts) or "request"


def _classify(err: dict[str, Any]) -> tuple[str, str]:
    """Map one pydantic error to (error_code, English message). Never echoes input."""
    loc = tuple(err.get("loc", ()))
    kind = str(err.get("type", ""))
    field = _field_name(loc)

    if kind == "missing":
        return "MISSING_REQUIRED_FIELD", f"Required field '{field}' is missing"
    if _is_money_field(loc):
        if kind == "int_from_float" or isinstance(err.get("input"), float):
            return "FLOAT_MONEY_VALUE", f"Field '{field}' must be an integer number of paisa, not a decimal"
        return "INVALID_AMOUNT", f"Field '{field}' must be a positive integer number of paisa"
    if kind == "extra_forbidden":
        # An unknown key is never a bad date, even if its name contains "date".
        return "VALIDATION_ERROR", f"Field '{field}' is not allowed"
    if "date" in field:
        return "INVALID_DATE_FORMAT", f"Field '{field}' must be a date in YYYY-MM-DD format"
    if "month" in field:
        return "INVALID_MONTH_FORMAT", f"Field '{field}' is invalid"
    return "VALIDATION_ERROR", f"Field '{field}' is invalid"


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    errors = exc.errors()
    if errors:
        code, message = _classify(errors[0])
    else:
        code, message = "VALIDATION_ERROR", "Request validation failed"
    extra: dict[str, Any] | None = None
    if request.url.path.startswith(_PAGE_REVIEW_PREFIXES):
        message_ur = _catalog_message_ur(code)
        if message_ur is not None:
            extra = {"message_ur": message_ur}
    return JSONResponse(status_code=422, content=_error_body(code, message, extra))


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.error("Unhandled error on %s %s", request.method, request.url.path, exc_info=exc)
    return JSONResponse(
        status_code=500,
        content=_error_body("INTERNAL_ERROR", "Internal server error"),
    )


# Added last so CORS is the outermost middleware: 413/415 responses carry CORS headers too.
add_cors(app, os.environ.get("CORS_ALLOW_ORIGINS"))
