"""Synchronous JSON-RPC client for the daemon (used by the CLI and tests)."""

from __future__ import annotations

import itertools
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Self

from websockets.sync.client import ClientConnection, connect

from .daemon import read_daemon_file


class RpcCallError(RuntimeError):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(f"[{code}] {message}")
        self.code = code


class DaemonClient:
    def __init__(self, port: int, token: str) -> None:
        self._conn = connect(
            f"ws://127.0.0.1:{port}", additional_headers={"Authorization": f"Bearer {token}"}, open_timeout=5
        )
        self.ws: ClientConnection = self._conn.__enter__()
        self._ids = itertools.count(1)
        self.notifications: list[dict[str, Any]] = []

    @classmethod
    def from_root(cls, root: Path) -> Self | None:
        info = read_daemon_file(root)
        if info is None:
            return None
        try:
            return cls(int(info["port"]), str(info["token"]))
        except OSError:
            return None

    def call(self, method: str, params: dict[str, Any] | None = None, *, timeout: float = 30.0) -> Any:
        rid = next(self._ids)
        self.ws.send(json.dumps({"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}}))
        while True:
            msg: dict[str, Any] = json.loads(self.ws.recv(timeout=timeout))
            if msg.get("id") == rid:
                if "error" in msg:
                    err: dict[str, Any] = msg["error"]
                    raise RpcCallError(int(err["code"]), str(err["message"]))
                return msg.get("result")
            if msg.get("method"):
                self.notifications.append(msg)

    def events(self, timeout: float | None = None) -> Iterator[dict[str, Any]]:
        """Yield pushed `job.event` notifications (buffered ones first)."""
        while self.notifications:
            yield self.notifications.pop(0)["params"]
        while True:
            msg: dict[str, Any] = json.loads(self.ws.recv(timeout=timeout))
            if msg.get("method") == "job.event":
                yield msg["params"]

    def close(self) -> None:
        self._conn.__exit__(None, None, None)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
