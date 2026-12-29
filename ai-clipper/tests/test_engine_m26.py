"""M2.6: pause while live, resource mode, notifications, headless build target, build jobs."""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from engine import notify
from engine.api import Engine
from engine.build import plan_target
from engine.client import DaemonClient, RpcCallError
from engine.daemon import Daemon
from engine.jobs import JobQueue, JobState
from engine.panel_api import build_handler, register, reveal, validate_build
from engine.policy import EnginePolicy, ObsWatcher, parse_obs_log
from engine.settings import Settings
from engine.worker import JobContext, Worker
from styles import load_pack
from tests.test_engine_daemon import daemon as daemon  # pyright: ignore[reportUnusedImport]

LOG_HEAD = "08:25:12.721: ==== Startup complete ===============================================\n"


# ------------------------------------------------------------------ OBS


def test_parse_obs_log_tracks_unmatched_starts() -> None:
    assert parse_obs_log(LOG_HEAD) == {"streaming": False, "recording": False}
    live = LOG_HEAD + "16:01:34.221: ==== Streaming Start ===============\n"
    assert parse_obs_log(live) == {"streaming": True, "recording": False}
    stopped = live + "16:03:04.178: ==== Streaming Stop ================\n16:03:21: ==== Recording Start ====\n"
    assert parse_obs_log(stopped) == {"streaming": False, "recording": True}


def test_obs_watcher_reads_the_newest_log_only_while_obs_runs(tmp_path: Path) -> None:
    old = tmp_path / "2026-12-01 10-00-00.txt"
    old.write_text(LOG_HEAD + "==== Recording Start ====\n")
    os.utime(old, (1000, 1000))
    new = tmp_path / "2026-12-19 10-00-00.txt"
    new.write_text(LOG_HEAD)
    running = {"on": True}
    w = ObsWatcher(tmp_path, running=lambda: running["on"], ttl_s=0)
    assert w.state() == {"obs_running": True, "streaming": False, "recording": False}
    new.write_text(LOG_HEAD + "==== Streaming Start ====\n")
    assert w.live() is True
    running["on"] = False  # OBS quit (or crashed) mid-stream: not live
    assert w.live() is False


# ------------------------------------------------------------------ policy


class FakeObs(ObsWatcher):
    def __init__(self) -> None:
        super().__init__(Path("/nonexistent"), running=lambda: False, ttl_s=0)
        self.is_live = False

    def state(self) -> dict[str, bool]:
        return {"obs_running": self.is_live, "streaming": self.is_live, "recording": False}


def test_policy_pause_and_worker_slots(tmp_path: Path) -> None:
    settings = Settings(tmp_path)
    obs = FakeObs()
    applied: list[bool] = []
    pol = EnginePolicy(settings, obs, apply_background=lambda on: applied.append(on) or True)
    assert pol.may_start(0) and not pol.may_start(1)  # balanced: one job at a time
    settings.patch({"resource_mode": "fast"})
    assert pol.may_start(1)
    settings.patch({"resource_mode": "background"})
    assert pol.may_start(0) and not pol.may_start(1)
    assert applied == [False, False, True]  # applied once per change
    obs.is_live = True
    assert pol.paused() and not pol.may_start(0)
    assert pol.status()["paused"] is True and pol.status()["obs"]["streaming"] is True
    settings.patch({"pause_while_live": False})
    assert not pol.paused() and pol.may_start(0)
    assert pol.status()["reason"] is None


def test_im_streaming_switch_pauses_without_obs(tmp_path: Path) -> None:
    """§4 "pauses on request": the menu-bar app's switch holds jobs even with OBS closed (M7.2)."""
    settings = Settings(tmp_path)
    obs = FakeObs()
    pol = EnginePolicy(settings, obs, apply_background=lambda on: True)
    settings.patch({"paused_by_hand": True})
    assert pol.paused() and not pol.may_start(0)
    assert pol.status()["paused"] is True and pol.status()["reason"] == "hand"
    settings.patch({"paused_by_hand": False})
    assert not pol.paused() and pol.status()["reason"] is None


def test_worker_does_not_claim_while_gated(tmp_path: Path) -> None:
    q = JobQueue(tmp_path / "j.sqlite")
    q.submit("x", {})
    ok = {"v": False}
    w = Worker(q, {"x": lambda ctx: {"ok": True}}, may_start=lambda: ok["v"])
    assert w.run_once() is None
    assert q.list()[0].state is JobState.QUEUED
    ok["v"] = True
    done = w.run_once()
    assert done is not None and done.state is JobState.DONE


def test_running_job_holds_while_live_and_resumes(tmp_path: Path) -> None:
    q = JobQueue(tmp_path / "j.sqlite")
    job = q.submit("x", {})
    claimed = q.claim_next("w", ["x"])
    assert claimed is not None
    held = {"v": True}
    ctx = JobContext(q, claimed, "w", hold=lambda: held["v"], hold_poll_s=0.05)
    threading.Timer(0.3, lambda: held.update(v=False)).start()
    t0 = time.monotonic()
    ctx.progress("index:proxy", 0.1)
    assert time.monotonic() - t0 >= 0.25
    types = [e["type"] for e in q.events() if e["job_id"] == job.id]
    assert types[-2:] == ["held", "resumed"]


# ------------------------------------------------------------------ notifications


def test_notification_messages() -> None:
    idx = {"kind": "index", "state": "done", "params": {"vod": "/m/stream.mp4"}}
    assert notify.message(idx) == ("Content Automator", "Indexed stream.mp4")
    failed = {**idx, "state": "failed", "error": "RuntimeError: ffmpeg could not read the file\nTraceback"}
    assert notify.message(failed) == ("Content Automator", "Couldn't index stream.mp4: ffmpeg could not read the file")
    built = {"kind": "build", "state": "done", "params": {"vod": "/m/s.mp4"}, "result": {"deliverables": [1, 2]}}
    assert notify.message(built) == ("Content Automator", "2 shorts ready from s.mp4")
    edit = {"kind": "edit", "state": "done", "params": {}, "result": {"deliverables": [{"title": "Bot loses"}]}}
    assert notify.message(edit) == ("Content Automator", "Bot loses is ready")
    two = {**edit, "result": {"deliverables": [{"title": "a"}, {"title": "b"}]}}
    assert notify.message(two) == ("Content Automator", "2 edits are ready")
    lost = {**edit, "state": "failed", "result": None, "error": "OSError: the disk is full"}
    assert notify.message(lost) == ("Content Automator", "I couldn't finish that edit: the disk is full")
    assert notify.message({"kind": "echo", "state": "done"}) is None
    assert notify.message({**idx, "state": "cancelled"}) is None


def test_osascript_gets_text_as_arguments_not_script(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[list[str]] = []
    monkeypatch.setattr(notify.subprocess, "run", lambda cmd, **kw: seen.append(cmd))  # pyright: ignore[reportUnknownLambdaType, reportUnknownArgumentType]
    evil = 'x" & (do shell script "touch /tmp/pwned") & "'
    notify.osascript_notify("Content Automator", evil)
    cmd = seen[0]
    scripts = [cmd[i + 1] for i, a in enumerate(cmd) if a == "-e"]
    assert all("pwned" not in s for s in scripts)
    assert cmd[-1] == evil and cmd[-2] == "Content Automator"


def test_daemon_notifies_finished_index_jobs(tmp_path: Path, daemon: Daemon) -> None:
    got: list[tuple[str, str]] = []

    def notifier(title: str, body: str) -> None:
        got.append((title, body))

    daemon.notifier = notifier
    daemon.engine.register("index", lambda ctx: {"vod_hash": "x"})
    daemon.engine.queue.submit("index", {"vod": "/m/stream.mp4"})
    for _ in range(100):
        if got:
            break
        time.sleep(0.05)
    assert got == [("Content Automator", "Indexed stream.mp4")]


# ------------------------------------------------------------------ build


def test_plan_target_is_the_headless_rule() -> None:
    assert plan_target("auto", True) == (True, "resolve")
    assert plan_target("auto", False) == (False, "ffmpeg")
    assert plan_target("resolve", False) == (True, "resolve")  # launches Resolve -nogui
    assert plan_target("ffmpeg", True) == (False, "ffmpeg")
    with pytest.raises(ValueError):
        plan_target("cloud", True)


@pytest.mark.parametrize(
    ("params", "msg"),
    [
        ({"vod": "/v.mp4"}, "candidate"),
        ({"vod": "/v.mp4", "candidate": 0}, "candidate"),
        ({"vod": "/v.mp4", "window": [5, 2]}, "window"),
        ({"vod": "/v.mp4", "candidate": 1, "target": "cloud"}, "target"),
        ({"vod": "/v.mp4", "candidate": 1, "presets": ["nope"]}, "presets"),
    ],
)
def test_validate_build_rejects(params: dict[str, Any], msg: str) -> None:
    with pytest.raises(ValueError, match=msg):
        validate_build(params)


def test_build_handler_plumbs_params_and_progress(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import importlib

    import engine.build as eb

    rc = importlib.import_module("resolve_api.connect")  # the package re-exports a function named connect

    engine = Engine(tmp_path)
    settings = Settings(tmp_path)
    settings.patch({"default_preset": "shorts_1x1", "folders": {"renders": str(tmp_path / "out")}})
    seen: dict[str, Any] = {}

    def fake_build(view: Any, **kw: Any) -> list[eb.BuildResult]:
        seen.update(kw)
        kw["progress"]("render", 0.5)
        return [
            eb.BuildResult(
                "c01_x_1x1", tmp_path / "v1.json", tmp_path / "out" / "a.mp4", (1.0, 2.0), {"duration_s": 1.0}
            )
        ]

    monkeypatch.setattr(eb, "build", fake_build)
    monkeypatch.setattr(rc, "running", lambda: False)

    def fake_view(vod: str) -> Any:
        return object()

    monkeypatch.setattr(engine, "view", fake_view)
    q = engine.queue
    job = q.submit("build", validate_build({"vod": "/v.mp4", "candidate": 2}))
    claimed = q.claim_next("w", ["build"])
    assert claimed is not None and claimed.id == job.id
    out = build_handler(engine, settings)(JobContext(q, claimed, "w"))
    assert seen["presets"] == ["shorts_1x1"] and seen["candidate"] == 2
    assert seen["resolve"] is False and seen["render_with"] == "ffmpeg"  # auto with Resolve closed
    assert seen["renders_root"] == tmp_path / "out"
    assert out["target"] == "ffmpeg" and out["deliverables"][0]["video"].endswith("a.mp4")
    assert q.get(job.id).stage == "build:render"
    # what Settings says counts here too: what edits include, and building in Resolve while it's closed
    settings.patch({"include": {"captions": "off"}, "resolve": {"build_anyway": True}})
    q.submit("build", validate_build({"vod": "/v.mp4", "candidate": 2}))
    again = q.claim_next("w", ["build"])
    assert again is not None
    build_handler(engine, settings)(JobContext(q, again, "w"))
    assert seen["resolve"] is True and seen["render_with"] == "resolve"
    assert not seen["adjust"](load_pack("shorts_1x1")[0]).captions.enabled


def test_build_submit_and_status_over_rpc(tmp_path: Path, daemon: Daemon) -> None:
    pol = EnginePolicy(Settings(daemon.engine.root), FakeObs(), apply_background=lambda on: True)
    register(daemon, daemon.engine, policy=pol)
    with DaemonClient(daemon.port, daemon.token) as c:
        st = c.call("engine.status")
        assert st["paused"] is False and st["resource_mode"] == "balanced" and st["workers"] == 1
        with pytest.raises(RpcCallError, match="no index"):
            c.call("build.submit", {"vod": "0123456789abcdef", "candidate": 1})
        with pytest.raises(RpcCallError, match="candidate"):
            c.call("build.submit", {"vod": "0123456789abcdef"})


def test_reveal_only_inside_renders(tmp_path: Path) -> None:
    renders = tmp_path / "renders"
    (renders / "job").mkdir(parents=True)
    f = renders / "job" / "a.mp4"
    f.write_bytes(b"x")
    calls: list[list[str]] = []
    assert reveal(str(f), [renders], calls.append) == {"ok": True}
    assert calls == [["open", "-R", str(f.resolve())]]
    with pytest.raises(ValueError):
        reveal(str(tmp_path / "secret.txt"), [renders], calls.append)
    with pytest.raises(ValueError):
        reveal(str(renders / ".." / "secret.txt"), [renders], calls.append)
    with pytest.raises(FileNotFoundError):
        reveal(str(renders / "gone.mp4"), [renders], calls.append)
