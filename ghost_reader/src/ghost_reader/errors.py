"""Error types raised by Ghost Reader."""


class GhostReaderError(Exception):
    """Base class for all Ghost Reader errors."""


class ConfigError(GhostReaderError):
    """Configuration is missing or invalid."""


class ImageError(GhostReaderError):
    """The input image is missing, unreadable or unsupported."""


class ReadError(GhostReaderError):
    """The vision model call failed or returned unusable output."""


class DecisionError(GhostReaderError):
    """A review decision is invalid or cannot be applied."""


class SchemaValidationError(GhostReaderError):
    """A page schema file failed validation."""
