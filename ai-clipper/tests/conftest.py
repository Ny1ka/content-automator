"""Shared pytest setup.

Unit tests run with outbound network blocked. The default config must make
zero network AI calls (master prompt §1.5, §10.3), and the cheapest way to
keep that true is to make any accidental socket connect fail loudly here.
Tests that legitimately need the network opt in with `@pytest.mark.network`.
"""

from __future__ import annotations

import socket
from collections.abc import Iterator

import pytest

LOOPBACK = frozenset({"127.0.0.1", "::1", "localhost"})


class NetworkBlockedError(RuntimeError):
    pass


@pytest.fixture(autouse=True)
def _block_network(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    if request.node.get_closest_marker("network") or request.node.get_closest_marker("integration"):
        yield
        return

    def guard(self: socket.socket, address: object) -> None:
        # Unix-domain sockets and loopback (the engine daemon) are local IPC, not network.
        if self.family == socket.AF_UNIX:
            return original_connect(self, address)  # type: ignore[arg-type]
        if isinstance(address, tuple) and address and address[0] in LOOPBACK:  # pyright: ignore[reportUnknownArgumentType]
            return original_connect(self, address)  # pyright: ignore[reportUnknownArgumentType]
        raise NetworkBlockedError(f"network access attempted in a unit test: {address!r}")

    original_connect = socket.socket.connect
    monkeypatch.setattr(socket.socket, "connect", guard)
    yield
