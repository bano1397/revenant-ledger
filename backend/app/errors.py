"""Shared error helper for consistent `{error_code, message}` API errors."""

from typing import Any

from fastapi import HTTPException


def app_error(
    status_code: int,
    error_code: str,
    message: str,
    *,
    extra: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> HTTPException:
    """Build an HTTPException whose detail follows the ErrorResponse shape.

    `extra` keys are merged into `detail` (never overriding `error_code` or
    `message`); `headers` is passed to the HTTPException.
    """
    detail: dict[str, Any] = {"error_code": error_code, "message": message}
    if extra:
        for key, value in extra.items():
            detail.setdefault(key, value)
    return HTTPException(status_code=status_code, detail=detail, headers=headers)
