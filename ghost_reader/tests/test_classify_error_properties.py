"""Property 28: Gemini status classification.

Pure function tests with a stand-in exception. No network, no API key.
"""

from hypothesis import given
from hypothesis import strategies as st

from ghost_reader.readers.gemini import classify_error

KINDS = {"timeout", "rate_limit", "authentication", "network", "busy", "model_unavailable"}
MAPPED = {
    408: "timeout",
    504: "timeout",
    429: "rate_limit",
    401: "authentication",
    403: "authentication",
    503: "busy",
    404: "model_unavailable",
}

statuses = st.one_of(st.none(), st.integers(min_value=-10_000, max_value=10_000))


class StatusError(Exception):
    """Stand-in for an SDK error carrying an HTTP status code."""

    def __init__(self, code: int | None) -> None:
        super().__init__("upstream failure")
        self.code = code


# Feature: page-review, Property 28: Gemini status classification
# **Validates: Requirements 8.1, 8.2, 8.3, 8.6**
@given(status=statuses)
def test_any_status_maps_to_one_of_six_kinds(status):
    assert classify_error(StatusError(status)) in KINDS


# Feature: page-review, Property 28: Gemini status classification
# **Validates: Requirements 8.1, 8.2, 8.3, 8.6**
@given(status=statuses)
def test_status_mapping_is_exact(status):
    expected = MAPPED.get(status, "network")
    assert classify_error(StatusError(status)) == expected


# Feature: page-review, Property 28: Gemini status classification
# **Validates: Requirements 8.1, 8.2, 8.3, 8.6**
@given(status=st.sampled_from(sorted(MAPPED)))
def test_named_statuses(status):
    assert classify_error(StatusError(status)) == MAPPED[status]
    assert classify_error(StatusError(503)) == "busy"
    assert classify_error(StatusError(404)) == "model_unavailable"
