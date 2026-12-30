"""Build deliverables: pick a window, run the passes, save the IR version, render with FFmpeg."""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Any

from edit_ir import EditIR, VersionStore
from index.view import IndexView
from styles.check import adjust, check_output, check_plan, failing, learning_for
from styles.pack import StylePack, load_pack

from .find import Candidate, find_candidates
from .jobs import InvalidTransition
from .worker import Cancelled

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
    tag: str = "",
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
    check: bool = True,
    media: Callable[[], Any] | None = None,
    launch: bool = True,
    adjust: Callable[[StylePack], StylePack] | None = None,
) -> list[BuildResult]:
    """`adjust`: a last word on each style before it's used (what Settings says edits include).
    `tag`: goes in the edit's name, to tell apart two from one stream whose titles are the same.
    `launch`: start Resolve in the background if it's closed. Without it, a build whose Resolve has closed
    becomes a video. `media` makes the pass-6 media finder (`engine.media_api.make_finder`), only for presets that use
    inserts. With `use_ai`, the on-device model also chooses insert lines (INSERT_PLAN)."""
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
    finder: Any = None
    results: list[BuildResult] = []
    n = len(presets)
    for k, preset in enumerate(presets):
        base, span = k / n, 1 / n
        report("plan", base)
        style, folder = load_pack(preset, styles_dir)
        if adjust is not None:
            style = adjust(style)
        title = slugify(meta.get("label", {}).get("title", "") or f"c{candidate or rank or 0}")
        name = "_".join(x for x in (title, tag, style.slug) if x)
        if candidate or rank:
            name = f"c{(candidate or rank or 0):02d}_{name}"
        version = (store.versions(job, name) or [0])[-1] + 1
        lab: dict[str, Any] = meta.get("label") or {}
        insert_router: Any = None
        if style.inserts.enabled:
            if finder is None and media is not None:
                finder = media()
            if use_ai:
                if router is None:
                    from ai.router import Router

                    from .settings import ai_config

                    router = Router(ai_config())
                insert_router = router
        notes: dict[str, Any] = {}
        plan = partial(
            build_short, view, style_dir=folder, window=window, job=job, deliverable=name, version=version,
            hook=lab.get("hook") or None, kind=kind or lab.get("type"), library=library, media=finder,
            router=insert_router, report=notes,
        )  # fmt: skip
        learning = learning_for(folder)
        ir, plan_check = plan_with_retries(plan, style, learning, view, enabled=check and style.check.enabled)
        path = store.save(ir, {"request": "build", "preset": style.slug, "window": list(window), **meta})
        video = None
        summary: dict[str, Any] = {"items": _counts(ir), "duration_s": round(ir.duration / float(ir.timeline.fps), 2)}
        out = renders_root / job / f"{name}_v{version}.mp4"
        work = renders_root / job / ".work" / f"{name}_v{version}"
        if resolve:
            report("resolve", base + 0.1 * span)
            try:
                rb, launched = to_resolve(
                    ir, resolve_project, work, path.with_name(f"v{version}.map.json"),
                    out if (render and render_with == "resolve") else None,
                    lambda stage, f, base=base, span=span: report(stage, base + (0.1 + 0.85 * f) * span),
                    launch=launch,
                )  # fmt: skip
                summary["resolve"] = rb.to_json()
                summary["headless"] = launched
                video = rb.render
            except (Cancelled, InvalidTransition):
                raise
            except Exception as err:
                if not resolve_gone(err):
                    raise
                log.warning("resolve closed during a build", extra={"deliverable": name, "error": str(err)})
                summary["resolve_closed"] = True
        if render and (summary.get("resolve_closed") or not (resolve and render_with == "resolve")):
            report("render", base + 0.5 * span)
            rr = compile_ffmpeg(ir, out, work_dir=work)
            video = rr.out
            summary["render"] = rr.to_json()
        checked: dict[str, Any] | None = None
        if plan_check is not None:
            checked = {k: v for k, v in plan_check.items() if k != "results"}
            if video is not None and Path(video).exists():
                report("check", base + 0.9 * span)
                out_check = check_output(Path(video), ir, style, learning, renders_root / ".checks")
                checked |= {"output": out_check, "score": out_check["score"]}
                if learning is not None and out_check["score"] is not None and styles_dir is not None:
                    record_score(styles_dir, style.slug, out_check, str(video))
            path.with_name(f"v{version}.check.json").write_text(json.dumps(checked, indent=1, default=str))
        summary["check"] = checked
        if style.inserts.enabled:
            summary["inserts"] = insert_summary(ir, notes.get("inserts") or {}, out if video else None)
        summary.update(meta)
        results.append(BuildResult(name, path, video, window, summary))
        log.info("built", extra={"deliverable": name, "video": str(video)})
    return results


def open_slots(ir: EditIR) -> list[dict[str, Any]]:
    """Places a picture was needed and none was found."""
    from edit_ir import MediaInsert

    return [
        {"id": m.id, "query": m.query, "line": m.line, "start_s": round(m.record.start / float(ir.timeline.fps), 2)}
        for m in ir.items
        if isinstance(m, MediaInsert) and m.slot
    ]


def credits(ir: EditIR) -> list[str]:
    """Who made the pictures in it, where the license says to name them."""
    from edit_ir import MediaInsert

    ins = [i for i in ir.items if isinstance(i, MediaInsert)]
    return list(dict.fromkeys(m.credit for m in ins if m.credit and m.license not in (None, "own")))


def write_credits(ir: EditIR, video: Path) -> Path | None:
    """The names in a text file next to the video, for wherever it's posted (external-media plan §3.4)."""
    from edit_ir import MediaInsert

    names = credits(ir)
    linked = any(isinstance(i, MediaInsert) and i.source == "link" for i in ir.items)
    if not names and not linked:
        return None
    lines = [f"Media credits for {video.stem}", "", *[f"- {c}" for c in names]]
    if linked:
        lines += ["", "Some media came from links you pasted: you're responsible for the rights to it."]
    f = video.with_suffix(".credits.txt")
    f.write_text("\n".join(lines) + "\n")
    return f


def insert_summary(ir: EditIR, notes: dict[str, Any], video: Path | None) -> dict[str, Any]:
    """What pass 6 did, and the credits file next to the render (external-media plan §3.4)."""
    from edit_ir import MediaInsert

    ins = [i for i in ir.items if isinstance(i, MediaInsert)]
    slots = open_slots(ir)
    out: dict[str, Any] = {
        "placed": sum(1 for m in ins if not m.slot), "slots": slots, "credits": credits(ir),
        "budget": notes.get("budget"), "dropped": notes.get("dropped", []),
        "source_errors": notes.get("source_errors", []),
    }  # fmt: skip
    if video is not None and (f := write_credits(ir, video)) is not None:
        out["credits_file"] = str(f)
    return out


def plan_with_retries(
    plan: Callable[[StylePack], EditIR],
    style: StylePack,
    learning: dict[str, Any] | None,
    view: IndexView,
    *,
    enabled: bool = True,
) -> tuple[EditIR, dict[str, Any] | None]:
    """Plan, check the plan against the references (instant), and re-plan up to `style.check.retries`
    times with the passes behind failing rates re-tuned (§7.5 step 10). Keeps the best plan. The preset
    is never changed; what was tried goes in the check."""
    ir = plan(style)
    if not enabled:
        return ir, None
    best, best_check = ir, check_plan(ir, style, learning, view)
    tries: list[dict[str, Any]] = [{"score": best_check["score"], "changes": []}]
    cur = style
    for _ in range(style.check.retries):
        if not failing(best_check["results"]):
            break
        adj = adjust(
            cur, best_check["results"], duration_s=best_check["duration_s"],
            source_cuts_per_min=best_check["source_cuts_per_min"],
        )  # fmt: skip
        if adj is None:
            break
        cur, why = adj
        ir2 = plan(cur)
        c2 = check_plan(ir2, cur, learning, view)
        tries.append({"score": c2["score"], "changes": why})
        if (c2["score"] or 0) > (best_check["score"] or 0):
            best, best_check = ir2, c2
    best_check["tries"] = tries
    return best, best_check


def record_score(styles_dir: Path, slug: str, check: dict[str, Any], video: str) -> None:
    """The preset's style score is its latest output check (shown in Presets with the metrics under it)."""
    from styles.store import PresetError, PresetStore

    try:
        PresetStore(styles_dir).set_score(slug, check, video)
    except (PresetError, FileNotFoundError):  # a built-in, or deleted meanwhile
        pass


HEADLESS_PROJECT = "Content Automator"


def to_resolve(
    ir: EditIR,
    project_name: str | None,
    work: Path,
    map_path: Path,
    render_to: Path | None,
    progress: Callable[[str, float], None] | None = None,
    *,
    launch: bool = True,
) -> tuple[Any, bool]:
    """Build the IR as a Resolve timeline, launching `Resolve -nogui` if Resolve is closed.

    Returns (result, launched). With Resolve open it builds in the open project (the user watches it);
    headless, it builds in the given project or in its own "Content Automator" project, never in
    whatever project Resolve happened to restore.
    """
    from compile.resolve import compile_resolve
    from resolve_api import ResolveApp, connect

    conn = connect(launch_headless=launch)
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


QUITS_WITHIN_S = 15.0
QUITTING_S = 5.0


def resolve_gone(err: Exception) -> bool:
    """Whether a build failed because Resolve isn't there anymore. Its scripting stops a while before the app does,
    so when it can't be reached that's worth a wait. Still open after that, it's refusing (External scripting is off),
    and the user has to hear about it."""
    from resolve_api import ResolveUnavailable
    from resolve_api.connect import running

    until = time.monotonic() + (QUITS_WITHIN_S if isinstance(err, ResolveUnavailable) else QUITTING_S)
    while running():
        if time.monotonic() >= until:
            return False
        time.sleep(0.5)
    return True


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
