"""Daemon methods the panel needs beyond jobs: status, settings, storage, folders, Tier 2 install (M2.5)."""

from __future__ import annotations

import logging
import re
import shutil
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .api import Engine
from .jobs import JobState
from .settings import Settings
from .worker import Cancelled, JobContext

log = logging.getLogger("engine.panel_api")

VIDEO_EXT = {".mp4", ".mov", ".mkv", ".flv", ".ts", ".m4v"}
TIER2_MODEL = "mlx-community/Qwen3.5-2B-4bit"
TIER2_GB = 2.4  # 1.6 GB weights + 0.8 GB MLX env (ADR 0007)
_HASH_DIR = re.compile(r"^[0-9a-f]{16}$")


# ------------------------------------------------------------------ resolve


class ResolveStatus:
    """Cached Resolve reachability (a probe costs < 20 ms closed, more when open; the panel polls)."""

    def __init__(self, ttl_s: float = 3.0, probe: Callable[[], dict[str, Any]] | None = None) -> None:
        self.ttl_s = ttl_s
        self._probe = probe or probe_resolve_status
        self._at = 0.0
        self._value: dict[str, Any] = {}
        self._lock = threading.Lock()

    def get(self) -> dict[str, Any]:
        with self._lock:
            if time.monotonic() - self._at > self.ttl_s:
                self._value = self._probe()
                self._at = time.monotonic()
            return dict(self._value)


def probe_resolve_status() -> dict[str, Any]:
    from resolve_api.connect import installed, try_connect

    if not installed():
        return {"state": "missing"}
    try:
        raw = try_connect()
    except Exception as e:  # noqa: BLE001
        log.warning("resolve probe failed", extra={"error": str(e)})
        raw = None
    if raw is None:
        return {"state": "offline"}
    from resolve_api.objects import ResolveApp

    try:
        app = ResolveApp(raw)
        proj = app.current_project()
        return {
            "state": "connected",
            "product": app.product,
            "version": app.version,
            "studio": app.is_studio,
            "project": proj.name if proj else None,
        }
    except Exception as e:  # noqa: BLE001
        return {"state": "offline", "error": f"{type(e).__name__}: {e}"}


# ------------------------------------------------------------------ ai


def tier2_installed() -> bool:
    from ai.backends import tier2_python

    if not tier2_python().exists():
        return False
    snap = Path.home() / ".cache/huggingface/hub" / f"models--{TIER2_MODEL.replace('/', '--')}" / "snapshots"
    return any(p.exists() for p in snap.glob("*/model.safetensors"))


_TIER1: dict[str, bool] = {}


def tier1_available() -> bool:
    if "ok" not in _TIER1:  # the answer can't change while the daemon runs
        from ai.backends import AppleFoundationBackend

        _TIER1["ok"] = AppleFoundationBackend().available()
    return _TIER1["ok"]


def ai_status(engine: Engine, settings: Settings) -> dict[str, Any]:
    s = settings.get()["ai"]
    installing = [j for j in engine.queue.list(states=[JobState.QUEUED, JobState.RUNNING], kind="tier2.install")]
    return {
        "tier1": {"enabled": s["tier1"], "available": tier1_available(), "name": "Apple on-device model"},
        "tier2": {
            "enabled": s["tier2"],
            "available": tier2_installed(),
            "name": "Qwen3.5 2B",
            "size_gb": TIER2_GB,
            "install_job": installing[0].id if installing else None,
        },
        "tier3": {"enabled": False, "available": False, "name": "Cloud model"},
    }


def run_install_tier2(ctx: JobContext) -> dict[str, Any]:
    """Create the Tier 2 env and download the model (the user asked for it in the panel; ADR 0007)."""
    from ai.backends import tier2_python

    py = tier2_python()
    venv = py.parent.parent
    uv = shutil.which("uv")
    if uv is None:
        raise RuntimeError("uv isn't installed; install it from https://docs.astral.sh/uv/ and try again")
    steps: list[tuple[str, float, list[str]]] = [
        ("tier2:env", 0.05, [uv, "venv", "-q", "--allow-existing", "-p", "3.13", str(venv)]),
        ("tier2:packages", 0.15, [uv, "pip", "install", "-q", "-p", str(py), "mlx-vlm", "pydantic", "pillow"]),
        ("tier2:model", 0.45, [str(py), "-I", "-c", f"from mlx_vlm import load; load({TIER2_MODEL!r})"]),
    ]
    for stage, frac, cmd in steps:
        ctx.progress(stage, frac)
        _run_cancellable(cmd, ctx)
    ctx.progress("tier2:done", 0.99)
    return {"installed": tier2_installed(), "model": TIER2_MODEL}


def _run_cancellable(cmd: list[str], ctx: JobContext) -> None:
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    try:
        while proc.poll() is None:
            try:
                ctx.check_cancelled()
            except Cancelled:
                proc.terminate()
                proc.wait(timeout=10)
                raise
            time.sleep(0.5)
        if proc.returncode != 0:
            err = (proc.stderr.read() if proc.stderr else "").strip().splitlines()
            raise RuntimeError(f"{Path(cmd[0]).name} failed: {err[-1] if err else proc.returncode}")
    finally:
        if proc.poll() is None:
            proc.kill()


# ------------------------------------------------------------------ storage


def _size(p: Path) -> int:
    if p.is_file():
        return p.stat().st_size
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file() and not f.is_symlink())


def _is_index_dir(d: Path, index: Path) -> bool:
    """A hash-named real directory that lives directly under the data dir's index/ (never a symlink)."""
    return d.is_dir() and not d.is_symlink() and bool(_HASH_DIR.match(d.name)) and d.resolve().parent == index.resolve()


def storage(root: Path) -> dict[str, Any]:
    index = root / "index"
    vods = [d for d in index.iterdir() if _is_index_dir(d, index)] if index.exists() else []
    cache = root / "ai_cache.sqlite"
    items = [
        {
            "id": "index",
            "label": "VOD indexes",
            "detail": f"{len(vods)} VOD{'s' if len(vods) != 1 else ''}",
            "bytes": sum(_size(d) for d in vods),
        },
        {
            "id": "ai_cache",
            "label": "AI answers",
            "detail": "Saved model answers",
            "bytes": _size(cache) if cache.exists() else 0,
        },
    ]
    return {"items": items, "clearable_bytes": sum(int(i["bytes"]) for i in items)}


def clear_storage(engine: Engine) -> dict[str, Any]:
    """Delete VOD indexes and cached AI answers. Never VODs, renders, edits, models or Resolve projects."""
    busy = engine.queue.list(states=[JobState.QUEUED, JobState.RUNNING])
    if busy:
        raise ValueError("finish or cancel the running jobs first")
    root = engine.root.resolve()
    index = root / "index"
    freed = 0
    if index.exists():
        for d in index.iterdir():
            if _is_index_dir(d, index):
                freed += _size(d)
                shutil.rmtree(d)
    cache = root / "ai_cache.sqlite"
    if cache.exists():
        import sqlite3

        before = cache.stat().st_size
        c = sqlite3.connect(cache, timeout=30)
        try:
            with c:
                c.execute("DELETE FROM ai_cache")
            c.execute("VACUUM")
        finally:
            c.close()
        freed += max(0, before - cache.stat().st_size)
    log.info("storage cleared", extra={"freed": freed})
    return {"freed_bytes": freed, **storage(root)}


# ------------------------------------------------------------------ folders


def inspect_folder(path: str) -> dict[str, Any]:
    p = Path(path).expanduser()
    if not p.is_absolute():
        raise ValueError("path must be absolute")
    if not p.is_dir():
        return {"path": str(p), "exists": False, "videos": 0}
    n = sum(1 for f in p.iterdir() if f.is_file() and f.suffix.lower() in VIDEO_EXT)
    return {"path": str(p), "exists": True, "videos": n}


def list_vods(folder: Path, limit: int = 50) -> list[dict[str, Any]]:
    if not folder.is_dir():
        return []
    files = [f for f in folder.iterdir() if f.is_file() and f.suffix.lower() in VIDEO_EXT and f.name[0] != "."]
    files.sort(key=lambda f: f.stat().st_mtime, reverse=True)
    out: list[dict[str, Any]] = []
    for f in files[:limit]:
        st = f.stat()
        out.append({"path": str(f), "name": f.name, "bytes": st.st_size, "mtime": st.st_mtime})
    return out


# ------------------------------------------------------------------ registration


def register(daemon: Any, engine: Engine, *, resolve_status: ResolveStatus | None = None) -> Settings:
    """Add the panel methods to a Daemon and the Tier 2 install handler to the engine."""
    settings = Settings(engine.root)
    status = resolve_status or ResolveStatus()
    engine.register("tier2.install", run_install_tier2)

    def submit_tier2(_: dict[str, Any]) -> dict[str, Any]:
        from .daemon import _job  # pyright: ignore[reportPrivateUsage]

        return _job(engine.queue.submit("tier2.install", {}, dedupe_key="tier2.install"))

    methods: dict[str, Callable[[dict[str, Any]], Any]] = {
        "resolve.status": lambda p: status.get(),
        "settings.get": lambda p: settings.get(),
        "settings.set": lambda p: settings.patch(dict(p)),
        "ai.status": lambda p: ai_status(engine, settings),
        "ai.installTier2": submit_tier2,
        "storage.get": lambda p: storage(engine.root),
        "storage.clear": lambda p: clear_storage(engine),
        "folders.inspect": lambda p: inspect_folder(str(p["path"])),
        "vods.list": lambda p: list_vods(settings.folder("vods"), int(p.get("limit", 50))),
    }
    for name, fn in methods.items():
        daemon.add_method(name, fn)
    return settings
