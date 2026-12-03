"""Settings fields and dependency seams added by reminders-and-voice."""
from __future__ import annotations

import logging
from datetime import date

import pytest

from app import config, dependencies as deps
from tests.helpers.builders import make_settings

VARS = (
    "DEFAULT_COUNTRY_CODE",
    "QUERY_USE_GEMINI",
    "QUERY_GEMINI_TIMEOUT_SECONDS",
    "GEMINI_QUERY_MODEL",
    "GEMINI_API_KEY",
)


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    for name in VARS:
        monkeypatch.delenv(name, raising=False)


def test_defaults():
    s = config.get_settings()
    assert s.default_country_code == "92"
    assert s.query_use_gemini is True
    assert s.query_gemini_timeout_seconds == 5.0
    assert s.gemini_query_model is None


@pytest.mark.parametrize("value", ["abc", "0", "092", "1234", "+92", "9 2"])
def test_invalid_country_code_falls_back(monkeypatch, caplog, value):
    monkeypatch.setenv("DEFAULT_COUNTRY_CODE", value)
    with caplog.at_level(logging.WARNING):
        assert config.get_settings().default_country_code == "92"
    assert "DEFAULT_COUNTRY_CODE" in caplog.text
    assert f"({value})" not in caplog.text and f" {value} " not in caplog.text


def test_valid_country_code(monkeypatch):
    monkeypatch.setenv("DEFAULT_COUNTRY_CODE", "971")
    assert config.get_settings().default_country_code == "971"


@pytest.mark.parametrize("value", ["false", "0", "no", "off", "FALSE"])
def test_query_use_gemini_off(monkeypatch, value):
    monkeypatch.setenv("QUERY_USE_GEMINI", value)
    assert config.get_settings().query_use_gemini is False


def test_query_use_gemini_invalid_defaults_true(monkeypatch):
    monkeypatch.setenv("QUERY_USE_GEMINI", "maybe")
    assert config.get_settings().query_use_gemini is True


@pytest.mark.parametrize("value", ["0", "-1", "nan", "inf", "x"])
def test_invalid_timeout_falls_back(monkeypatch, value):
    monkeypatch.setenv("QUERY_GEMINI_TIMEOUT_SECONDS", value)
    assert config.get_settings().query_gemini_timeout_seconds == 5.0


def test_valid_timeout_and_model(monkeypatch):
    monkeypatch.setenv("QUERY_GEMINI_TIMEOUT_SECONDS", "2.5")
    monkeypatch.setenv("GEMINI_QUERY_MODEL", "some-model")
    s = config.get_settings()
    assert s.query_gemini_timeout_seconds == 2.5
    assert s.gemini_query_model == "some-model"


def test_blank_model_is_none(monkeypatch):
    monkeypatch.setenv("GEMINI_QUERY_MODEL", "   ")
    assert config.get_settings().gemini_query_model is None


def test_make_settings_still_works(tmp_path):
    s = make_settings(tmp_path)
    assert s.default_country_code == "92"
    assert s.query_use_gemini is True


def test_get_today_returns_today_in_karachi():
    from datetime import datetime
    from zoneinfo import ZoneInfo

    before = datetime.now(ZoneInfo("Asia/Karachi")).date()
    today = deps.get_today()
    after = datetime.now(ZoneInfo("Asia/Karachi")).date()
    assert today in (before, after)


def test_provider_none_when_gemini_off(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fake-key")
    monkeypatch.setenv("QUERY_USE_GEMINI", "false")
    assert deps.get_extractor_provider(config.get_settings())() is None


def test_provider_none_when_key_unset():
    assert deps.get_extractor_provider(config.get_settings())() is None


def test_provider_none_when_key_blank(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "   ")
    assert deps.get_extractor_provider(config.get_settings())() is None
