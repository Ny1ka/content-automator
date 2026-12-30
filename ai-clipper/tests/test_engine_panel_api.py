from __future__ import annotations

import json
import os
import sys
import threading
import time
from pathlib import Path
from typing import Any

import pytest
from websockets.exceptions import InvalidStatus
from websockets.sync.client import connect

from engine.api import Engine, eta_from_rate
from engine.client import DaemonClient, RpcCallError
from engine.daemon import Daemon
from engine.jobs import JobQueue
from engine.panel_api import (
    ResolveStatus,
    _run_cancellable,  # pyright: ignore[reportPrivateUsage]
    clear_storage,
    inspect_folder,
    list_vods,
    register,
    storage,
)
from engine.settings import DEFAULTS, Settings, SettingsError, ai_config
from engine.worker import Cancelled, JobContext
from tests.test_engine_daemon import daemon as daemon  # pyright: ignore[reportUnusedImport]

# ------------------------------------------------------------------ settings


def test_settings_defaults_and_patch(tmp_path: Path) -> None:
    s = Settings(tmp_path)
    assert s.get() == DEFAULTS
    out = s.patch({"resource_mode": "fast", "ai": {"tier2": False}, "folders": {"vods": "~/VODs"}})
    assert out["resource_mode"] == "fast" and out["ai"] == {"tier1": True, "tier2": False}
    assert s.get()["folders"]["vods"] == "~/VODs"
    assert s.get()["folders"]["renders"] == DEFAULTS["folders"]["renders"]
    assert s.folder("vods") == Path.home() / "VODs"


@pytest.mark.parametrize(
    "bad",
    [
        {"nope": 1},
        {"schema": 2},
        {"resource_mode": "turbo"},
        {"appearance": "pink"},
        {"include": {"captions": "maybe"}},
        {"include": {"captions": True}},
        {"resolve": {"open_edits": "yes"}},
        {"pause_while_live": 1},
        {"first_run_done": "yes"},
        {"ai": True},
        {"ai": {"tier3": True}},
        {"folders": {"vods": "relative/path"}},
    ],
)
def test_settings_rejects_bad_patches(tmp_path: Path, bad: dict[str, Any]) -> None:
    s = Settings(tmp_path)
    with pytest.raises(SettingsError):
        s.patch(bad)
    assert s.get() == DEFAULTS  # nothing half-written


def test_a_changed_setting_or_style_is_told_to_every_window(tmp_path: Path) -> None:
    class Heard:
        def __init__(self) -> None:
            self.methods: dict[str, Any] = {}
            self.listeners: list[Any] = []
            self.on_start: list[Any] = []
            self.told: list[str] = []

        def add_method(self, name: str, fn: Any) -> None:
            self.methods[name] = fn

        def publish(self, method: str, params: dict[str, Any]) -> None:
            self.told.append(method)

    d = Heard()
    register(d, Engine(tmp_path))
    d.methods["settings.set"]({"folders": {"styles": str(tmp_path / "Styles")}})
    slug = d.methods["presets.create"]({"name": "Funny"})["slug"]
    d.methods["presets.update"]({"slug": slug, "patch": {"captions": {"enabled": False}}})
    assert d.told == ["settings.event"] * 3
    d.methods["presets.list"]({})
    with pytest.raises(SettingsError):
        d.methods["settings.set"]({"appearance": "pink"})
    assert len(d.told) == 3  # reading, or a change that was refused, tells nobody


def test_settings_survive_a_hand_edited_file(tmp_path: Path) -> None:
    (tmp_path / "settings.json").write_text(json.dumps({"resource_mode": "warp", "pause_while_live": False, "x": 1}))
    got = Settings(tmp_path).get()
    assert got["resource_mode"] == "balanced" and got["pause_while_live"] is False
    (tmp_path / "settings.json").write_text("{not json")
    assert Settings(tmp_path).get() == DEFAULTS


# ------------------------------------------------------------------ browser auth


def test_browser_subprotocol_token(daemon: Daemon) -> None:
    url = f"ws://127.0.0.1:{daemon.port}"
    with connect(url, subprotocols=["ca.v1", f"ca.token.{daemon.token}"], open_timeout=5) as ws:  # pyright: ignore[reportArgumentType]
        assert ws.subprotocol == "ca.v1"
        ws.send(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}))
        assert json.loads(ws.recv(timeout=5))["result"]["ok"] is True
    with pytest.raises(InvalidStatus):
        connect(url, subprotocols=["ca.v1", "ca.token.wrong"], open_timeout=5)  # pyright: ignore[reportArgumentType]
    with pytest.raises(InvalidStatus):
        connect(url, subprotocols=["ca.v1"], open_timeout=5)  # pyright: ignore[reportArgumentType]


# ------------------------------------------------------------------ methods over the daemon


def test_panel_methods_over_rpc(tmp_path: Path, daemon: Daemon, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("ai.models.memory_gb", lambda: 36.0)  # whatever Mac this runs on
    calls: list[int] = []

    def probe() -> dict[str, Any]:
        calls.append(1)
        return {"state": "connected", "product": "DaVinci Resolve Studio", "version": "21.0.3"}

    register(daemon, daemon.engine, resolve_status=ResolveStatus(ttl_s=60, probe=probe))
    with DaemonClient(daemon.port, daemon.token) as c:
        assert c.call("resolve.status")["state"] == "connected"
        c.call("resolve.status")
        assert len(calls) == 1  # cached
        assert c.call("settings.get")["first_run_done"] is False
        assert c.call("settings.set", {"first_run_done": True})["first_run_done"] is True
        with pytest.raises(RpcCallError) as e:
            c.call("settings.set", {"resource_mode": "turbo"})
        assert e.value.code == -32602
        ai = c.call("ai.status")
        assert set(ai) == {"speech", "tier1", "tier2", "tier3"} and ai["tier3"]["available"] is False
        assert ai["speech"]["size_gb"] == 1.5 and ai["speech"]["install_job"] is None
        assert c.call("storage.get")["items"][0]["id"] == "index"
        job = c.call("ai.installTier2")
        assert job["kind"] == "tier2.install"
        assert c.call("ai.installTier2")["id"] == job["id"]  # deduped while active
        c.call("jobs.cancel", {"id": job["id"]})


# ------------------------------------------------------------------ storage


def _fake_index(root: Path, name: str, size: int) -> Path:
    d = root / "index" / name
    d.mkdir(parents=True)
    (d / "proxy.mp4").write_bytes(b"x" * size)
    return d


def test_storage_clear_only_touches_hash_indexes(tmp_path: Path) -> None:
    engine = Engine(tmp_path)
    keep_outside = tmp_path / "elsewhere" / "0123456789abcdef"
    keep_outside.mkdir(parents=True)
    (keep_outside / "precious.mp4").write_bytes(b"v")
    _fake_index(tmp_path, "0fdd7eeef912d0cd", 1000)
    _fake_index(tmp_path, "notahash", 10)
    (tmp_path / "index" / "fedcba9876543210").symlink_to(keep_outside)
    (tmp_path / "renders").mkdir()
    (tmp_path / "renders" / "a.mp4").write_bytes(b"r")

    st = storage(tmp_path)
    assert st["items"][0]["bytes"] == 1000 and st["items"][0]["detail"] == "1 VOD"

    out = clear_storage(engine)
    assert out["freed_bytes"] >= 1000
    assert not (tmp_path / "index" / "0fdd7eeef912d0cd").exists()
    assert (tmp_path / "index" / "notahash").exists()
    assert (keep_outside / "precious.mp4").exists()
    assert (tmp_path / "renders" / "a.mp4").exists()


def test_storage_clear_refuses_while_jobs_run(tmp_path: Path) -> None:
    engine = Engine(tmp_path)
    _fake_index(tmp_path, "0fdd7eeef912d0cd", 10)
    engine.queue.submit("index", {"vod": "/x.mp4"})
    with pytest.raises(ValueError, match="running jobs"):
        clear_storage(engine)
    assert (tmp_path / "index" / "0fdd7eeef912d0cd").exists()


# ------------------------------------------------------------------ folders


def test_folders_and_vods(tmp_path: Path) -> None:
    for i, name in enumerate(["a.mp4", "b.MOV", "c.txt", ".hidden.mp4"]):
        f = tmp_path / name
        f.write_bytes(b"x")
        os.utime(f, (1000 + i, 1000 + i))
    assert inspect_folder(str(tmp_path)) == {"path": str(tmp_path), "exists": True, "videos": 3}
    assert inspect_folder(str(tmp_path / "missing"))["exists"] is False
    with pytest.raises(ValueError):
        inspect_folder("relative")
    assert [v["name"] for v in list_vods(tmp_path)] == ["b.MOV", "a.mp4"]


# ------------------------------------------------------------------ install job plumbing


def test_install_subprocess_is_cancellable(tmp_path: Path) -> None:
    q = JobQueue(tmp_path / "j.sqlite")
    job = q.submit("tier2.install", {})
    claimed = q.claim_next("w", ["tier2.install"])
    assert claimed is not None
    ctx = JobContext(q, claimed, "w")
    threading.Timer(0.3, lambda: q.cancel(job.id)).start()
    t0 = time.monotonic()
    with pytest.raises(Cancelled):
        _run_cancellable([sys.executable, "-c", "import time; time.sleep(30)"], ctx)
    assert time.monotonic() - t0 < 5

    q.submit("tier2.install", {})
    other = q.claim_next("w", ["tier2.install"])
    assert other is not None
    with pytest.raises(RuntimeError, match="failed: boom"):
        _run_cancellable([sys.executable, "-c", "import sys; sys.exit('boom')"], JobContext(q, other, "w"))


def test_ai_switches_reach_the_router(tmp_path: Path) -> None:
    assert ai_config(tmp_path).effective_order() == ("tier1", "tier2", "tier0")
    Settings(tmp_path).patch({"ai": {"tier1": False}})
    cfg = ai_config(tmp_path)
    assert cfg.effective_order() == ("tier2", "tier0") and cfg.cache_path == tmp_path / "ai_cache.sqlite"
    Settings(tmp_path).patch({"ai": {"tier2": False}, "default_preset": "shorts_1x1"})
    assert ai_config(tmp_path).effective_order() == ("tier0",)


def test_index_eta_from_rate() -> None:
    assert eta_from_rate(60, 0.25) == 180
    assert eta_from_rate(60, 0.01) is None  # too early to say
    assert eta_from_rate(2, 0.5) is None
    assert eta_from_rate(60, 1.0) is None
