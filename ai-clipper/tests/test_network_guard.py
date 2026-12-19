import socket

import pytest

from tests.conftest import NetworkBlockedError


def test_outbound_connect_is_blocked() -> None:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        with pytest.raises(NetworkBlockedError):
            s.connect(("192.0.2.1", 443))  # TEST-NET-1, never routable
    finally:
        s.close()
