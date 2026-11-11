"""Reader regression generated from correction 5d1c7a02-3f4e-4b8a-9c11-0a7e2d6b9f01.

Feeds the saved crop to the reader and expects the reviewer's corrected value.
Live test: skipped when GEMINI_API_KEY is not set. Do not edit by hand.
"""

import os

import pytest

from tests.reader_regressions.runner import assert_reader_gets_corrected_value

CASE = {
    "correction_id": "5d1c7a02-3f4e-4b8a-9c11-0a7e2d6b9f01",
    "field": "item",
    "ai_value": "دودھ ۲ دن",
    "corrected_value": "دودھ ۷ دن",
    "crop": "crops/5d1c7a02-3f4e-4b8a-9c11-0a7e2d6b9f01.png"
}


@pytest.mark.live
@pytest.mark.skipif(
    not os.environ.get("GEMINI_API_KEY"), reason="GEMINI_API_KEY is not set"
)
def test_reader_regression_5d1c7a02_3f4e_4b8a_9c11_0a7e2d6b9f01() -> None:
    assert_reader_gets_corrected_value(CASE)
