"""Daemon methods for the Polish tab (M6.3–M6.6).

- `polish.selection`: the range from Resolve's In/Out on the current timeline (or a duration marker with a
  note: several make a review pass), with its chips, lanes, transcript and versions. Without Resolve the
  caller names the job, deliverable, version and range.
- `polish.request`: a plan (or a question, or "nothing to change") for a request on a range, or for `parts`:
  [{in_s, out_s, text, targets?, answers?}], one plan for all of them (without in_s and out_s: the whole
  edit). `ai: false`: what the rules can't read is left out, for a caller that has already used its model call.
- `polish.essentials`: the edits people ask for most (cut that part, no silence, no ums), read from a message and found
  in the edit: {parts, missing, stay, adds, rest}. The parts go to `polish.request`.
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

from edit_ir import EditIR, Span, seconds_to_frames
from polish.essentials import read
from polish.parts import Part, replay

from .polish import CUT_IT, CUT_PAUSES, PlanOutOfDate, PolishService, Selection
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
    markers: list[dict[str, Any]] = []
    slots: list[dict[str, Any]] = []
    for f, m in sorted(tl.markers().items()):
        note = str(m.get("note") or m.get("name") or "").strip()
        span = {"in": int(f), "out": int(f) + max(1, int(m.get("duration", 1))), "note": note}
        custom = str(m.get("customData") or "")
        if custom.startswith("slot|"):  # our "Fill this slot" markers: offered as slots, not as review asks
            slots.append({**span, "id": custom.split("|", 1)[1]})
        elif int(m.get("duration", 1)) > 1 and note:
            markers.append(span)
    return {"state": "ok", "project": proj.name if proj else None, "timeline": tl.name, "in_out": tl.mark_in_out(),
            "markers": markers, "slots": slots}  # fmt: skip


def _selection(svc: PolishService, p: dict[str, Any]) -> Selection:
    job, deliv = str(p["job"]), str(p["deliverable"])
    version = int(p.get("version") or svc.store.current(job, deliv) or 0)
    ir = svc.store.load(job, deliv, version)
    fps = ir.timeline.fps
    if "in" in p and "out" in p:
        a, b = int(p["in"]), int(p["out"])
    else:
        end = min(float(p["out_s"]), ir.duration / float(fps) + 1)
        a, b = seconds_to_frames(float(p["in_s"]), fps), seconds_to_frames(end, fps)
    a, b = max(0, a), min(ir.duration, b)
    if b <= a:
        raise ValueError("the range is empty: set In and Out on the timeline")
    targets: list[Any] = list(p.get("targets") or [])
    return Selection(job, deliv, version, Span(a, b), [str(t) for t in targets])


def request(svc: PolishService, p: dict[str, Any]) -> dict[str, Any]:
    if not p.get("parts"):
        return svc.request(_selection(svc, p), str(p["text"]))
    asked: list[dict[str, Any]] = list(p["parts"])
    whole = {"in_s": 0.0, "out_s": float("inf")}
    where = {k: p[k] for k in ("job", "deliverable", "version") if k in p}
    sels = [_selection(svc, {**whole, **{k: v for k, v in x.items() if v is not None}, **where}) for x in asked]
    parts: list[Part] = []
    for s, x in zip(sels, asked, strict=True):
        answers: dict[str, Any] = x.get("answers") or {}
        parts.append(Part(s.span, str(x["text"]), s.targets, {k: str(v) for k, v in answers.items()}))
    span = Span(min(s.span.start for s in sels), max(s.span.end for s in sels))
    around = Selection(sels[0].job, sels[0].deliverable, sels[0].version, span)
    text = str(p.get("text") or "; ".join(x.text for x in parts))
    return svc.request_parts(around, parts, text, ai=p.get("ai") is not False)


def essentials(svc: PolishService, p: dict[str, Any]) -> dict[str, Any]:
    """{job, deliverable, version, text, within?: [[in_s, out_s]]} → what to cut and where, in seconds. `group`: the
    parts of one change ("cut every um"), with its label. `rest`: the words that ask for something else."""
    from chat.wording import named
    from styles.include import in_edit

    got = read(str(p["text"]), named)
    sel = _selection(svc, {"in_s": 0.0, "out_s": float("inf"), **{k: p[k] for k in ("job", "deliverable", "version")}})
    adds = [e for e in got.asks if e.kind == "add"]
    cuts = [e for e in got.asks if e.kind != "add"]
    there = in_edit(svc.load(sel)) if adds else set[str]()
    within: list[list[float]] = p.get("within") or []
    found = svc.locate_cuts(sel, cuts, got.kept, [(float(a), float(b)) for a, b in within])
    parts: list[dict[str, Any]] = []
    for c in found.cuts:
        label, detail = found.labels[c.group]
        one = {"text": CUT_IT, "said": c.said, "in_s": c.start, "out_s": c.end}
        parts.append({**one, "group": c.group, "label": label, "detail": detail})
    for a, b in found.silence:
        parts.append({"text": CUT_PAUSES, "said": found.silence_said, "in_s": a, "out_s": b})
    return {
        "parts": parts,
        "missing": [what for _, what in found.missing],
        "too_much": found.too_much,
        "stay": [[a, b] for a, b in found.stay],
        "adds": [e.about for e in adds if e.about not in there],
        "rest": ", ".join([*(e.said for e in adds if e.about in there), *([got.rest] if got.rest else [])]),
        "asked": bool(cuts or got.kept),
    }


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
        preset = svc.store.load(job, deliv, version).style
        out = {"state": "no_range", "job": job, "deliverable": deliv, "version": version, "timeline": got["timeline"],
               "preset": preset, "versions": svc.store.history(job, deliv)}  # fmt: skip
        return out
    first = groups[0]
    sel = svc.describe(Selection(job, deliv, version, Span(int(first["in"]), int(first["out"]))))
    reviews: list[dict[str, Any]] = []
    for g in groups[1:] if first["source"] == "in_out" else groups:
        if g["source"] == "marker":
            reviews.append({"in": g["in"], "out": g["out"], "note": g["note"]})
    return {"state": "ok", **sel, "reviews": reviews, "slots": got.get("slots", []),
            "in_out": first["source"] == "in_out"}  # fmt: skip


def apply_handler(svc: PolishService, settings: Settings) -> Any:
    def run(ctx: JobContext) -> dict[str, Any]:
        from resolve_api.connect import running

        p = ctx.job.params
        plan_id = str(p["plan_id"])
        before = svc.made(str(p["job"]), str(p["deliverable"]), plan_id) if p.get("job") else None
        pending = svc.take(plan_id) if before is None else None
        if pending is not None:
            job, deliv = pending.sel.job, pending.sel.deliverable
        else:
            job, deliv = str(p["job"]), str(p["deliverable"])
        if pending is not None:
            pending.bound = bool(p.get("job"))  # from a chat: it showed the change on the version that was current
            svc.check_base(pending)

        def undo() -> None:
            """Cancelled after it was saved: go back to the version it was made from."""
            v = svc.made(job, deliv, plan_id)
            if v is None or v != svc.store.current(job, deliv):
                return
            to = pending.sel.version if pending is not None else _base(svc, job, deliv, v)
            if to is not None:
                revert(svc, {"job": job, "deliverable": deliv, "version": to})

        ctx.undo = undo
        renders = settings.folder("renders")
        work = renders / job / ".work" / f"{deliv}_polish"
        out: dict[str, Any] = {}
        if running():
            ctx.progress("polish:resolve", 0.1)
            try:
                if pending is not None:
                    out = apply_in_resolve(svc, pending, work) or {}
                elif before is not None:
                    out = finish_in_resolve(svc, job, deliv, before, work) or {}
            except PlanOutOfDate:
                raise
            except Exception as err:  # noqa: BLE001  # say what failed; the version is rendered below
                log.warning("polish in Resolve failed", extra={"error": str(err)})
                out = {"resolve_error": str(err), "clash": isinstance(err, HandEditsClash)}
        if "version" not in out:
            # it can have been saved before Resolve failed, or before the engine was stopped: never save it twice
            v = before or svc.made(job, deliv, plan_id)
            if v is None:
                assert pending is not None
                new = svc.numbered(pending)
            else:
                new = svc.store.load(job, deliv, v)
            from compile.ffmpeg import compile_ffmpeg

            from .build import write_credits

            ctx.progress("polish:render", 0.4)
            video = renders / new.job / f"{new.timeline.name}.mp4"
            rr = compile_ffmpeg(new, video, work_dir=work / new.timeline.name)
            if v is None:  # only now: stopped or failed before this, nothing was changed
                ctx.check_cancelled()
                assert pending is not None
                saved = svc.save(pending, ir=new)[1]
                if saved.version != new.version:
                    raise PlanOutOfDate("another version was saved during the render: ask again")
                v = saved.version
            write_credits(new, video)
            path = svc.store.root / job / deliv / f"v{v}.ir.json"
            out |= {"version": v, "timeline": new.timeline.name, "ir": str(path), "video": str(rr.out),
                    "render_s": rr.render_s}  # fmt: skip
        if before is not None:  # it was saved, then stopped or taken back: this is the one that's open again
            svc.store.set_current(job, deliv, before)
        ctx.progress("polish:done", 1.0)
        out["credits"] = _new_credits(svc, job, deliv, int(out["version"]))
        out |= {"job": job, "deliverable": deliv, "versions": svc.store.history(job, deliv)}
        return out

    return run


def _new_credits(svc: PolishService, job: str, deliv: str, version: int) -> list[str]:
    """Who has to be named because of this change, and didn't before."""
    from .build import credits

    base = _base(svc, job, deliv, version)
    had = credits(svc.store.load(job, deliv, base)) if base is not None else []
    return [c for c in credits(svc.store.load(job, deliv, version)) if c not in had]


def _base(svc: PolishService, job: str, deliv: str, version: int) -> int | None:
    base = next((h["base"] for h in svc.store.history(job, deliv) if h["version"] == version), None)
    return int(base) if base is not None else None


class HandEditsClash(RuntimeError):
    """The change can't be made on top of what the user did by hand. Their timeline stays as it is."""


def finish_in_resolve(svc: PolishService, job: str, deliv: str, version: int, work: Path) -> dict[str, Any] | None:
    """A version that was saved, but maybe not put in Resolve before the engine was stopped."""
    from compile.patch import patch_resolve
    from resolve_api import ResolveApp, try_connect

    raw = try_connect()
    proj = ResolveApp(raw).current_project() if raw is not None else None
    base_v = _base(svc, job, deliv, version)
    if proj is None or base_v is None:
        return None
    base: EditIR = svc.store.load(job, deliv, int(base_v))
    new = svc.store.load(job, deliv, version)
    if proj.timeline(base.timeline.name) is None:
        return None
    folder = svc.store.root / job / deliv
    map_file = folder / f"v{base.version}.map.json"
    old_map: dict[str, Any] = json.loads(map_file.read_text()) if map_file.exists() else {}
    res = patch_resolve(proj, base, new, work_dir=work / new.timeline.name, old_map=old_map,
                        map_path=folder / f"v{version}.map.json")  # fmt: skip
    if (made := proj.timeline(new.timeline.name)) is not None:
        proj.set_current(made)
    ResolveApp(raw).save_project()
    return {"version": version, "timeline": new.timeline.name, "ir": str(folder / f"v{version}.ir.json"),
            "resolve": res.to_json()}  # fmt: skip


def apply_in_resolve(svc: PolishService, pending: Any, work: Path, *, project: Any = None) -> dict[str, Any] | None:
    """Apply in the user's current project when the base version's timeline is in it (None otherwise).

    Drift first (M6.5): no hand edits → patch; trivial ones (a caption, insert or sound trimmed, moved or
    deleted) → read them back as a version and re-apply the plan on it, then patch; anything else → the
    polish goes to a fresh timeline and the hand-edited one is kept."""
    from compile.drift import detect, observed_map, reconcile
    from compile.patch import patch_resolve
    from compile.resolve import compile_resolve
    from polish.ops import OpError
    from resolve_api import ResolveApp, try_connect

    app: Any = None
    if project is None:
        raw = try_connect()
        if raw is None:
            return None
        app = ResolveApp(raw)
        proj = app.current_project()
    else:
        proj = project
    base = svc.load(pending.sel)
    tl = proj.timeline(base.timeline.name) if proj else None
    if proj is None or tl is None:
        return None
    map_dir = svc.store.root / base.job / base.deliverable
    old_map_path = map_dir / f"v{base.version}.map.json"
    old_map: dict[str, Any] = json.loads(old_map_path.read_text()) if old_map_path.exists() else {}
    drift = detect(tl, base, old_map) if old_map else None
    out: dict[str, Any] = {"drift": drift.to_json() if drift else None}
    rec = None
    if drift is not None and drift.trivial:
        try:
            rec = reconcile(base, drift, version=svc.store.next_version(base.job, base.deliverable),
                            timeline_name=base.timeline.name)  # fmt: skip
        except ValueError:  # the hand edits don't read back into a valid edit (an overlap): keep them, go fresh
            rec = None
    if drift is not None and rec is not None:
        rv = rec.version
        svc.save_reconciled(base, rec, drift.summary())
        (map_dir / f"v{rv}.map.json").write_text(json.dumps(observed_map(tl, rec, old_map, drift), indent=1))
        try:
            nxt = svc.store.next_version(base.job, base.deliverable)
            again = replay(rec, pending.plan.steps, svc.env(rec), version=nxt)
        except OpError as err:
            raise HandEditsClash(
                f"your hand edits clash with this change ({err}); ask again on the new version"
            ) from err
        b2, new, path = svc.save(pending, ir=again, base=rec)
        res = patch_resolve(proj, rec, new, work_dir=work / new.timeline.name,
                            old_map=observed_map(tl, rec, old_map, drift),
                            map_path=path.with_name(f"v{new.version}.map.json"))  # fmt: skip
        out |= {"reconciled": rv, "resolve": res.to_json()}
    elif drift is not None and not drift.none:
        b2, new, path = svc.save(pending)
        fresh = compile_resolve(new, proj, work_dir=work / new.timeline.name, replace=True,
                                map_path=path.with_name(f"v{new.version}.map.json"))  # fmt: skip
        warning = (
            f"You changed {base.timeline.name} by hand ({drift.summary()}) This polish is in a fresh timeline, "
            f"{new.timeline.name}, without those hand edits; your edited timeline is kept."
        )
        out |= {"resolve": {"timeline": fresh.timeline, "mode": "fresh", "seconds": round(fresh.seconds, 2)},
                "warning": warning}  # fmt: skip
    else:
        b2, new, path = svc.save(pending)
        res = patch_resolve(proj, base, new, work_dir=work / new.timeline.name, old_map=old_map,
                            map_path=path.with_name(f"v{new.version}.map.json"))  # fmt: skip
        out["resolve"] = res.to_json()
    del b2
    made = proj.timeline(new.timeline.name)
    if made is not None:
        proj.set_current(made)
    if app is not None:
        app.save_project()
    return out | {"version": new.version, "timeline": new.timeline.name, "ir": str(path)}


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
    from styles.pack import BUILTIN_DIR

    slug = str(p["preset"])
    try:
        pack, folder = load_pack(slug, settings.folder("styles"))
    except FileNotFoundError:  # an edit built from a pack that isn't a preset here (moved, deleted, an eval pack)
        return {"preset": slug, "editable": False, "suggestions": []}
    builtin = Path(folder).resolve().is_relative_to(Path(BUILTIN_DIR).resolve())
    found = suggest(feedback_dir(settings, slug), pack)
    return {"preset": slug, "editable": not builtin, "suggestions": [s.to_json() for s in found]}


def feedback_dir(settings: Settings, slug: str) -> Path:
    """Where a preset's polish feedback lives: its folder in the user's Styles folder, for built-in presets
    too (`PolishService._feedback` writes there), never the package's builtin folder."""
    if "/" in slug or slug.startswith("."):
        raise ValueError(f"not a preset slug: {slug!r}")
    return settings.folder("styles") / slug


def register_polish(
    daemon: Any, engine: Any, settings: Settings, *, router: Callable[[], Any] = lambda: None
) -> PolishService:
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
        params = {"plan_id": pid}
        try:  # where it belongs, so a run that was cut short after saving finds the version it made
            sel = svc.take(pid).sel
            params |= {"job": sel.job, "deliverable": sel.deliverable}
        except KeyError:
            if "job" in p:
                params |= {"job": str(p["job"]), "deliverable": str(p["deliverable"])}
        return _job(engine.queue.submit("polish.apply", params, dedupe_key=f"polish:{pid}"))

    def dismiss(p: dict[str, Any]) -> dict[str, Any]:
        """`accepted`: it's in the style now, so it can be offered again after new corrections."""
        from polish.feedback import dismiss as do_dismiss
        from polish.feedback import settle

        folder = feedback_dir(settings, str(p["preset"]))
        folder.mkdir(parents=True, exist_ok=True)
        (settle if p.get("accepted") else do_dismiss)(folder, str(p["id"]))
        return {"ok": True}

    def offered(p: dict[str, Any]) -> dict[str, Any]:
        """A suggestion was asked about in the chat, so it isn't asked again right away."""
        from polish.feedback import offered as note

        folder = feedback_dir(settings, str(p["preset"]))
        folder.mkdir(parents=True, exist_ok=True)
        note(folder, str(p["id"]), int(p["evidence"]))
        return {"ok": True}

    methods: dict[str, Callable[[dict[str, Any]], Any]] = {
        "polish.offered": offered,
        "polish.selection": lambda p: selection(svc, p),
        "polish.essentials": lambda p: essentials(svc, p),
        "polish.request": lambda p: request(svc, p),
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
