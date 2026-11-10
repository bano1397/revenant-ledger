"""The autouse guards: no network, no inherited API key."""
import os
import socket

import pytest

from tests.conftest import NetworkAccessError


def test_connect_is_blocked_with_host_and_port():
    s = socket.socket()
    try:
        with pytest.raises(NetworkAccessError) as info:
            s.connect(("example.invalid", 4443))
    finally:
        s.close()
    assert "example.invalid" in str(info.value)
    assert "4443" in str(info.value)


def test_create_connection_is_blocked_with_host_and_port():
    with pytest.raises(NetworkAccessError) as info:
        socket.create_connection(("example.invalid", 8443))
    assert "example.invalid" in str(info.value)
    assert "8443" in str(info.value)


def test_gemini_api_key_is_unset_in_tests():
    assert "GEMINI_API_KEY" not in os.environ


def test_recover_on_startup_is_disabled():
    assert os.environ["PAGE_REVIEW_RECOVER_ON_STARTUP"] == "false"
