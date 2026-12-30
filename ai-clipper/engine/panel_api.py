"""Daemon methods the panel needs beyond jobs: status, settings, storage, folders, Tier 2 install (M2.5)."""

from __future__ import annotations

import json
import logging
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from media.links import MAX_CLIP_LINKS, TWITCH_CLIPS
from styles.store import PresetStore

from .api import Engine
from .jobs import JobState
from .policy import EnginePolicy
from .settings import BUILD_PRESETS, NO_STYLE, ModelRouter, Settings
from .worker import Cancelled, JobContext

log = logging.getLogger("engine.panel_api")

VIDEO_EXT = {".mp4", ".mov", ".mkv", ".flv", ".ts", ".m4v"}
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


def tier2_status(enabled: bool, job: str | None) -> dict[str, Any]:
    """The optional model as Settings shows it: the offered one, or the earlier one on a Mac that can't run that."""
    from ai import models
    from ai.backends import tier2_python
    from ai.tasks import FINDS_LINES

    runs = tier2_python().exists()
    using = models.in_use()
    shown = models.OFFERED if models.fits(models.OFFERED) else using
    return {
        "enabled": enabled,
        "available": runs and models.downloaded(shown.id),
        "supported": models.fits(shown),
        "name": shown.name,
        "size_gb": shown.size_gb,
        "needs_gb": shown.needs_gb,
        "finds_parts": shown.id in FINDS_LINES,
        "using": using.name if runs and models.downloaded(using.id) else None,
        "install_job": job,
    }


_TIER1: dict[str, bool] = {}


def tier1_available() -> bool:
    if "ok" not in _TIER1:  # the answer can't change while the daemon runs
        from ai.backends import AppleFoundationBackend

        _TIER1["ok"] = AppleFoundationBackend().available()
    return _TIER1["ok"]


def ai_status(engine: Engine, settings: Settings) -> dict[str, Any]:
    s = settings.get()["ai"]
    installing = [j for j in engine.queue.list(states=[JobState.QUEUED, JobState.RUNNING], kind="tier2.install")]
    speech = [j for j in engine.queue.list(states=[JobState.QUEUED, JobState.RUNNING], kind="speech.install")]
    return {
        "speech": speech_status(speech[0].id if speech else None),
        "tier1": {"enabled": s["tier1"], "available": tier1_available(), "name": "Apple on-device model"},
        "tier2": tier2_status(s["tier2"], installing[0].id if installing else None),
        "tier3": {"enabled": False, "available": False, "name": "Cloud model"},
    }


def find_uv() -> str | None:
    """uv on PATH, else the one the installer bundles (…/Content Automator/bin/uv, next to runtime/python)."""
    bundled = Path(sys.prefix).parent.parent / "bin" / "uv"
    return shutil.which("uv") or (str(bundled) if bundled.is_file() else None)


def speech_status(install_job: str | None) -> dict[str, Any]:
    from ai import models

    missing = models.whisper_missing()
    return {
        "enabled": True,
        "available": not missing,
        "name": "Speech to text (Whisper)",
        "size_gb": round(sum(models.WHISPER[m] for m in missing or models.WHISPER), 1),
        "install_job": install_job,
    }


def run_install_speech(ctx: JobContext) -> dict[str, Any]:
    """Download the speech-to-text models at first run, instead of in the middle of the first edit (M7.1).
    The same Hugging Face downloads an edit makes; nothing new is fetched. In its own process, so it can stop."""
    from ai import models

    missing = models.whisper_missing()
    for i, size in enumerate(missing):
        ctx.progress(f"speech:{size}", 0.05 + 0.9 * i / len(missing))
        code = f"from faster_whisper.utils import download_model; download_model({size!r})"
        _run_cancellable([sys.executable, "-I", "-c", code], ctx)
    if models.whisper_missing():
        raise RuntimeError("the download ended, but the speech models aren't where they should be; try again")
    ctx.progress("speech:done", 0.99)
    return {"installed": True, "models": missing}


def can_install_tier2() -> None:
    from ai import models

    m = models.OFFERED
    if not models.fits(m):
        raise ValueError(
            f"{m.name} needs a Mac with {m.needs_gb} GB of memory, and this one has {models.memory_gb():.0f}"
        )


def run_install_tier2(ctx: JobContext) -> dict[str, Any]:
    """Create the Tier 2 env and download the model (the user asked for it in the panel; ADR 0007, 0050)."""
    from ai import models
    from ai.backends import tier2_python

    can_install_tier2()
    py = tier2_python()
    venv = py.parent.parent
    uv = find_uv()
    if uv is None:
        raise RuntimeError("uv isn't installed; install it from https://docs.astral.sh/uv/ and try again")
    steps: list[tuple[str, float, list[str]]] = [
        # on this interpreter (the installer's bundled Python, or the dev venv's), so uv fetches no Python
        ("tier2:env", 0.05, [uv, "venv", "-q", "--allow-existing", "-p", sys.executable, str(venv)]),
        ("tier2:packages", 0.15, [uv, "pip", "install", "-q", "-p", str(py), models.RUNTIME, "pydantic", "pillow"]),
        ("tier2:model", 0.45, [str(py), "-I", "-c", f"from mlx_vlm import load; load({models.OFFERED.id!r})"]),
    ]
    for stage, frac, cmd in steps:
        ctx.progress(stage, frac)
        _run_cancellable(cmd, ctx)
    if not (py.exists() and models.downloaded(models.OFFERED.id)):
        raise RuntimeError(f"the download ended, but {models.OFFERED.name} isn't where it should be; try again")
    ctx.progress("tier2:done", 0.99)
    return {"installed": True, "model": models.OFFERED.id}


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
    downloads = root / "references" / "downloads"
    if downloads.is_dir():
        n = sum(1 for f in downloads.iterdir() if f.is_file())
        items.append({
            "id": "ref_downloads",
            "label": "Reference downloads",
            "detail": f"{n} video{'s' if n != 1 else ''} downloaded to learn styles",
            "bytes": _size(downloads),
        })  # fmt: skip
    clearable = sum(int(i["bytes"]) for i in items)
    clips = root / TWITCH_CLIPS
    if clips.is_dir():  # footage, like a recording: the edits made from them need them
        n = sum(1 for f in clips.iterdir() if f.suffix == ".mp4")
        items.append({
            "id": "twitch_clips",
            "label": "Twitch clips",
            "detail": f"{n} clip{'s' if n != 1 else ''}. Your edits use these, so they stay",
            "bytes": _size(clips),
        })  # fmt: skip
    return {"items": items, "clearable_bytes": clearable}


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
    downloads = root / "references" / "downloads"
    if downloads.is_dir() and not downloads.is_symlink():
        for f in downloads.iterdir():
            if f.is_file() and not f.is_symlink():
                freed += f.stat().st_size
                f.unlink()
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


# ------------------------------------------------------------------ build


TARGETS = ("auto", "resolve", "ffmpeg")


def validate_build(p: dict[str, Any], known: Sequence[str] = BUILD_PRESETS) -> dict[str, Any]:
    """`known`: the preset slugs a build may use (builtins plus the user's presets)."""
    vod = str(p["vod"])
    out: dict[str, Any] = {"vod": vod, "target": str(p.get("target", "auto")), "ai": bool(p.get("ai", True))}
    if out["target"] not in TARGETS:
        raise ValueError(f"target must be one of {', '.join(TARGETS)}")
    if p.get("window") is not None:
        w = p["window"]
        if not (isinstance(w, list) and len(w) == 2 and all(isinstance(x, int | float) for x in w) and w[0] < w[1]):  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
            raise ValueError("window must be [start_s, end_s]")
        out["window"] = [float(w[0]), float(w[1])]  # pyright: ignore[reportUnknownArgumentType]
    elif isinstance(p.get("candidate"), int) and int(p["candidate"]) >= 1:
        out["candidate"] = int(p["candidate"])
    elif isinstance(p.get("clip"), str) and re.fullmatch(r"\d+-\d+", str(p["clip"])):
        out["clip"] = str(p["clip"])
    else:
        raise ValueError("give a detected clip, a candidate rank (1 = best) or a window")
    presets = p.get("presets")
    if presets is not None:
        if not isinstance(presets, list) or not presets or any(x not in known for x in presets):  # pyright: ignore[reportUnknownVariableType]
            raise ValueError(f"presets must be a list of {', '.join(known)}")
        out["presets"] = [str(x) for x in presets]  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
    if p.get("resolve_project"):
        out["resolve_project"] = str(p["resolve_project"])
    if p.get("title"):
        out["title"] = str(p["title"]).strip()[:80]
    if p.get("kind"):
        if not re.fullmatch(r"[a-z_]{2,20}", str(p["kind"])):
            raise ValueError("kind must be a clip type or activity, like funny or gameplay")
        out["kind"] = str(p["kind"])
    return out


def default_preset(settings: Settings) -> str:
    """What a build with no style named is made from: the usual style, or the builtin 9:16 one when that is
    "No style" or was deleted since."""
    slug = str(settings.get()["default_preset"])
    return slug if slug in PresetStore(settings.folder("styles")).slugs() else "shorts_9x16"


def build_handler(engine: Engine, settings: Settings) -> Callable[[JobContext], dict[str, Any]]:
    def run(ctx: JobContext) -> dict[str, Any]:
        from resolve_api.connect import running
        from styles.store import PresetStore

        from .build import build, plan_target
        from .edit import includes, where_to_build
        from .media_api import make_finder

        p = ctx.job.params
        there = running()
        target = where_to_build(str(p.get("target", "auto")), settings.get()["resolve"], there)
        resolve, render_with = plan_target(target, there)
        ctx.progress("build:plan", 0.02)
        window = p.get("window")
        presets = list(p.get("presets") or [])
        label: dict[str, Any] | None = {"title": p["title"]} if p.get("title") else None
        rank: int | None = None
        if p.get("clip"):
            clip = find_clip(engine, str(p["vod"]), str(p["clip"]))
            window = [clip["start"], clip["end"]]
            label = {k: clip[k] for k in ("title", "type", "hook", "tier")}
            rank = int(clip["rank"])
            presets = presets or ([clip["preset"]] if clip.get("preset") else [])
        results = build(
            engine.view(str(p["vod"])),
            presets=presets or [default_preset(settings)],
            window=(float(window[0]), float(window[1])) if window else None,
            candidate=p.get("candidate"),
            label=label,
            rank=rank,
            kind=p.get("kind"),
            library=settings.folder("library"),
            styles_dir=settings.folder("styles"),
            use_ai=bool(p.get("ai", True)),
            edits_root=engine.root / "edits",
            renders_root=settings.folder("renders"),
            resolve=resolve,
            resolve_project=p.get("resolve_project"),
            render_with=render_with,
            launch=target == "resolve",
            progress=lambda stage, f: ctx.progress(f"build:{stage}", min(0.99, 0.02 + 0.97 * f)),
            check=bool(p.get("check", True)),
            media=lambda: make_finder(settings, engine.root),
            adjust=includes(settings, PresetStore(settings.folder("styles"))),
        )
        deliverables: list[dict[str, Any]] = []
        for r in results:
            rs: dict[str, Any] = r.summary.get("resolve") or {}
            meta: dict[str, Any] = r.summary.get("label") or {}
            deliverables.append(
                {
                    "name": r.deliverable,
                    "video": str(r.video) if r.video else None,
                    "ir": str(r.ir_path),
                    "timeline": rs.get("timeline"),
                    "headless": bool(r.summary.get("headless")),
                    "resolve_closed": bool(r.summary.get("resolve_closed")),
                    "duration_s": r.summary.get("duration_s"),
                    "title": meta.get("title"),
                    "style": style_summary(r.summary.get("check")),
                    "inserts": insert_brief(r.summary.get("inserts")),
                }
            )
        return {"target": "resolve" if resolve else "ffmpeg", "deliverables": deliverables}

    return run


def insert_brief(ins: dict[str, Any] | None) -> dict[str, Any] | None:
    """Pass 6 for a Jobs row: how many were placed, the slots to fill, and the credits file."""
    if not ins:
        return None
    slots: list[dict[str, Any]] = ins.get("slots") or []
    return {
        "placed": int(ins.get("placed") or 0),
        "slots": [{"query": s.get("query"), "line": s.get("line"), "start_s": s.get("start_s")} for s in slots],
        "credits_file": ins.get("credits_file"),
    }


def style_summary(check: dict[str, Any] | None) -> dict[str, Any] | None:
    """The style check for a Jobs row: score, what's out of range, and the problems to look at."""
    if not check:
        return None
    out: dict[str, Any] = check.get("output") or {}
    metrics: list[dict[str, Any]] = out.get("metrics") or check.get("metrics") or []
    qc: list[dict[str, Any]] = [*(check.get("qc") or []), *(out.get("qc") or [])]
    return {
        "score": check.get("score"),
        "measured": bool(out),
        "off": [m["label"] for m in metrics if m["status"] in ("low", "high")],
        "issues": [q["message"] for q in qc if q["severity"] == "fail"],
        "warnings": [q["message"] for q in qc if q["severity"] == "warn"],
        "retries": max(0, len(check.get("tries") or []) - 1),
    }


# ------------------------------------------------------------------ detect clips (M3.3)


def find_clip(engine: Engine, vod: str, cid: str) -> dict[str, Any]:
    from .detect import load

    found = load(engine.index_dir(vod))
    clip = next((c for c in (found or {}).get("clips", []) if c["id"] == cid), None)
    if clip is None:
        raise KeyError(f"no detected clip {cid}; run Detect clips again")
    return clip


def detect_handler(engine: Engine) -> Callable[[JobContext], dict[str, Any]]:
    def run(ctx: JobContext) -> dict[str, Any]:
        from ai.router import Router

        from .detect import detect_clips, save_new
        from .settings import ai_config

        p = ctx.job.params
        d = engine.index_dir(str(p["vod"]))
        result = detect_clips(
            engine.view(str(p["vod"])),
            k=int(p.get("k", 15)),
            router=Router(ai_config(engine.root)),
            progress=lambda stage, f: ctx.progress(f"detect:{stage}", min(0.99, f)),
        )
        save_new(d, result)
        return {"vod_hash": result["vod_hash"], "clips": len(result["clips"]), "tiers": result["tiers"]}

    return run


def learn_handler(engine: Engine, settings: Settings) -> Callable[[JobContext], dict[str, Any]]:
    def run(ctx: JobContext) -> dict[str, Any]:
        from ai.router import Router
        from styles.learn import learn

        from .settings import ai_config

        slug = str(ctx.job.params["slug"])
        out = learn(
            PresetStore(settings.folder("styles")),
            slug,
            engine.root / "references",
            progress=lambda stage, f: ctx.progress(f"learn:{stage}", min(0.99, f)),
            router=Router(ai_config(engine.root)),
        )
        return {"slug": slug, "measured": out["measured"], "of": out["of"], "signature": out["signature"]}

    return run


def clips_list(engine: Engine, vod: str | None) -> dict[str, Any] | None:
    """Detected clips with their review state, for one VOD or the most recently detected one."""
    from .detect import load, reviews

    if vod:
        d = engine.index_dir(vod)
    else:
        found = sorted((engine.root / "index").glob("*/clips/detect.json"), key=lambda f: f.stat().st_mtime)
        if not found:
            return None
        d = found[-1].parent.parent
    result = load(d)
    if result is None:
        return None
    state = reviews(d)
    for c in result["clips"]:
        c["status"] = state.get(c["id"])
    result["name"] = Path(str(result.get("vod") or d.name)).name
    return result


def _open(cmd: list[str]) -> None:
    subprocess.run(cmd, check=False, timeout=10)


def reveal(path: str, allowed: list[Path], opener: Callable[[list[str]], Any] | None = None) -> dict[str, Any]:
    """Show a render in Finder; only files under the renders folders."""
    p = Path(path).expanduser().resolve()
    if not any(p.is_relative_to(a.expanduser().resolve()) for a in allowed):
        raise ValueError("can only show files in the Renders or Presets folders")
    if not p.exists():
        raise FileNotFoundError(f"{p.name} isn't there any more")
    (opener or _open)(["open", "-R", str(p)])
    return {"ok": True}


# ------------------------------------------------------------------ twitch (M3.1)


class TwitchConnect:
    """Device-code login for the panel. The device code stays in the daemon; the panel only sees the
    short user code and the activation link."""

    def __init__(
        self,
        settings: Settings,
        store: Any = None,
        post: Any = None,
        opener: Callable[[list[str]], Any] | None = None,
        helix: Callable[[str, str], Any] | None = None,
    ) -> None:
        from twitch.auth import Keychain

        self.settings = settings
        self.store = store or Keychain()
        self._post = post
        self._open = opener or _open
        self._helix = helix
        self._pending: dict[str, Any] | None = None

    def _client_id(self) -> str:
        return str(self.settings.get()["twitch"]["client_id"]).strip()

    def status(self) -> dict[str, Any]:
        tok = self.store.get()
        return {
            "client_id_set": bool(self._client_id()),
            "connected": bool(tok),
            "login": (tok or {}).get("login"),
            "pending": self._pending is not None,
        }

    def start(self, p: dict[str, Any]) -> dict[str, Any]:
        from twitch.auth import start_device

        if p.get("client_id"):
            cid = str(p["client_id"]).strip()
            if not re.fullmatch(r"[a-z0-9]{20,40}", cid):
                raise ValueError("that doesn't look like a Twitch client ID (30 letters and digits)")
            self.settings.patch({"twitch": {"client_id": cid}})
        cid = self._client_id()
        if not cid:
            raise ValueError("add your Twitch app's client ID first")
        r = start_device(cid, self._post) if self._post else start_device(cid)
        self._pending = {**r, "started": time.monotonic()}
        return {
            "user_code": r["user_code"],
            "verification_uri": r["verification_uri"],
            "expires_in": r.get("expires_in", 1800),
        }

    def poll(self, _: dict[str, Any]) -> dict[str, Any]:
        from twitch.auth import poll_device
        from twitch.helix import Helix

        pend = self._pending
        if pend is None:
            return {"state": "connected" if self.store.get() else "idle"}
        if time.monotonic() - float(pend["started"]) > float(pend.get("expires_in", 1800)):
            self._pending = None
            return {"state": "expired"}
        cid = self._client_id()
        tok = (
            poll_device(cid, str(pend["device_code"]), self._post)
            if self._post
            else poll_device(cid, str(pend["device_code"]))
        )
        if tok is None:
            return {"state": "pending"}
        api = (self._helix or Helix)(cid, str(tok["access_token"]))
        me = api.me()
        tok["login"] = me.get("login")
        tok["user_id"] = me.get("id")
        self.store.set(tok)
        self._pending = None
        return {"state": "connected", "login": tok["login"]}

    def video(self, vod_id: str) -> dict[str, Any]:
        """A stream's page, through the user's own Twitch connection."""
        from twitch.auth import valid_token
        from twitch.helix import Helix

        cid = self._client_id()
        token = valid_token(cid, self.store) if cid else None
        if not token:
            raise ValueError("Twitch isn't connected")
        return dict((self._helix or Helix)(cid, token).video(vod_id))

    def open_activate(self, _: dict[str, Any]) -> dict[str, Any]:
        uri = str((self._pending or {}).get("verification_uri") or "https://www.twitch.tv/activate")
        host = urllib.parse.urlparse(uri)
        if host.scheme != "https" or host.netloc not in ("www.twitch.tv", "twitch.tv", "id.twitch.tv"):
            raise ValueError("unexpected Twitch activation link")
        self._open(["open", uri])
        return {"ok": True}

    def disconnect(self, _: dict[str, Any]) -> dict[str, Any]:
        self.store.delete()
        self._pending = None
        return self.status()


# ------------------------------------------------------------------ registration


def register(
    daemon: Any,
    engine: Engine,
    *,
    resolve_status: ResolveStatus | None = None,
    policy: EnginePolicy | None = None,
    opener: Callable[[list[str]], Any] | None = None,
    twitch: TwitchConnect | None = None,
    media_keys: Any = None,
) -> Settings:
    """Add the panel methods to a Daemon and the Tier 2 install and build handlers to the engine."""
    settings = Settings(engine.root)
    status = resolve_status or ResolveStatus()
    pol = policy or EnginePolicy(settings)
    tw = twitch or TwitchConnect(settings, opener=opener)
    engine.register("tier2.install", run_install_tier2)
    engine.register("speech.install", run_install_speech)
    engine.register("build", build_handler(engine, settings))
    engine.register("detect", detect_handler(engine))
    engine.register("learn", learn_handler(engine, settings))

    def clips_job(ctx: JobContext) -> dict[str, Any]:
        from ai.router import Router

        from .moments import find_clips
        from .settings import ai_config

        return find_clips(ctx, engine=engine, router=Router(ai_config(engine.root)))

    engine.register("chat.clips", clips_job)

    def twitch_clip_job(ctx: JobContext) -> dict[str, Any]:
        from media.links import download_clip

        urls: list[str] = ctx.job.params["urls"]
        paths: list[str] = []
        for i, url in enumerate(urls):

            def got(f: float, i: int = i) -> None:
                ctx.progress("twitch.clip", (i + f) / len(urls))

            got(0.0)
            paths.append(str(download_clip(url, engine.root / TWITCH_CLIPS, progress=got)))
        return {"paths": paths}

    engine.register("twitch.clip", twitch_clip_job)
    polish_svc: list[Any] = []  # set once register_polish has run, below

    def edit_job(ctx: JobContext) -> dict[str, Any]:
        from resolve_api.connect import running

        from .edit import run_edit

        return run_edit(ctx, engine=engine, settings=settings, polish=lambda: polish_svc[0], resolve_running=running)

    engine.register("edit", edit_job)

    def edit_resolve_job(ctx: JobContext) -> dict[str, Any]:
        from .edit import open_in_resolve

        return open_in_resolve(ctx, svc=polish_svc[0], renders=settings.folder("renders"))

    engine.register("edit.resolve", edit_resolve_job)

    def edit_render_job(ctx: JobContext) -> dict[str, Any]:
        from .edit import render_version

        return render_version(ctx, svc=polish_svc[0], renders=settings.folder("renders"))

    engine.register("edit.render", edit_render_job)

    def submit_detect(p: dict[str, Any]) -> dict[str, Any]:
        from index.vod import vod_hash

        from .daemon import _job  # pyright: ignore[reportPrivateUsage]

        vod = str(p["vod"])
        engine.index_dir(vod)
        k = int(p.get("k", 15))
        if not 1 <= k <= 50:
            raise ValueError("k must be between 1 and 50")
        h = vod if re.match(r"^[0-9a-f]{16}$", vod) else vod_hash(Path(vod).expanduser())
        return _job(engine.queue.submit("detect", {"vod": vod, "k": k}, dedupe_key=f"detect:{h}"))

    def submit_clip(p: dict[str, Any]) -> dict[str, Any]:
        """Download Twitch clips the user pasted, to edit them."""
        from media.links import clip_slug

        from .daemon import _job  # pyright: ignore[reportPrivateUsage]

        urls = [str(u) for u in p["urls"]]
        if not 1 <= len(urls) <= MAX_CLIP_LINKS or not all(clip_slug(u) for u in urls):
            raise ValueError(f"give 1 to {MAX_CLIP_LINKS} links to Twitch clips")
        return _job(engine.queue.submit("twitch.clip", {"urls": urls}, dedupe_key=f"twitch.clip:{json.dumps(urls)}"))

    def have_clip(p: dict[str, Any]) -> dict[str, Any]:
        """The file of a Twitch clip that was downloaded before."""
        from media.links import clip_file

        found = clip_file(str(p["url"]), engine.root / TWITCH_CLIPS)
        return {"path": str(found) if found else None}

    def submit_find_clips(p: dict[str, Any]) -> dict[str, Any]:
        from .daemon import _job  # pyright: ignore[reportPrivateUsage]
        from .moments import validate

        params = validate(p)
        return _job(engine.queue.submit("chat.clips", params, dedupe_key=f"clips:{json.dumps(params, sort_keys=True)}"))

    def clip_video(p: dict[str, Any]) -> dict[str, Any]:
        """One clip as a small video the panel can play."""
        from .moments import clip_file

        vod = str(p["vod"])
        return {"path": str(clip_file(engine.view(vod), find_clip(engine, vod, str(p["id"]))))}

    def review(p: dict[str, Any]) -> dict[str, Any]:
        from .detect import set_review

        status = p.get("status")
        return {
            "reviews": set_review(
                engine.index_dir(str(p["vod"])), str(p["id"]), None if status is None else str(status)
            )
        }

    def list_segments_rpc(p: dict[str, Any]) -> dict[str, Any]:
        from .segments import list_segments

        vod = str(p["vod"])
        view = engine.view(vod)
        segs = list_segments(view, str(p.get("source", "detected")), str(p.get("text", "")))
        return {"vod": view.manifest["vod"].get("path"), "vod_hash": view.manifest["vod"]["hash"], "segments": segs}

    def preview_clip(p: dict[str, Any]) -> dict[str, Any]:
        from .preview import preview

        clip = find_clip(engine, str(p["vod"]), str(p["id"]))
        vod = Path(str(engine.view(str(p["vod"])).manifest["vod"]["path"]))
        if not vod.exists():
            raise FileNotFoundError(f"the VOD moved or was deleted: {vod}")
        return preview(vod, float(clip["start"]), float(clip["end"]))

    def submit_build(p: dict[str, Any]) -> dict[str, Any]:
        from index.vod import vod_hash

        from .daemon import _job  # pyright: ignore[reportPrivateUsage]

        params = validate_build(p, presets_store().slugs())
        engine.index_dir(params["vod"])  # fails early, in words, if the VOD isn't indexed
        key = json.dumps({k: v for k, v in params.items() if k != "vod"}, sort_keys=True)
        h = params["vod"] if re.match(r"^[0-9a-f]{16}$", params["vod"]) else vod_hash(Path(params["vod"]).expanduser())
        return _job(engine.queue.submit("build", params, dedupe_key=f"build:{h}:{key}"))

    def presets_store() -> PresetStore:
        return PresetStore(settings.folder("styles"))

    def edit_understand(p: dict[str, Any]) -> dict[str, Any]:
        """New edit: the guidance read back as chips, instantly and with no AI."""
        from .edit import understand

        aspect: str | None = None
        if p.get("style"):
            store = presets_store()
            if str(p["style"]) in store.slugs():
                aspect = str(store.pack(str(p["style"])).format.aspect)
        return understand(str(p.get("guidance") or ""), style_aspect=aspect).to_json()

    def edit_footage(path: str, index_root: Path) -> dict[str, Any]:
        from .edit import footage_list

        ours = [settings.folder(k) for k in ("renders", "library", "styles")] + [engine.root]
        return footage_list(path, index_root, exclude=ours)

    def submit_edit_resolve(p: dict[str, Any]) -> dict[str, Any]:
        from .daemon import _job  # pyright: ignore[reportPrivateUsage]

        job, deliv = str(p.get("job") or ""), str(p.get("deliverable") or "")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", job) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", deliv):
            raise ValueError("job and deliverable are ids")
        params: dict[str, Any] = {"job": job, "deliverable": deliv}
        if p.get("version") is not None:
            params["version"] = int(p["version"])
        key = f"edit.resolve:{job}:{deliv}:{params.get('version', 'current')}"
        return _job(engine.queue.submit("edit.resolve", params, dedupe_key=key))

    def submit_edit_render(p: dict[str, Any]) -> dict[str, Any]:
        from .daemon import _job  # pyright: ignore[reportPrivateUsage]

        job, deliv = str(p.get("job") or ""), str(p.get("deliverable") or "")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", job) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", deliv):
            raise ValueError("job and deliverable are ids")
        store = polish_svc[0].store
        version = int(p.get("version") or store.current(job, deliv) or 0)
        if version not in store.versions(job, deliv):
            raise ValueError("there's no edit with that id")
        params = {"job": job, "deliverable": deliv, "version": version}
        return _job(engine.queue.submit("edit.render", params, dedupe_key=f"edit.render:{job}:{deliv}:{version}"))

    def submit_edit(p: dict[str, Any]) -> dict[str, Any]:
        from .daemon import _job  # pyright: ignore[reportPrivateUsage]
        from .edit import validate

        params = validate(p, presets_store().slugs())
        key = json.dumps(params, sort_keys=True)
        return _job(engine.queue.submit("edit", params, dedupe_key=f"edit:{key}"))

    def set_settings(p: dict[str, Any]) -> dict[str, Any]:
        if "default_preset" in p and p["default_preset"] not in (NO_STYLE, *presets_store().slugs()):
            raise ValueError("there's no preset with that id")
        return settings.patch(dict(p))

    def presets_export(p: dict[str, Any]) -> dict[str, Any]:
        dest = Path(str(p.get("dest") or settings.folder("styles") / "Exports")).expanduser()
        if not dest.is_absolute():
            raise ValueError("dest must be an absolute folder")
        return {"path": str(presets_store().export(str(p["slug"]), dest))}

    def submit_learn(p: dict[str, Any]) -> dict[str, Any]:
        from .daemon import _job  # pyright: ignore[reportPrivateUsage]

        slug = str(p["slug"])
        store = presets_store()
        if slug not in store.slugs():
            raise ValueError("there's no preset with that id")
        if store.is_builtin(slug):
            raise ValueError("built-in presets can't learn; duplicate it first")
        if not store.refs(slug)["refs"]:
            raise ValueError("add a reference first")
        name = store.summary(slug)["name"]
        return _job(engine.queue.submit("learn", {"slug": slug, "name": name}, dedupe_key=f"learn:{slug}"))

    def open_report(p: dict[str, Any]) -> dict[str, Any]:
        """Open a preset's style report in the browser. Only that file: the panel never passes a path."""
        f = presets_store().folder(str(p["slug"])) / "report.html"
        if not f.is_file():
            raise FileNotFoundError("there's no style report yet: learn the style first")
        (opener or _open)(["open", str(f)])
        return {"ok": True}

    def submit_tier2(_: dict[str, Any]) -> dict[str, Any]:
        from .daemon import _job  # pyright: ignore[reportPrivateUsage]

        can_install_tier2()
        return _job(engine.queue.submit("tier2.install", {}, dedupe_key="tier2.install"))

    def submit_speech(_: dict[str, Any]) -> dict[str, Any]:
        from .daemon import _job  # pyright: ignore[reportPrivateUsage]

        return _job(engine.queue.submit("speech.install", {}, dedupe_key="speech.install"))

    methods: dict[str, Callable[[dict[str, Any]], Any]] = {
        "resolve.status": lambda p: status.get(),
        "settings.get": lambda p: settings.get(),
        "settings.set": set_settings,
        "ai.status": lambda p: ai_status(engine, settings),
        "ai.installTier2": submit_tier2,
        "ai.installSpeech": submit_speech,
        "storage.get": lambda p: storage(engine.root),
        "storage.clear": lambda p: clear_storage(engine),
        "folders.inspect": lambda p: inspect_folder(str(p["path"])),
        "vods.list": lambda p: list_vods(settings.folder("vods"), int(p.get("limit", 50))),
        "engine.status": lambda p: pol.status(),
        "build.submit": submit_build,
        "clips.detect": submit_detect,
        "clips.find": submit_find_clips,
        "clips.video": clip_video,
        "clips.list": lambda p: clips_list(engine, str(p["vod"]) if p.get("vod") else None),
        "clips.review": review,
        "clips.preview": preview_clip,
        "segments.list": list_segments_rpc,
        "presets.list": lambda p: {"presets": presets_store().list()},
        "presets.get": lambda p: presets_store().get(str(p["slug"])),
        "presets.create": lambda p: presets_store().create(str(p["name"]), str(p.get("base") or "shorts_9x16")),
        "presets.duplicate": lambda p: presets_store().duplicate(str(p["slug"]), p.get("name")),
        "presets.rename": lambda p: presets_store().rename(str(p["slug"]), str(p["name"])),
        "presets.update": lambda p: presets_store().update(str(p["slug"]), dict(p["patch"])),
        "presets.values": lambda p: presets_store().values(str(p["slug"]), dict(p["patch"])),
        "presets.putBack": lambda p: presets_store().put_back(str(p["slug"]), dict(p["was"]), dict(p["now"])),
        "presets.delete": lambda p: presets_store().delete(str(p["slug"])),
        "presets.addRef": lambda p: presets_store().add_ref(str(p["slug"]), str(p["value"])),
        "presets.removeRef": lambda p: presets_store().remove_ref(str(p["slug"]), str(p["id"])),
        "presets.export": presets_export,
        "presets.import": lambda p: presets_store().import_zip(Path(str(p["path"]))),
        "presets.learn": submit_learn,
        "presets.openReport": open_report,
        "edit.understand": edit_understand,
        "edit.start": submit_edit,
        "edit.resolve": submit_edit_resolve,
        "edit.render": submit_edit_render,
        "edit.footage": lambda p: edit_footage(str(p.get("path") or ""), engine.root / "index"),
        "twitch.status": lambda p: tw.status(),
        "twitch.connectStart": tw.start,
        "twitch.connectPoll": tw.poll,
        "twitch.clip": submit_clip,
        "twitch.haveClip": have_clip,
        "twitch.openActivate": tw.open_activate,
        "twitch.disconnect": tw.disconnect,
        "files.reveal": lambda p: reveal(
            str(p["path"]), [settings.folder("renders"), engine.root / "renders", settings.folder("styles")], opener
        ),
    }
    for name, fn in methods.items():
        daemon.add_method(name, _telling(daemon, fn) if name in CHANGES_SETTINGS else fn)
    from .media_api import register_media

    register_media(daemon, engine, settings, media_keys)
    from .polish_api import register_polish

    polish_svc.append(register_polish(daemon, engine, settings, router=ModelRouter.of(settings, engine.root)))
    from .chat_api import register_chat
    from .export_api import register_export

    register_export(daemon, engine, settings)
    register_chat(daemon, engine, settings, pol)
    return settings


# Every open window reads its settings and styles again after one of these, whoever asked for it.
CHANGES_SETTINGS = {
    "settings.set",
    "presets.create",
    "presets.duplicate",
    "presets.rename",
    "presets.update",
    "presets.putBack",
    "presets.delete",
    "presets.addRef",
    "presets.removeRef",
    "presets.import",
}


def _telling(daemon: Any, fn: Callable[[dict[str, Any]], Any]) -> Callable[[dict[str, Any]], Any]:
    def run(p: dict[str, Any]) -> Any:
        out = fn(p)
        daemon.publish("settings.event", {})
        return out

    return run
