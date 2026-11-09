"""FastAPI application entry point for ledger-core."""

import logging
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.routers import audit, balances, customers, entries, summary

logger = logging.getLogger("ghost_khata")

app = FastAPI(title="Ghost Khata ledger-core")
app.include_router(customers.router)
app.include_router(entries.router)
app.include_router(balances.router)
app.include_router(summary.router)
app.include_router(audit.router)


def _error_body(error_code: str, message: str) -> dict[str, str]:
    return {"error_code": error_code, "message": message}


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
        body = _error_body(detail["error_code"], detail["message"])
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
    return JSONResponse(status_code=422, content=_error_body(code, message))


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.error("Unhandled error on %s %s", request.method, request.url.path, exc_info=exc)
    return JSONResponse(
        status_code=500,
        content=_error_body("INTERNAL_ERROR", "Internal server error"),
    )
