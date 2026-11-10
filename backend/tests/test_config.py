"""Unit tests for app.config (task 3.4)."""
import logging
from pathlib import Path

import pytest

import ghost_reader.images
from app import config
from app.config import BACKEND_DIR, backoff_for_retry, get_settings


def test_defaults():
    s = get_settings()
    assert s.page_image_dir == BACKEND_DIR / "page_images"
    assert s.corrections_dir == BACKEND_DIR / "corrections"
    assert s.fallback_model is None
    assert s.busy_retries == 2
    assert s.busy_backoff_seconds == (2.0, 6.0)
    assert s.reader_timeout_seconds == 60.0
    assert s.recover_on_startup is False  # conftest sets false; default is true below


def test_recover_default_true_when_unset(monkeypatch):
    monkeypatch.delenv("PAGE_REVIEW_RECOVER_ON_STARTUP")
    assert get_settings().recover_on_startup is True


@pytest.mark.parametrize("value", ["", "   ", "\t"])
def test_blank_fallback_model_is_none(monkeypatch, value):
    monkeypatch.setenv("GHOST_READER_FALLBACK_MODEL", value)
    assert get_settings().fallback_model is None


def test_fallback_model_is_stripped(monkeypatch):
    monkeypatch.setenv("GHOST_READER_FALLBACK_MODEL", "  gemini-x  ")
    assert get_settings().fallback_model == "gemini-x"


@pytest.mark.parametrize("raw,expected", [("0", 0), ("1", 1), ("2", 2), ("5", 2), ("-3", 0)])
def test_retries_clamped(monkeypatch, raw, expected):
    monkeypatch.setenv("READER_BUSY_RETRIES", raw)
    assert get_settings().busy_retries == expected


def test_backoff_parsing_and_repeat(monkeypatch):
    monkeypatch.setenv("READER_BUSY_BACKOFF_SECONDS", "1, 3.5")
    s = get_settings()
    assert s.busy_backoff_seconds == (1.0, 3.5)
    assert backoff_for_retry(s, 1) == 1.0
    assert backoff_for_retry(s, 2) == 3.5
    monkeypatch.setenv("READER_BUSY_BACKOFF_SECONDS", "4")
    s = get_settings()
    assert backoff_for_retry(s, 2) == 4.0


@pytest.mark.parametrize(
    "name,value",
    [
        ("READER_BUSY_RETRIES", "secret-xyz"),
        ("READER_BUSY_BACKOFF_SECONDS", "2,secret-xyz"),
        ("READER_TIMEOUT_SECONDS", "secret-xyz"),
        ("PAGE_REVIEW_RECOVER_ON_STARTUP", "secret-xyz"),
    ],
)
def test_invalid_value_falls_back_with_one_warning(monkeypatch, caplog, name, value):
    monkeypatch.setenv(name, value)
    with caplog.at_level(logging.WARNING, logger="app.config"):
        s = get_settings()
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    text = warnings[0].getMessage()
    assert name in text
    assert "secret-xyz" not in text
    assert s.busy_retries == 2
    assert s.busy_backoff_seconds == (2.0, 6.0)
    assert s.reader_timeout_seconds == 60.0


@pytest.mark.parametrize("raw", ["0", "-1", "nan", "inf"])
def test_timeout_must_be_positive_finite(monkeypatch, raw):
    monkeypatch.setenv("READER_TIMEOUT_SECONDS", raw)
    assert get_settings().reader_timeout_seconds == 60.0


def test_dirs_from_env(monkeypatch, tmp_path):
    monkeypatch.setenv("PAGE_IMAGE_DIR", str(tmp_path / "img"))
    monkeypatch.setenv("CORRECTIONS_DIR", str(tmp_path / "cor"))
    s = get_settings()
    assert s.page_image_dir == Path(tmp_path / "img")
    assert s.corrections_dir == Path(tmp_path / "cor")


def test_max_image_bytes_matches_ghost_reader():
    assert config.MAX_IMAGE_BYTES == ghost_reader.images.MAX_IMAGE_BYTES


def test_constants():
    assert config.MAX_IMPORT_FILES == 30
    assert config.MAX_IMPORT_BYTES == 104_857_600
    assert (config.MATCH_MIN_SCORE, config.MATCH_AMBIGUITY_MARGIN, config.MATCH_MAX_CANDIDATES) == (80, 10, 5)
    assert config.GAP_THRESHOLD_DAYS == 60
    assert config.STALE_READING_MINUTES == 10
    assert (config.CROP_PADDING_FRACTION, config.CROP_MIN_PIXELS, config.CROP_MAX_LONG_SIDE) == (0.02, 32, 1600)
    assert config.MAX_AMOUNT_PAISA == 999_999_999_999
    assert config.RETRY_AFTER_SECONDS == 60
    assert config.BODY_SLACK_BYTES == 1_048_576
