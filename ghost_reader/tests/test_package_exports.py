"""The package root exports what the backend needs, without importing google.genai."""

import subprocess
import sys

import pytest

import ghost_reader

REQUIRED = {
    "prepare_image",
    "parse_date_text",
    "normalise_digits",
    "ReadError",
    "ImageError",
    "ConfigError",
    "PageReader",
    "RawPage",
    "RawRow",
    "RawCell",
    "ArithmeticFlag",
    "GeminiReader",
}


@pytest.mark.parametrize("name", sorted(ghost_reader.__all__))
def test_every_name_in_all_resolves(name):
    assert getattr(ghost_reader, name) is not None


def test_required_helpers_are_exported():
    assert REQUIRED <= set(ghost_reader.__all__)


def test_import_does_not_load_google_genai():
    code = (
        "import sys, ghost_reader; "
        "assert not any(m == 'google.genai' or m.startswith('google.genai.') "
        "for m in sys.modules), 'google.genai imported'"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
