"""Shared API schemas."""

from pydantic import BaseModel


class ErrorResponse(BaseModel):
    """Uniform error body returned by every API error."""

    error_code: str
    message: str
