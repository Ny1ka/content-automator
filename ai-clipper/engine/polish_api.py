"""Daemon methods for the Polish tab (M6.3–M6.6).

- `polish.selection`: the range from Resolve's In/Out on the current timeline (or a duration marker with a
  note: several make a review pass), with its chips, lanes, transcript and versions. Without Resolve the
  caller names the job, deliverable, version and range.
- `polish.request`: a plan (or a question, or "nothing to change") for a request on a range.
- `polish.apply`: a `polish.apply` job: the next version, patched into Resolve or rendered with FFmpeg.
- `polish.discard`, `polish.versions`, `polish.revert`: the plan card's Discard, the VersionList, undo.
- `polish.suggestions`, `polish.dismiss`: preset changes proposed from repeated corrections (M6.6).
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

from edit_ir import Span, seconds_to_frames

from .polish import PolishService, Selection
from .settings import Settings
from .worker import JobContext

log = logging.getLogger("engine.polish_api")


def read_resolve_selection() -> dict[str, Any]:
    """The current Resolve timeline's name, In/Out and noted duration markers (ADR 0003)."""
    from resolve_api import ResolveApp, try_connect

    raw = try_connect()
    if raw is None:
        return {"state": "offline"}
    app = ResolveApp(raw)
    proj = app.current_project()
    tl = proj.current_timeline() if proj else None
    if tl is None:
        return {"state": "no_timeline"}
    markers = [
        {
            "in": int(f),
            "out": int(f) + int(m.get("duration", 1)),
            "note": str(m.get("note") or m.get("name") or "").strip(),
        }
        for f, m in sorted(tl.markers().items())
        if int(m.get("duration", 1)) > 1 and str(m.get("note") or m.get("name") or "").strip()
    ]
    return {"state": "ok", "project": proj.name if proj else None, "timeline": tl.name, "in_out": tl.mark_in_out(),
            "markers": markers}  # fmt: skip


def _selection(svc: PolishService, p: dict[str, Any]) -> Selection:
    job, deliv = str(p["job"]), str(p["deliverable"])
    version = int(p.get("version") or svc.store.current(job, deliv) or 0)
    ir = svc.store.load(job, deliv, version)
    fps = ir.timeline.fps
    if "in" in p and "out" in p:
        a, b = int(p["in"]), int(p["out"])
    else:
        a, b = seconds_to_frames(float(p["in_s"]), fps), seconds_to_frames(float(p["out_s"]), fps)
    a, b = max(0, a), min(ir.duration, b)
    if b <= a:
        raise ValueError("the range is empty: set In and Out on the timeline")
    targets: list[Any] = list(p.get("targets") or [])
    return Selection(job, deliv, version, Span(a, b), [str(t) for t in targets])


def selection(svc: PolishService, p: dict[str, Any], reader: Any = read_resolve_selection) -> dict[str, Any]:
    if p.get("job"):
        return {"state": "ok", **svc.describe(_selection(svc, p))}
    got = reader()
    if got["state"] != "ok":
        return {"state": got["state"]}
    where = svc.locate(str(got["timeline"]))
    if where is None:
        return {"state": "not_ours", "timeline": got["timeline"]}
    job, deliv, version = where
    groups: list[dict[str, Any]] = []
    if got.get("in_out"):
        a, b = got["in_out"]
        groups.append({"source": "in_out", "in": a, "out": b, "note": ""})
    groups += [{"source": "marker", **m} for m in got.get("markers", [])]
    if not groups:
        out = {"state": "no_range", "job": job, "deliverable": deliv, "version": version, "timeline": got["timeline"],
               "versions": svc.store.history(job, deliv)}  # fmt: skip
        return out
    first = groups[0]
    sel = svc.describe(Selection(job, deliv, version, Span(int(first["in"]), int(first["out"]))))
    reviews: list[dict[str, Any]] = []
    for g in groups[1:] if first["source"] == "in_out" else groups:
        if g["source"] == "marker":
            reviews.append({"in": g["in"], "out": g["out"], "note": g["note"]})
    return {"state": "ok", **sel, "reviews": reviews}


def apply_handler(svc: PolishService, settings: Settings) -> Any:
    def run(ctx: JobContext) -> dict[str, Any]:
        from resolve_api.connect import running

        pending = svc.take(str(ctx.job.params["plan_id"]))
        ctx.progress("polish:save", 0.05)
        base, new, path = svc.save(pending)
        out: dict[str, Any] = {"version": new.version, "timeline": new.timeline.name, "ir": str(path),
                               "job": new.job, "deliverable": new.deliverable}  # fmt: skip
        renders = settings.folder("renders")
        work = renders / new.job / ".work" / new.timeline.name
        resolve_done = False
        if running():
            ctx.progress("polish:resolve", 0.2)
            try:
                out["resolve"] = _patch_in_resolve(base, new, path, work)
                resolve_done = out["resolve"] is not None
            except Exception as err:  # noqa: BLE001  # the version is saved; say what failed
                log.warning("polish patch failed", extra={"error": str(err)})
                out["resolve_error"] = str(err)
        if not resolve_done:
            from compile.ffmpeg import compile_ffmpeg

            ctx.progress("polish:render", 0.4)
            video = renders / new.job / f"{new.timeline.name}.mp4"
            rr = compile_ffmpeg(new, video, work_dir=work)
            out["video"] = str(rr.out)
            out["render_s"] = rr.render_s
        ctx.progress("polish:done", 1.0)
        out["versions"] = svc.store.history(new.job, new.deliverable)
        return out

    return run


def _patch_in_resolve(base: Any, new: Any, path: Path, work: Path) -> dict[str, Any] | None:
    """Patch the user's current project when the base version's timeline is in it."""
    from compile.patch import patch_resolve
    from resolve_api import ResolveApp, try_connect

    raw = try_connect()
    if raw is None:
        return None
    app = ResolveApp(raw)
    proj = app.current_project()
    if proj is None or proj.timeline(base.timeline.name) is None:
        return None
    old_map_path = path.with_name(f"v{base.version}.map.json")
    old_map: dict[str, Any] = json.loads(old_map_path.read_text()) if old_map_path.exists() else {}
    res = patch_resolve(
        proj, base, new, work_dir=work, old_map=old_map, map_path=path.with_name(f"v{new.version}.map.json")
    )
    tl = proj.timeline(new.timeline.name)
    if tl is not None:
        proj.set_current(tl)
    app.save_project()
    return res.to_json()


def revert(svc: PolishService, p: dict[str, Any]) -> dict[str, Any]:
    out = svc.revert(str(p["job"]), str(p["deliverable"]), int(p["version"]))
    try:
        from resolve_api import ResolveApp, try_connect

        raw = try_connect()
        if raw is not None:
            proj = ResolveApp(raw).current_project()
            tl = proj.timeline(out["timeline"]) if proj else None
            if proj is not None and tl is not None:
                proj.set_current(tl)
                out["resolve"] = "switched"
    except Exception as err:  # noqa: BLE001
        out["resolve_error"] = str(err)
    return out


def suggestions(settings: Settings, p: dict[str, Any]) -> dict[str, Any]:
    from polish.feedback import suggestions as suggest
    from styles import load_pack

    slug = str(p["preset"])
    pack, folder = load_pack(slug, settings.folder("styles"))
    return {"preset": slug, "suggestions": [s.to_json() for s in suggest(Path(folder), pack)]}


def register_polish(daemon: Any, engine: Any, settings: Settings, *, router: Any = None) -> PolishService:
    from .media_api import make_finder

    def view_for(vod: str) -> Any:
        return engine.view(vod)

    svc = PolishService(
        engine.root / "edits",
        renders_root=settings.folder("renders"),
        styles_dir=settings.folder("styles"),
        library_dir=settings.folder("library"),
        view_for=view_for,
        router=router,
        media=lambda: make_finder(settings, engine.root, scan=False),
    )
    engine.register("polish.apply", apply_handler(svc, settings))

    def submit_apply(p: dict[str, Any]) -> dict[str, Any]:
        from .daemon import _job  # pyright: ignore[reportPrivateUsage]

        pid = str(p["plan_id"])
        return _job(engine.queue.submit("polish.apply", {"plan_id": pid}, dedupe_key=f"polish:{pid}"))

    def dismiss(p: dict[str, Any]) -> dict[str, Any]:
        from polish.feedback import dismiss as do_dismiss
        from styles import load_pack

        _, folder = load_pack(str(p["preset"]), settings.folder("styles"))
        do_dismiss(Path(folder), str(p["id"]))
        return {"ok": True}

    methods: dict[str, Callable[[dict[str, Any]], Any]] = {
        "polish.selection": lambda p: selection(svc, p),
        "polish.request": lambda p: svc.request(_selection(svc, p), str(p["text"])),
        "polish.apply": submit_apply,
        "polish.discard": lambda p: svc.discard(str(p["plan_id"])),
        "polish.versions": lambda p: {"versions": svc.store.history(str(p["job"]), str(p["deliverable"]))},
        "polish.revert": lambda p: revert(svc, p),
        "polish.suggestions": lambda p: suggestions(settings, p),
        "polish.dismiss": dismiss,
    }
    for name, fn in methods.items():
        daemon.add_method(name, fn)
    return svc
