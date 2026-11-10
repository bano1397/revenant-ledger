"""Error types raised by Ghost Reader."""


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
    """The vision model call failed or returned unusable output."""


class DecisionError(GhostReaderError):
    """A review decision is invalid or cannot be applied."""


class SchemaValidationError(GhostReaderError):
    """A page schema file failed validation."""
