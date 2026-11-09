"""Smoke tests for the test harness."""

import socket

import pytest
from hypothesis import given
from hypothesis import strategies as st

from strategies import digit_mixed, model_env, valid_dates


def test_network_guard_blocks_connect_and_names_host_and_port() -> None:
    with pytest.raises(RuntimeError, match=r"example\.invalid.*443"):
        socket.create_connection(("example.invalid", 443))
    with pytest.raises(RuntimeError, match=r"127\.0\.0\.1.*9"):
        socket.socket().connect(("127.0.0.1", 9))


@given(st.data())
def test_strategies_produce_values(data: st.DataObject) -> None:
    mixed = data.draw(digit_mixed("Rs 1,250"))
    assert len(mixed) == len("Rs 1,250")
    assert data.draw(valid_dates()).year >= 1900
    value = data.draw(model_env())
    assert value is None or isinstance(value, str)
