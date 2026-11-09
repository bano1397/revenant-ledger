"""Shared error helper for consistent `{error_code, message}` API errors."""

from fastapi import HTTPException


def app_error(status_code: int, error_code: str, message: str) -> HTTPException:
    """Build an HTTPException whose detail follows the ErrorResponse shape."""
    return HTTPException(
        status_code=status_code,
        detail={"error_code": error_code, "message": message},
    )
