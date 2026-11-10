"""Configuration. The default model name lives here and nowhere else in src/."""

from collections.abc import Mapping

DEFAULT_MODEL = "gemini-3.8-flash"
MODEL_ENV_VAR = "GHOST_READER_MODEL"


def _clean(value: str | None) -> str | None:
    """Return the stripped value, or None if missing or blank."""
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def resolve_model(explicit: str | None, env: Mapping[str, str]) -> str:
    """Pick the model: explicit argument, then GHOST_READER_MODEL, then the default."""
    return _clean(explicit) or _clean(env.get(MODEL_ENV_VAR)) or DEFAULT_MODEL
