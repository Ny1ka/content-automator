"""Build deliverables: pick a window, run the passes, save the IR version, render with FFmpeg."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from edit_ir import EditIR, VersionStore
from index.view import IndexView
from styles.pack import load_pack

from .find import Candidate, find_candidates

log = logging.getLogger("engine.build")


@dataclass
class BuildResult:
    deliverable: str
    ir_path: Path
    video: Path | None
    window: tuple[float, float]
    summary: dict[str, Any] = field(default_factory=lambda: dict[str, Any]())


def _sentences(view: IndexView, start: float, end: float) -> list[tuple[float, float, str]]:
    segs = view.read_json("transcript.json")["segments"]
    return [(float(a), float(b), str(t)) for a, b, t in segs if b > start and a < end and str(t).strip()]


def ai_label(view: IndexView, cand: Candidate, router: Any) -> tuple[tuple[float, float], dict[str, Any]]:
    """Tier 1 picks among code-prepared boundary options and hook lines (ADR 0006). Tier 0 if unavailable."""
    from ai.router import Budget
    from ai.tasks import CLIP_LABEL, clip_label_inputs

    s, e = cand.start, cand.end
    sents = _sentences(view, s - 8, e + 8)
    opts: dict[str, tuple[float, float, str]] = {"A": (0.0, e - s, "as detected")}
    if sents:
        first_in = next((x for x in sents if x[0] >= s - 0.01), sents[0])
        earlier = [x for x in sents if x[0] < s]
        if earlier:
            opts["B"] = (earlier[-1][0] - s, e - s, "one more line of setup before")
        later = [x for x in sents if x[1] > e]
        if later and later[0][1] - s <= 60:
            opts["C"] = (0.0, later[0][1] - s, "one more line of reaction after")
        if first_in[0] - s > 1:
            opts["D"] = (first_in[0] - s, e - s, "start on the first full sentence")
    hooks = {f"H{i + 1}": t.strip()[:90] for i, (_, _, t) in enumerate([x for x in sents if s <= x[0] < e][:4])}
    if not hooks:
        hooks = {"H1": cand.snippet[:90] or "Stream moment"}
    transcript = " ".join(t for _, _, t in sents)[:4500]
    inputs = clip_label_inputs(transcript, opts, hooks, cand.signals, cand.cues)
    res = router.run(CLIP_LABEL, inputs, budget=Budget.short())
    a, b, _ = opts[res.value.option]
    window = (max(0.0, s + a), s + b)
    meta = {
        "tier": res.tier,
        "model": res.model,
        "option": res.value.option,
        "options": {k: [round(s + x, 2), round(s + y, 2), n] for k, (x, y, n) in opts.items()},
        "type": res.value.type,
        "title": res.value.title,
        "hook": hooks.get(res.value.hook, ""),
        "fallback_reason": res.fallback_reason,
    }
    return window, meta


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:40] or "clip"


def build(
    view: IndexView,
    *,
    presets: list[str],
    window: tuple[float, float] | None = None,
    candidate: int | None = None,
    label: dict[str, Any] | None = None,
    rank: int | None = None,
    kind: str | None = None,
    library: Path | None = None,
    styles_dir: Path | None = None,
    use_ai: bool = False,
    edits_root: Path,
    renders_root: Path,
    job: str | None = None,
    render: bool = True,
    router: Any = None,
    resolve: bool = False,
    resolve_project: str | None = None,
    render_with: str = "ffmpeg",
    progress: Callable[[str, float], None] | None = None,
) -> list[BuildResult]:
    from compile.ffmpeg import compile_ffmpeg
    from passes.build import build_short

    vod_hash = str(view.manifest["vod"]["hash"])
    job = job or f"job_{vod_hash[:8]}"
    meta: dict[str, Any] = {"label": label} if label else {}
    if window is None:
        if candidate is None:
            raise ValueError("give a window or a candidate rank")
        cands = find_candidates(view, k=max(15, candidate))
        cand = cands[candidate - 1]
        window = (cand.start, cand.end)
        meta = {"candidate": cand.to_json()}
        if use_ai:
            if router is None:
                from ai.router import Router

                from .settings import ai_config

                router = Router(ai_config())
            window, label = ai_label(view, cand, router)
            meta["label"] = label
    report = progress or _no_progress
    store = VersionStore(edits_root)
    results: list[BuildResult] = []
    n = len(presets)
    for k, preset in enumerate(presets):
        base, span = k / n, 1 / n
        report("plan", base)
        style, folder = load_pack(preset, styles_dir)
        name = f"{slugify(meta.get('label', {}).get('title', '') or f'c{candidate or rank or 0}')}_{style.slug}"
        if candidate or rank:
            name = f"c{(candidate or rank or 0):02d}_{name}"
        version = (store.versions(job, name) or [0])[-1] + 1
        lab: dict[str, Any] = meta.get("label") or {}
        ir: EditIR = build_short(
            view, style, folder, window, job=job, deliverable=name, version=version,
            hook=lab.get("hook") or None, kind=kind or lab.get("type"), library=library,
        )  # fmt: skip
        path = store.save(ir, {"request": "build", "preset": style.slug, "window": list(window), **meta})
        video = None
        summary: dict[str, Any] = {"items": _counts(ir), "duration_s": round(ir.duration / float(ir.timeline.fps), 2)}
        out = renders_root / job / f"{name}_v{version}.mp4"
        work = renders_root / job / ".work" / f"{name}_v{version}"
        if resolve:
            report("resolve", base + 0.1 * span)
            rb, launched = _to_resolve(
                ir, resolve_project, work, path.with_name(f"v{version}.map.json"),
                out if (render and render_with == "resolve") else None,
                lambda stage, f, base=base, span=span: report(stage, base + (0.1 + 0.85 * f) * span),
            )  # fmt: skip
            summary["resolve"] = rb.to_json()
            summary["headless"] = launched
            video = rb.render
        if render and not (resolve and render_with == "resolve"):
            report("render", base + 0.5 * span)
            rr = compile_ffmpeg(ir, out, work_dir=work)
            video = rr.out
            summary["render"] = rr.to_json()
        summary.update(meta)
        results.append(BuildResult(name, path, video, window, summary))
        log.info("built", extra={"deliverable": name, "video": str(video)})
    return results


HEADLESS_PROJECT = "Content Automator"


def _to_resolve(
    ir: EditIR,
    project_name: str | None,
    work: Path,
    map_path: Path,
    render_to: Path | None,
    progress: Callable[[str, float], None] | None = None,
) -> tuple[Any, bool]:
    """Build the IR as a Resolve timeline, launching `Resolve -nogui` if Resolve is closed.

    Returns (result, launched). With Resolve open it builds in the open project (the user watches it);
    headless, it builds in the given project or in its own "Content Automator" project, never in
    whatever project Resolve happened to restore.
    """
    from compile.resolve import compile_resolve
    from resolve_api import ResolveApp, connect

    conn = connect(launch_headless=True)
    launched = conn.launched is not None
    try:
        app = ResolveApp(conn.raw)
        name = project_name or (HEADLESS_PROJECT if launched else None)
        project = app.open_project(name) if name else app.current_project()
        if project is None:
            raise RuntimeError("no Resolve project is open; open one in Resolve, or name a project")
        res = compile_resolve(ir, project, work_dir=work, map_path=map_path, render_to=render_to, progress=progress)
        app.save_project()
        return res, launched
    finally:
        conn.close()  # quits Resolve only if we launched it


def plan_target(target: str, resolve_running: bool) -> tuple[bool, str]:
    """(build in Resolve?, render with) for a build job (§7.7 Headless).

    auto: Resolve open → build there (live) and render with Resolve; closed → render with FFmpeg.
    resolve: always Resolve, launching it with -nogui when closed. ffmpeg: never touch Resolve.
    """
    if target == "ffmpeg":
        return False, "ffmpeg"
    if target == "resolve":
        return True, "resolve"
    if target == "auto":
        return (True, "resolve") if resolve_running else (False, "ffmpeg")
    raise ValueError(f"target must be auto, resolve or ffmpeg, not {target!r}")


def _no_progress(_stage: str, _frac: float) -> None:
    pass


def _counts(ir: EditIR) -> dict[str, int]:
    out: dict[str, int] = {}
    for i in ir.items:
        key = f"{i.kind}:{getattr(i, 'track', getattr(i, 'target', ''))}"
        out[key] = out.get(key, 0) + 1
    return out
