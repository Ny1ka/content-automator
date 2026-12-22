"""Daemon methods for the media library (M5.1–M5.2): status, rescan, the MobileCLIP download.

- `media.status`: the library (files per folder, how many are searchable by picture), the model, sources.
- `media.scan`: a `library.scan` job (Vision on new files; CLIP vectors when the model is installed).
- `media.installClip`: a `clip.install` job, the one-time 110 MB download (Nyika approved, 2026-12-22).
- `media.search`: search the library (the panel's slot filler uses it in Phase 6).
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .jobs import JobState
from .settings import Settings
from .worker import JobContext

if TYPE_CHECKING:
    from media.library import Library


def library(settings: Settings, root: Path) -> Library:
    from media.library import Library

    return Library(settings.folder("library"), root=root)


def media_status(engine: Any, settings: Settings) -> dict[str, Any]:
    from media import clip

    root: Path = engine.root
    lib = library(settings, root)
    try:
        st = lib.status()
    finally:
        lib.close()
    jobs = engine.queue.list(states=[JobState.QUEUED, JobState.RUNNING])
    installing = next((j.id for j in jobs if j.kind == "clip.install"), None)
    scanning = next((j.id for j in jobs if j.kind == "library.scan"), None)
    return {
        "library": {**st, "scan_job": scanning},
        "clip": {
            "installed": clip.installed(root),
            "name": "Picture search (MobileCLIP S0)",
            "size_mb": round(clip.TOTAL_BYTES / 1e6),
            "install_job": installing,
        },
        "sources": settings.get()["media_sources"],
    }


def run_library_scan(settings: Settings) -> Callable[[JobContext], dict[str, Any]]:
    def handler(ctx: JobContext) -> dict[str, Any]:
        from media.library import clip_embedder, vision_rows

        lib = library(settings, settings.path.parent)
        try:
            embed = clip_embedder(lib.root)
            res = lib.scan(analyze=vision_rows, embed=embed, progress=lambda f, m: _step(ctx, f, m))
            extra = lib.embed_missing(embed) if embed else 0
            return {**res.to_json(), "embedded_later": extra, **lib.status()}
        finally:
            lib.close()

    return handler


def _step(ctx: JobContext, frac: float, msg: str) -> None:
    ctx.progress(f"library:{msg}", 0.05 + 0.9 * frac)


def run_clip_install(ctx: JobContext) -> dict[str, Any]:
    from media import clip

    ctx.progress("clip:download", 0.01)
    d = clip.download(lambda f, msg: ctx.progress(f"clip:{msg}", 0.01 + 0.97 * f))
    return {"installed": clip.installed(), "folder": str(d)}


def register_media(daemon: Any, engine: Any, settings: Settings) -> None:
    from .daemon import _job  # pyright: ignore[reportPrivateUsage]

    engine.register("library.scan", run_library_scan(settings))
    engine.register("clip.install", run_clip_install)

    def search(p: dict[str, Any]) -> dict[str, Any]:
        from media.search import search as run

        lib = library(settings, engine.root)
        try:
            kinds = [str(k) for k in p["kinds"]] if p.get("kinds") else None
            hits = run(lib, str(p["query"]), kinds=kinds, k=int(p.get("k", 6)))
            return {"results": [h.to_json() for h in hits]}
        finally:
            lib.close()

    methods: dict[str, Callable[[dict[str, Any]], Any]] = {
        "media.status": lambda p: media_status(engine, settings),
        "media.scan": lambda p: _job(engine.queue.submit("library.scan", {}, dedupe_key="library.scan")),
        "media.installClip": lambda p: _job(engine.queue.submit("clip.install", {}, dedupe_key="clip.install")),
        "media.search": search,
    }
    for name, fn in methods.items():
        daemon.add_method(name, fn)
