"""Shared test harness: Hypothesis profile and a network guard."""

import socket

import pytest
from hypothesis import settings

settings.register_profile("ghost_reader", max_examples=100, deadline=None)
settings.load_profile("ghost_reader")


class NetworkAccessError(RuntimeError):
    """Raised when a test tries to open a network connection."""


def _describe(address: object) -> str:
    if isinstance(address, tuple) and len(address) >= 2:
        return f"host={address[0]!r} port={address[1]!r}"
    return f"host={address!r} port=None"


@pytest.fixture(autouse=True)
def network_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    def blocked_connect(self: socket.socket, address: object) -> None:
        raise NetworkAccessError(f"Network access blocked in tests: {_describe(address)}")

    def blocked_create_connection(address: object, *args: object, **kwargs: object) -> None:
        raise NetworkAccessError(f"Network access blocked in tests: {_describe(address)}")

    monkeypatch.setattr(socket.socket, "connect", blocked_connect)
    monkeypatch.setattr(socket, "create_connection", blocked_create_connection)
