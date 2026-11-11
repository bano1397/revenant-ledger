"""Page-review settings (read from the environment) and configuration constants."""
from __future__ import annotations

import logging
import math
import os
import re
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

BACKEND_DIR = Path(__file__).resolve().parent.parent

# --- Constants -------------------------------------------------------------

MAX_IMAGE_BYTES = 10_485_760  # equals ghost_reader.images.MAX_IMAGE_BYTES
MAX_IMPORT_FILES = 30
MAX_IMPORT_BYTES = 104_857_600
MATCH_MIN_SCORE = 80
MATCH_AMBIGUITY_MARGIN = 10
MATCH_MAX_CANDIDATES = 5
GAP_THRESHOLD_DAYS = 60
STALE_READING_MINUTES = 10
CROP_PADDING_FRACTION = 0.02
CROP_MIN_PIXELS = 32
CROP_MAX_LONG_SIDE = 1600
MAX_AMOUNT_PAISA = 999_999_999_999
RETRY_AFTER_SECONDS = 60
BODY_SLACK_BYTES = 1_048_576

DEFAULT_BUSY_RETRIES = 2
MAX_BUSY_RETRIES = 2
DEFAULT_BUSY_BACKOFF_SECONDS: tuple[float, ...] = (2.0, 6.0)
DEFAULT_READER_TIMEOUT_SECONDS = 60.0
DEFAULT_COUNTRY_CODE = "92"
DEFAULT_QUERY_GEMINI_TIMEOUT_SECONDS = 5.0


# --- Settings --------------------------------------------------------------


@dataclass(frozen=True)
class Settings:
    page_image_dir: Path
    corrections_dir: Path
    fallback_model: str | None
    busy_retries: int
    busy_backoff_seconds: tuple[float, ...]
    reader_timeout_seconds: float
    recover_on_startup: bool
    # reminders-and-voice (defaults keep older constructors working)
    default_country_code: str = DEFAULT_COUNTRY_CODE
    query_use_gemini: bool = True
    query_gemini_timeout_seconds: float = DEFAULT_QUERY_GEMINI_TIMEOUT_SECONDS
    gemini_query_model: str | None = None


def _warn(name: str) -> None:
    # Names the variable only, never its value.
    logger.warning("Invalid value for %s; using the default.", name)


def _raw(name: str) -> str | None:
    value = os.environ.get(name)
    if value is None or not value.strip():
        return None
    return value.strip()


def _path(name: str, default: Path) -> Path:
    raw = _raw(name)
    return Path(raw) if raw else default


def _finite_float(text: str) -> float | None:
    try:
        number = float(text)
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def _busy_retries() -> int:
    raw = _raw("READER_BUSY_RETRIES")
    if raw is None:
        return DEFAULT_BUSY_RETRIES
    try:
        value = int(raw)
    except ValueError:
        _warn("READER_BUSY_RETRIES")
        return DEFAULT_BUSY_RETRIES
    return max(0, min(MAX_BUSY_RETRIES, value))


def _busy_backoff() -> tuple[float, ...]:
    raw = _raw("READER_BUSY_BACKOFF_SECONDS")
    if raw is None:
        return DEFAULT_BUSY_BACKOFF_SECONDS
    values: list[float] = []
    for part in raw.split(","):
        number = _finite_float(part.strip())
        if number is None or number < 0:
            _warn("READER_BUSY_BACKOFF_SECONDS")
            return DEFAULT_BUSY_BACKOFF_SECONDS
        values.append(number)
    return tuple(values)


def _timeout() -> float:
    raw = _raw("READER_TIMEOUT_SECONDS")
    if raw is None:
        return DEFAULT_READER_TIMEOUT_SECONDS
    number = _finite_float(raw)
    if number is None or number <= 0:
        _warn("READER_TIMEOUT_SECONDS")
        return DEFAULT_READER_TIMEOUT_SECONDS
    return number


def _recover_on_startup() -> bool:
    raw = _raw("PAGE_REVIEW_RECOVER_ON_STARTUP")
    if raw is None:
        return True
    lowered = raw.lower()
    if lowered in {"true", "1", "yes", "on"}:
        return True
    if lowered in {"false", "0", "no", "off"}:
        return False
    _warn("PAGE_REVIEW_RECOVER_ON_STARTUP")
    return True


def _default_country_code() -> str:
    raw = _raw("DEFAULT_COUNTRY_CODE")
    if raw is None:
        return DEFAULT_COUNTRY_CODE
    if re.fullmatch(r"[1-9][0-9]{0,2}", raw) is None:
        _warn("DEFAULT_COUNTRY_CODE")
        return DEFAULT_COUNTRY_CODE
    return raw


def _query_use_gemini() -> bool:
    raw = _raw("QUERY_USE_GEMINI")
    if raw is None:
        return True
    lowered = raw.lower()
    if lowered in {"true", "1", "yes", "on"}:
        return True
    if lowered in {"false", "0", "no", "off"}:
        return False
    _warn("QUERY_USE_GEMINI")
    return True


def _query_timeout() -> float:
    raw = _raw("QUERY_GEMINI_TIMEOUT_SECONDS")
    if raw is None:
        return DEFAULT_QUERY_GEMINI_TIMEOUT_SECONDS
    number = _finite_float(raw)
    if number is None or number <= 0:
        _warn("QUERY_GEMINI_TIMEOUT_SECONDS")
        return DEFAULT_QUERY_GEMINI_TIMEOUT_SECONDS
    return number


def get_settings() -> Settings:
    """Read settings from os.environ on every call (not cached)."""
    return Settings(
        page_image_dir=_path("PAGE_IMAGE_DIR", BACKEND_DIR / "page_images"),
        corrections_dir=_path("CORRECTIONS_DIR", BACKEND_DIR / "corrections"),
        fallback_model=_raw("GHOST_READER_FALLBACK_MODEL"),
        busy_retries=_busy_retries(),
        busy_backoff_seconds=_busy_backoff(),
        reader_timeout_seconds=_timeout(),
        recover_on_startup=_recover_on_startup(),
        default_country_code=_default_country_code(),
        query_use_gemini=_query_use_gemini(),
        query_gemini_timeout_seconds=_query_timeout(),
        gemini_query_model=_raw("GEMINI_QUERY_MODEL"),
    )


def backoff_for_retry(settings: Settings, retry_number: int) -> float:
    """Wait before retry `retry_number` (1-based); the last value repeats."""
    values = settings.busy_backoff_seconds
    if not values:
        return 0.0
    return values[min(max(retry_number, 1), len(values)) - 1]
