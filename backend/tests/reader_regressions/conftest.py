"""Live regressions may use the network and the real GEMINI_API_KEY.

The global autouse fixtures block sockets and scrub the key for every test.
Here they are overridden: the protections stay on, except for tests marked
``live``.
"""

import socket

import pytest

from tests.conftest import _SCRUBBED_ENV, NetworkAccessError


def _is_live(request: pytest.FixtureRequest) -> bool:
    return request.node.get_closest_marker("live") is not None


@pytest.fixture(autouse=True)
def network_guard(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    if _is_live(request):
        return

    def blocked(*args: object, **kwargs: object) -> None:
        raise NetworkAccessError("Network access blocked in tests")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket, "create_connection", blocked)


@pytest.fixture(autouse=True)
def scrub_environment(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    if _is_live(request):
        return
    for name in _SCRUBBED_ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("PAGE_REVIEW_RECOVER_ON_STARTUP", "false")
