"""Engine daemon: JSON-RPC 2.0 over WebSocket on 127.0.0.1, token-authenticated (ADR 0001).

`daemon.json` (mode 0600) in the data dir holds {port, token, pid}. Clients send the token as
`Authorization: Bearer <token>`, or, from a browser (which can't set headers on a WebSocket), as the
subprotocol `ca.token.<token>` next to `ca.v1` (ADR 0013). Jobs run on a worker thread; job events are pushed to every
connected client as `job.event` notifications.
"""

from __future__ import annotations

import asyncio
import contextlib
import hmac
import json
import logging
import os
import secrets
import signal
import threading
from collections.abc import Awaitable, Callable, Sequence
from http import HTTPStatus
from pathlib import Path
from typing import Any

from websockets.asyncio.server import Server, ServerConnection, serve
from websockets.exceptions import ConnectionClosed
from websockets.http11 import Request, Response
from websockets.typing import Subprotocol

from .api import Engine
from .jobs import JobState
from .notify import Notifier, message
from .policy import EnginePolicy

log = logging.getLogger("engine.daemon")

VERSION = "0.2.0"
SUBPROTOCOL = "ca.v1"
TOKEN_PROTOCOL_PREFIX = "ca.token."
Method = Callable[[dict[str, Any]], Any]


class RpcError(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code


def daemon_file(root: Path) -> Path:
    return root / "daemon.json"


def read_daemon_file(root: Path) -> dict[str, Any] | None:
    p = daemon_file(root)
    if not p.exists():
        return None
    try:
        info: dict[str, Any] = json.loads(p.read_text())
    except json.JSONDecodeError:
        return None
    pid = int(info.get("pid", 0))
    try:
        os.kill(pid, 0)
    except (ProcessLookupError, PermissionError):
        return None  # stale file from a dead daemon
    return info


class Daemon:
    def __init__(
        self,
        engine: Engine,
        *,
        port: int = 0,
        workers: int = 1,
        policy: EnginePolicy | None = None,
        notifier: Notifier | None = None,
    ) -> None:
        self.engine = engine
        self.policy = policy
        self.notifier = notifier
        self.port = port
        self.token = secrets.token_urlsafe(32)
        self.clients: set[ServerConnection] = set()
        self.notifying: dict[
            ServerConnection, tuple[str, str] | None
        ] = {}  # the ones that show notifications themselves (the Mac app)
        self.chat_of: Callable[[str], str | None] = lambda _job: None  # the chat a job was started from
        self.stop_event = threading.Event()
        self.listeners: list[Callable[[dict[str, Any]], None]] = []  # called with every job event
        self.on_start: list[Callable[[], None]] = []
        self._loop: asyncio.AbstractEventLoop | None = None
        self.n_workers = workers
        self.methods: dict[str, Method] = {
            "ping": lambda p: {"ok": True, "version": VERSION, "pid": os.getpid()},
            "index.submit": lambda p: _job(
                self.engine.submit_index(
                    str(p["vod"]),
                    transcript=p.get("transcript"),
                    twitch_vod=p.get("twitch_vod"),
                    chat_path=p.get("chat_path"),
                )
            ),
            "jobs.list": lambda p: [
                _job(j)
                for j in self.engine.queue.list(
                    states=[JobState(s) for s in p["states"]] if p.get("states") else None,
                    kind=str(p["kind"]) if p.get("kind") else None,
                    limit=int(p.get("limit", 100)),
                )
            ],
            "jobs.get": lambda p: _job(self.engine.queue.get(str(p["id"]))),
            "jobs.cancel": lambda p: _job(self.engine.queue.cancel(str(p["id"]))),
            "jobs.events": lambda p: self.engine.queue.events(after=int(p.get("after", 0))),
            "find.candidates": lambda p: self.engine.find(str(p["vod"]), k=int(p.get("k", 15))),
            "find.search": lambda p: self.engine.find(str(p["vod"]), query=str(p["query"])),
        }

    def add_method(self, name: str, fn: Method) -> None:
        self.methods[name] = fn

    def publish(self, method: str, params: dict[str, Any]) -> None:
        """Send a notification to every connected client, from any thread. With no one connected (or before
        the server is up) it goes nowhere: the state it describes is on disk, and a client reads that."""
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        msg = json.dumps({"jsonrpc": "2.0", "method": method, "params": params}, default=str)
        with contextlib.suppress(RuntimeError):  # the loop closed in between
            asyncio.run_coroutine_threadsafe(self._send_all(msg), loop)

    async def _send_all(self, msg: str) -> None:
        for ws in list(self.clients):
            with contextlib.suppress(ConnectionClosed):
                await ws.send(msg)

    # ------------------------------------------------------------- auth

    def _check_auth(self, connection: ServerConnection, request: Request) -> Response | None:
        del connection
        if not self._token_ok(request):
            return Response(HTTPStatus.UNAUTHORIZED.value, "Unauthorized", _headers(), b"bad token\n")
        return None

    def _token_ok(self, request: Request) -> bool:
        got = request.headers.get("Authorization", "")
        if got and hmac.compare_digest(got.encode(), f"Bearer {self.token}".encode()):
            return True
        offered = ",".join(request.headers.get_all("Sec-WebSocket-Protocol"))
        for proto in (p.strip() for p in offered.split(",")):
            if proto.startswith(TOKEN_PROTOCOL_PREFIX):
                tok = proto.removeprefix(TOKEN_PROTOCOL_PREFIX)
                if hmac.compare_digest(tok.encode(), self.token.encode()):
                    return True
        return False

    # ------------------------------------------------------------- rpc

    async def _handle(self, ws: ServerConnection) -> None:
        self.clients.add(ws)
        try:
            async for raw in ws:
                text = raw if isinstance(raw, str) else raw.decode()
                if (reply := self._takes_notifications(ws, text)) is None:
                    reply = await asyncio.to_thread(self.dispatch, text)
                if reply is not None:
                    await ws.send(reply)
        except ConnectionClosed:
            pass
        finally:
            self.clients.discard(ws)
            self.notifying.pop(ws, None)

    def _takes_notifications(self, ws: ServerConnection, raw: str) -> str | None:
        """`notify.here {on}`: this connection shows notifications, and a click on one opens its chat. While it's
        there the plain ones, which can't open anything, aren't sent. `on` false: macOS doesn't let it any more. With
        `missed`, the last one it was sent wasn't shown, so it's shown the plain way."""
        if '"notify.here"' not in raw:
            return None
        try:
            req = json.loads(raw)
            if req["method"] != "notify.here":
                return None
            params: dict[str, Any] = req.get("params") or {}
            on = params.get("on") is not False
        except (ValueError, KeyError, TypeError, AttributeError):
            return None
        if on:
            self.notifying.setdefault(ws, None)
        else:
            last = self.notifying.pop(ws, None)
            if last and params.get("missed") is True and self.notifier is not None:
                threading.Thread(target=self.notifier, args=last, name="notify-again", daemon=True).start()
        return json.dumps({"jsonrpc": "2.0", "id": req.get("id"), "result": {"ok": True}})

    def dispatch(self, raw: str) -> str | None:
        req_id: Any = None
        try:
            try:
                req = json.loads(raw)
            except json.JSONDecodeError as e:
                raise RpcError(-32700, f"parse error: {e}") from e
            if not isinstance(req, dict):
                raise RpcError(-32600, "request must be an object")
            req_id = req.get("id")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
            method = self.methods.get(str(req.get("method")))  # pyright: ignore[reportUnknownMemberType, reportUnknownArgumentType]
            if method is None:
                raise RpcError(-32601, f"unknown method {req.get('method')!r}")  # pyright: ignore[reportUnknownMemberType]
            params = req.get("params") or {}  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
            if not isinstance(params, dict):
                raise RpcError(-32602, "params must be an object")
            result = method(params)  # pyright: ignore[reportUnknownArgumentType]
            body: dict[str, Any] = {"jsonrpc": "2.0", "id": req_id, "result": result}
        except RpcError as e:
            body = {"jsonrpc": "2.0", "id": req_id, "error": {"code": e.code, "message": str(e)}}
        except (KeyError, ValueError, FileNotFoundError) as e:
            body = {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32602, "message": f"{type(e).__name__}: {e}"}}
        except Exception as e:  # never kill the connection on a handler bug
            log.exception("rpc failure")
            body = {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32603, "message": f"{type(e).__name__}: {e}"}}
        if req_id is None and "result" in body:
            return None  # notification
        return json.dumps(body, default=str)

    # ------------------------------------------------------------- events + workers

    async def _broadcast_events(self) -> None:
        seq = max((e["seq"] for e in self.engine.queue.events(after=0, limit=1_000_000)), default=0)
        for start in self.on_start:  # after `seq`, so nothing that happens from here on is missed
            await asyncio.to_thread(_guarded, start)
        while not self.stop_event.is_set():
            await asyncio.sleep(0.5)
            events = await asyncio.to_thread(self.engine.queue.events, after=seq)
            for ev in events:
                seq = max(seq, int(ev["seq"]))
                if ev["type"] in ("done", "failed"):
                    await self._notify(str(ev["job_id"]))
                msg = json.dumps({"jsonrpc": "2.0", "method": "job.event", "params": ev}, default=str)
                await self._send_all(msg)
                for listener in self.listeners:
                    await asyncio.to_thread(_guarded, listener, ev)

    async def _notify(self, job_id: str) -> None:
        try:
            msg = message(_job(await asyncio.to_thread(self.engine.queue.get, job_id)))
            if msg is None:
                return
            for ws in list(self.notifying):  # one is enough: two would show it twice
                thread = await asyncio.to_thread(self.chat_of, job_id)
                params = {"title": msg[0], "body": msg[1], "thread": thread}
                with contextlib.suppress(ConnectionClosed):
                    self.notifying[ws] = msg
                    await ws.send(json.dumps({"jsonrpc": "2.0", "method": "notify", "params": params}))
                    return
            if self.notifier is not None:
                await asyncio.to_thread(self.notifier, *msg)
        except Exception:  # noqa: BLE001 - a notification must never break event delivery
            log.exception("notify failed")

    def _start_workers(self) -> list[threading.Thread]:
        threads: list[threading.Thread] = []
        policy = self.policy
        for i in range(self.n_workers):
            may_start = (lambda slot=i: policy.may_start(slot)) if policy else None
            hold = policy.paused if policy else None
            w = self.engine.worker(name=f"daemon-{os.getpid()}-{i}", may_start=may_start, hold=hold)
            t = threading.Thread(target=w.run_forever, kwargs={"stop": self.stop_event}, daemon=True, name=w.name)
            t.start()
            threads.append(t)
        return threads

    # ------------------------------------------------------------- lifecycle

    async def serve(self, ready: Callable[[int], Awaitable[None] | None] | None = None) -> None:
        async with serve(
            self._handle,
            "127.0.0.1",
            self.port,
            process_request=self._check_auth,
            select_subprotocol=_select_subprotocol,
        ) as server:
            self.port = _bound_port(server)
            self._loop = asyncio.get_running_loop()
            self._write_daemon_file()
            threads = self._start_workers()
            bcast = asyncio.create_task(self._broadcast_events())
            log.info("daemon listening", extra={"port": self.port})
            if ready is not None:
                r = ready(self.port)
                if r is not None:
                    await r
            loop = asyncio.get_running_loop()
            stopped = asyncio.Event()
            for sig in (signal.SIGINT, signal.SIGTERM):
                with contextlib.suppress(NotImplementedError, RuntimeError, ValueError):
                    loop.add_signal_handler(sig, stopped.set)
            self._stopped = stopped
            await stopped.wait()
            self.stop_event.set()
            bcast.cancel()
            for t in threads:
                t.join(timeout=5)
        self._remove_daemon_file()

    def request_stop(self) -> None:
        stopped = getattr(self, "_stopped", None)
        if isinstance(stopped, asyncio.Event):
            stopped.set()

    def _write_daemon_file(self) -> None:
        p = daemon_file(self.engine.root)
        tmp = p.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump({"port": self.port, "token": self.token, "pid": os.getpid(), "version": VERSION}, f)
        os.chmod(tmp, 0o600)
        tmp.replace(p)

    def _remove_daemon_file(self) -> None:
        p = daemon_file(self.engine.root)
        info = read_daemon_file(self.engine.root)
        if info is not None and info.get("pid") == os.getpid():
            p.unlink(missing_ok=True)


def _guarded(fn: Callable[..., None], *args: Any) -> None:
    try:
        fn(*args)
    except Exception:  # noqa: BLE001 - a listener must never break event delivery
        log.exception("listener failed")


def _select_subprotocol(connection: ServerConnection, offered: Sequence[Subprotocol]) -> Subprotocol | None:
    """Browsers offer ca.v1 (+ the token protocol); header-authenticated clients offer none."""
    del connection
    return Subprotocol(SUBPROTOCOL) if SUBPROTOCOL in offered else None


def _headers() -> Any:
    from websockets.datastructures import Headers

    return Headers([("Content-Type", "text/plain")])


def _bound_port(server: Server) -> int:
    for sock in server.sockets:
        name = sock.getsockname()
        return int(name[1])
    raise RuntimeError("server has no sockets")


def _job(job: Any) -> dict[str, Any]:
    from dataclasses import asdict

    d: dict[str, Any] = asdict(job)
    d["state"] = str(job.state)
    return d


def main() -> None:
    logging.basicConfig(level=logging.INFO, format='{"ts":"%(asctime)s","lvl":"%(levelname)s","msg":"%(message)s"}')
    with contextlib.suppress(OSError):
        os.nice(10)  # background QoS: never fight Resolve or a live stream for CPU
    from . import capabilities

    try:
        capabilities.write()  # ADR 0008: refreshed at every start
    except Exception:  # noqa: BLE001
        log.exception("capabilities probe failed")
    from .agent import single_instance
    from .notify import osascript_notify
    from .panel_api import register
    from .policy import MODE_WORKERS
    from .settings import Settings

    engine = Engine()
    with single_instance(engine.root) as mine:
        if not mine:  # exit 0, so launchd's KeepAlive doesn't restart a second copy
            log.info("another engine daemon is running; exiting")
            return
        policy = EnginePolicy(Settings(engine.root))
        daemon = Daemon(engine, workers=max(MODE_WORKERS.values()), policy=policy, notifier=osascript_notify)
        register(daemon, engine, policy=policy)
        asyncio.run(daemon.serve())


if __name__ == "__main__":
    main()
