"""Error types raised by Ghost Reader."""

from typing import Literal

ReadErrorKind = Literal[
    "timeout",
    "rate_limit",
    "authentication",
    "network",
    "busy",
    "model_unavailable",
    "invalid_response",
    "too_many_rows",
]


class GhostReaderError(Exception):
    """Base class for all Ghost Reader errors."""


class ConfigError(GhostReaderError):
    """Configuration is missing or invalid."""


class ImageError(GhostReaderError):
    """The input image is missing, unreadable or unsupported.

    ``code`` is one of ``empty``, ``too_large``, ``unsupported_format`` or
    ``undecodable``.
    """

    def __init__(self, code: str = "invalid_image", message: str = "") -> None:
        super().__init__(message or code)
        self.code = code
        self.message = message or code


class ReadError(GhostReaderError):
    """The vision model call failed or returned unusable output.

    ``kind`` names the failure: ``timeout``, ``rate_limit``, ``authentication``,
    ``network``, ``busy`` (HTTP 503), ``model_unavailable`` (HTTP 404),
    ``invalid_response`` or ``too_many_rows``.
    """

    def __init__(self, message: str = "", kind: str = "read_error", details: str | None = None) -> None:
        super().__init__(message or kind)
        self.kind = kind
        self.details = details
        self.message = message or kind


class DecisionError(GhostReaderError):
    """A review decision is invalid or cannot be applied.

    ``fields`` lists the offending column names (empty when not field-specific).
    """

    def __init__(self, message: str = "", fields: list[str] | None = None) -> None:
        super().__init__(message or "invalid decision")
        self.message = message or "invalid decision"
        self.fields: list[str] = list(fields or [])


class SchemaValidationError(GhostReaderError):
    """A page schema file failed validation."""
