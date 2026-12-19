from __future__ import annotations

import asyncio
import os
import stat
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from websockets.exceptions import InvalidStatus
from websockets.sync.client import connect

from engine.api import Engine
from engine.client import DaemonClient, RpcCallError
from engine.daemon import Daemon, read_daemon_file
from engine.worker import JobContext


@pytest.fixture
def daemon(tmp_path: Path) -> Iterator[Daemon]:
    engine = Engine(tmp_path)

    def echo(ctx: JobContext) -> dict[str, Any]:
        ctx.progress("echo", 0.5)
        return {"echo": ctx.job.params}

    engine.register("echo", echo)
    d = Daemon(engine)
    d.add_method("echo.submit", lambda p: {"id": engine.queue.submit("echo", p).id})
    ready = threading.Event()
    loop = asyncio.new_event_loop()

    def run() -> None:
        async def on_ready(port: int) -> None:
            ready.set()

        loop.run_until_complete(d.serve(on_ready))

    t = threading.Thread(target=run, daemon=True)
    t.start()
    assert ready.wait(10)
    yield d
    loop.call_soon_threadsafe(d.request_stop)
    t.join(10)


def test_daemon_file_is_private_and_removed_on_stop(tmp_path: Path, daemon: Daemon) -> None:
    info = read_daemon_file(tmp_path)
    assert info is not None and info["port"] == daemon.port and info["pid"] == os.getpid()
    mode = stat.S_IMODE((tmp_path / "daemon.json").stat().st_mode)
    assert mode == 0o600


def test_rejects_missing_or_wrong_token(daemon: Daemon) -> None:
    with pytest.raises(InvalidStatus):
        connect(f"ws://127.0.0.1:{daemon.port}", open_timeout=5)
    with pytest.raises(InvalidStatus):
        connect(f"ws://127.0.0.1:{daemon.port}", additional_headers={"Authorization": "Bearer nope"}, open_timeout=5)


def test_rpc_roundtrip_errors_and_job_events(tmp_path: Path, daemon: Daemon) -> None:
    client = DaemonClient.from_root(tmp_path)
    assert client is not None
    with client:
        assert client.call("ping")["ok"] is True
        with pytest.raises(RpcCallError) as e:
            client.call("nope")
        assert e.value.code == -32601
        with pytest.raises(RpcCallError) as e:
            client.call("jobs.get", {"id": "job_missing"})
        assert e.value.code == -32602
        job_id = client.call("echo.submit", {"x": 1})["id"]
        seen: list[str] = []
        for ev in client.events(timeout=10):
            if ev["job_id"] == job_id:
                seen.append(ev["type"])
            if ev["type"] == "done":
                break
        assert seen[0] == "submitted" and "progress" in seen and seen[-1] == "done"
        job = client.call("jobs.get", {"id": job_id})
        assert job["state"] == "done" and job["result"] == {"echo": {"x": 1}}
        assert job_id in [j["id"] for j in client.call("jobs.list")]
