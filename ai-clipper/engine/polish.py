"""The polish service (M6.3): read a selection, plan a request, apply it as a new version, revert.

The panel, the chat and the CLI go through this. A plan is kept on disk next to its edit, with the result it
showed, until it's applied or discarded: Apply still works after a restart, and does exactly what was shown. It can
cover several parts of the edit at once (`polish.parts`). Applying saves the next IR version with its change log
entry, logs the ops to the preset's feedback (M6.6), then patches Resolve (a duplicate of the base version's
timeline, ADR 0033) or renders with FFmpeg when Resolve isn't the target.
"""

from __future__ import annotations

import json
import logging
import re
import time
import uuid
import wave
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from edit_ir import EditIR, Item, Span, VersionStore, frames_to_seconds, seconds_to_frames
from polish.context import RangeContext, chips, label, words_for
from polish.essentials import Essential
from polish.find import finder
from polish.ops import Applied, FoundMedia, OpList, PolishEnv
from polish.parts import Part, plan_parts
from polish.places import Located, Said, locate
from polish.plan import Plan, PlanLine, Step, short_tc

log = logging.getLogger("engine.polish")

CUT_IT, CUT_PAUSES = "cut the footage", "cut all the pauses"  # in the words the planner reads
PLAN_KEPT_S = 30 * 24 * 3600
_PLAN_ID = re.compile(r"^[0-9a-f]{12}$")
_NAME_V = re.compile(r"^(?P<base>.+)_v(?P<v>\d+)$")


@dataclass
class Selection:
    job: str
    deliverable: str
    version: int
    span: Span
    targets: list[str] = field(default_factory=lambda: list[str]())


@dataclass
class _Pending:
    sel: Selection
    request: str
    plan: Plan
    id: str = ""
    bound: bool = False  # only good while the version it was made for is still the current one


class PlanOutOfDate(RuntimeError):
    """Another change to the same edit was made first. Saving this one would leave that one out."""


class PolishService:
    def __init__(
        self,
        edits_root: Path,
        *,
        renders_root: Path | None = None,
        styles_dir: Path | None = None,
        library_dir: Path | None = None,
        view_for: Any = None,  # vod hash -> IndexView, for the range's words
        router: Callable[[], Any] = lambda: None,
        media: Any = None,  # () -> Finder, for "swap the meme for X"
    ) -> None:
        self.store = VersionStore(edits_root)
        self.renders_root = renders_root
        self.styles_dir = styles_dir
        self.library_dir = library_dir
        self.view_for = view_for
        self.router = router
        self.media = media

    # -- finding deliverables ----------------------------------------------------------------------------------
    def locate(self, timeline_name: str) -> tuple[str, str, int] | None:
        """(job, deliverable, version) of a timeline called `<deliverable>_v{n}`, from the edits on disk."""
        m = _NAME_V.match(timeline_name)
        if not m:
            return None
        base, v = m.group("base"), int(m.group("v"))
        root = self.store.root
        if not root.exists():
            return None
        for job_dir in sorted(root.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
            d = job_dir / base
            if (d / f"v{v}.ir.json").exists():
                return job_dir.name, base, v
        # a timeline from an older build names its deliverable differently: match the IR's timeline name
        for path in root.glob(f"*/*/v{v}.ir.json"):
            try:
                if json.loads(path.read_text())["timeline"]["name"] == timeline_name:
                    return path.parent.parent.name, path.parent.name, v
            except (OSError, ValueError, KeyError):
                continue
        return None

    def load(self, sel: Selection) -> EditIR:
        return self.store.load(sel.job, sel.deliverable, sel.version)

    # -- the range ---------------------------------------------------------------------------------------------
    def context(self, sel: Selection, ir: EditIR | None = None) -> RangeContext:
        ir = ir or self.load(sel)
        words = []
        if self.view_for is not None:
            vod = next((s.vod_hash for s in ir.sources.values() if s.vod_hash), None)
            if vod:
                try:
                    words = words_for(ir, self.view_for(vod), sel.span)
                except (FileNotFoundError, KeyError, OSError) as err:
                    log.info("no words for polish", extra={"error": str(err)})
        if not words:  # captions carry the words they show
            from polish.context import Word

            words = [Word(w.text, w.start, w.end) for c in ir.items if c.kind == "caption" for w in c.words]  # type: ignore[union-attr]
        return RangeContext(ir, sel.span, list(sel.targets), words, self._zoom_scale(ir), self._sfx_names())

    def describe(self, sel: Selection) -> dict[str, Any]:
        """Everything the Polish tab shows for a range: chips, lanes, transcript, versions."""
        ir = self.load(sel)
        ctx = self.context(sel, ir)
        fps = ir.timeline.fps
        pad = seconds_to_frames(2.0, fps)
        lo, hi = max(0, sel.span.start - pad), min(ir.duration, sel.span.end + pad)
        return {
            "job": sel.job,
            "deliverable": sel.deliverable,
            "version": sel.version,
            "timeline": ir.timeline.name,
            "preset": ir.style,
            "fps": float(fps),
            "range": {
                "in": sel.span.start,
                "out": sel.span.end,
                "in_s": _s(sel.span.start, ir),
                "out_s": _s(sel.span.end, ir),
                "label": f"{short_tc(sel.span.start, ctx)}–{short_tc(sel.span.end, ctx)}",
            },  # fmt: skip
            "view": {"start_s": _s(lo, ir), "end_s": _s(hi, ir)},
            "chips": chips(ctx),
            "lanes": lanes(ir, lo, hi),
            "transcript": " ".join(w.text for w in ctx.words_in()),
            "versions": self.store.history(sel.job, sel.deliverable),
        }

    # -- plan, apply, discard ----------------------------------------------------------------------------------
    def request(self, sel: Selection, text: str) -> dict[str, Any]:
        return self.request_parts(sel, [Part(sel.span, text, sel.targets)], text)

    def request_parts(self, sel: Selection, parts: Sequence[Part], text: str, *, ai: bool = True) -> dict[str, Any]:
        """One plan for asks about one or more parts. `sel` names the edit and the span around all of them."""
        ir = self.load(sel)
        nxt = self.store.next_version(sel.job, sel.deliverable)

        def context_for(now: EditIR, part: Part) -> RangeContext:
            return self.context(Selection(sel.job, sel.deliverable, sel.version, part.span, list(part.targets)), now)

        out = plan_parts(parts, ir, context_for, self.env(ir), self.router() if ai else None, version=nxt)
        result = out.to_json()
        if isinstance(out, Plan):
            pending = _Pending(sel, text, out, uuid.uuid4().hex[:12])
            self._keep(pending)
            result["plan_id"] = pending.id
            ctx = RangeContext(ir, sel.span)
            result["range"] = f"{short_tc(sel.span.start, ctx)}–{short_tc(sel.span.end, ctx)}"
        log.info(
            "polish request",
            extra={"deliverable": sel.deliverable, "kind": result["kind"], "source": result.get("source"),
                   "parts": len(parts)},
        )  # fmt: skip
        return result

    def locate_cuts(
        self,
        sel: Selection,
        asks: Sequence[Essential],
        kept: Sequence[Essential],
        within: Sequence[tuple[float, float]] = (),
    ) -> Located:
        """Where the essential edits are, by the words said in this version. What a part is about is asked of the
        language model on this Mac, when there is one."""
        ir = self.load(sel)
        whole = Selection(sel.job, sel.deliverable, sel.version, Span(0, ir.duration))
        words = [Said(w.text, _s(w.start, ir), _s(w.end, ir)) for w in self.context(whole, ir).words]
        router = self.router() if any(e.about or e.edge and e.edge.phrase for e in (*asks, *kept)) else None
        find = finder(router) if router is not None else None
        return locate(asks, kept, words, _s(ir.duration, ir), find, within)

    def cut_parts(self, sel: Selection, got: Located) -> list[Part]:
        """The same as asks, in frames: each cut exactly, then the pauses."""
        fps = self.load(sel).timeline.fps

        def span(a: float, b: float) -> Span:
            start = seconds_to_frames(a, fps)
            return Span(start, max(start + 1, seconds_to_frames(b, fps)))

        cuts = [Part(span(c.start, c.end), CUT_IT) for c in got.cuts]
        return [*cuts, *(Part(span(a, b), CUT_PAUSES) for a, b in got.silence)]

    def make_cuts(
        self, sel: Selection, asks: Sequence[Essential], kept: Sequence[Essential]
    ) -> tuple[list[str], list[dict[str, str]]]:
        """Make them right away, in an edit nobody has seen yet. (what was done, what wasn't and why)."""
        got = self.locate_cuts(sel, asks, kept)
        parts = self.cut_parts(sel, got)
        done = [e.said for e in asks if e.kind == "silence" or any(c.said == e.said for c in got.cuts)]
        skipped = [{"ask": said, "why": "It isn't in what's said."} for said, _ in got.missing]
        if got.too_much:
            skipped.append({"ask": asks[0].said, "why": "That would leave nothing."})
        if parts:  # with no pauses left there's nothing to do for "remove the silence", and nothing to say about it
            out = self.request_parts(sel, parts, "; ".join(dict.fromkeys(e.said for e in asks)), ai=False)
            if out.get("kind") == "plan":
                self.save(self.take(str(out["plan_id"])))
        return done, skipped

    def _plan_file(self, plan_id: str) -> Path | None:
        if not _PLAN_ID.match(plan_id):
            return None
        return next(iter(self.store.root.glob(f"*/*/plans/{plan_id}.json")), None)

    def _keep(self, pending: _Pending) -> None:
        sel, plan = pending.sel, pending.plan
        d = self.store.root / sel.job / sel.deliverable / "plans"
        d.mkdir(parents=True, exist_ok=True)
        for old in d.glob("*.json"):
            if time.time() - old.stat().st_mtime > PLAN_KEPT_S:
                old.unlink(missing_ok=True)
        body = {
            "job": sel.job, "deliverable": sel.deliverable, "version": sel.version, "targets": sel.targets,
            "span": [sel.span.start, sel.span.end], "request": pending.request, "source": plan.source,
            "lines": [vars(x) for x in plan.lines], "ripple": plan.applied.ripple,
            "steps": [{"span": [s.span.start, s.span.end], "ops": [o.model_dump() for o in s.ops]} for s in plan.steps],
            "ir": plan.applied.ir.model_dump(mode="json"),
        }  # fmt: skip
        tmp = d / f"{pending.id}.tmp"
        tmp.write_text(json.dumps(body))
        tmp.replace(d / f"{pending.id}.json")

    def discard(self, plan_id: str) -> dict[str, Any]:
        if (f := self._plan_file(plan_id)) is not None:
            f.unlink(missing_ok=True)
        return {"ok": True}

    def planned(self, plan_id: str) -> bool:
        """Whether this plan is still waiting to be applied."""
        return self._plan_file(plan_id) is not None

    def take(self, plan_id: str) -> _Pending:
        f = self._plan_file(plan_id)
        if f is None:
            raise KeyError("that plan expired or was already applied: ask again")
        p = json.loads(f.read_text())
        sel = Selection(p["job"], p["deliverable"], int(p["version"]), Span(*p["span"]), list(p["targets"]))
        ir = EditIR.model_validate(p["ir"])
        steps = [Step(Span(*s["span"]), OpList.model_validate({"ops": s["ops"]}).ops) for s in p["steps"]]
        plan = Plan(
            ops=[o for s in steps for o in s.ops],
            lines=[PlanLine(**x) for x in p["lines"]],
            warnings=[],
            applied=Applied(ir, Span(0, ir.duration), int(p["ripple"]), []),
            source=p["source"],
            steps=steps,
        )
        return _Pending(sel, p["request"], plan, plan_id)

    def made(self, job: str, deliverable: str, plan_id: str) -> int | None:
        """The version a plan became, once it's applied."""
        found = [c for c in self.store.changes(job, deliverable) if plan_id and c.get("plan") == plan_id]
        return int(found[-1]["version"]) if found else None

    def numbered(self, pending: _Pending, ir: EditIR | None = None) -> EditIR:
        """The plan's IR as the next free version: another version may have landed since it was planned."""
        new = ir or pending.plan.applied.ir
        nxt = self.store.next_version(pending.sel.job, pending.sel.deliverable)
        if new.version == nxt:
            return new
        from polish.edit import rebuild

        name = re.sub(r"_v\d+$", f"_v{nxt}", new.timeline.name)
        return rebuild(new, version=nxt, timeline=rebuild(new.timeline, name=name))

    def check_base(self, pending: _Pending) -> None:
        sel = pending.sel
        if pending.bound and self.store.current(sel.job, sel.deliverable) != sel.version:
            raise PlanOutOfDate("the edit changed after this was planned: ask again")

    def save(
        self, pending: _Pending, *, ir: EditIR | None = None, base: EditIR | None = None
    ) -> tuple[EditIR, EditIR, Path]:
        """Save the plan's IR (or `ir`, the plan re-applied on a read-back version `base`) as the next
        version and make it current. Returns (base, new, path)."""
        self.check_base(pending)
        sel, plan = pending.sel, pending.plan
        base = base or self.load(sel)
        new = self.numbered(pending, ir)
        from edit_ir import diff

        note = "; ".join(f"{x.verb} {x.target}" for x in plan.lines)[:120]
        path = self.store.save(new, {
            "request": pending.request, "note": note, "base": base.version, "source": plan.source,
            "ops": [o.model_dump() for o in plan.ops], "diff": diff(base, new).summary(),
            "range": [sel.span.start, sel.span.end], "plan": pending.id,
        })  # fmt: skip
        self.store.set_current(sel.job, sel.deliverable, new.version)
        self.discard(pending.id)
        self._feedback(base, plan, pending.request)
        return base, new, path

    def save_reconciled(self, base: EditIR, reconciled: EditIR, summary: str) -> Path:
        """The user's hand edits read back from Resolve, as their own version (M6.5)."""
        from edit_ir import diff

        return self.store.save(reconciled, {
            "request": "reconcile", "note": f"Read back your edits in Resolve: {summary}"[:120], "base": base.version,
            "diff": diff(base, reconciled).summary(),
        })  # fmt: skip

    def revert(self, job: str, deliverable: str, version: int) -> dict[str, Any]:
        self.store.set_current(job, deliverable, version)
        ir = self.store.load(job, deliverable, version)
        return {"version": version, "timeline": ir.timeline.name, "versions": self.store.history(job, deliverable)}

    # -- environment for ops -----------------------------------------------------------------------------------
    def env(self, ir: EditIR) -> PolishEnv:
        known = [
            i.id
            for v in self.store.versions(ir.job, ir.deliverable)
            for i in self.store.load(ir.job, ir.deliverable, v).items
        ]
        fps = float(ir.timeline.fps)
        return PolishEnv(media=self._find_media, sfx=lambda name: self._find_sfx(name, fps), regenerate=None,
                         known_ids=known)  # fmt: skip

    def _find_media(self, query: str) -> FoundMedia | None:
        if self.media is None:
            return None
        from media.finder import Want

        finder = self.media()
        found = finder.find(Want(role="illustrative", query=query, name=query))
        for f in found[:3]:
            try:
                f = finder.materialize(f)
            except Exception as err:  # noqa: BLE001  # a failed download: try the next one
                log.info("polish media download failed", extra={"error": str(err)})
                continue
            if f.path:
                rest = tuple(x.path for x in found[1:6] if x.path and x.path != f.path)
                return FoundMedia(asset=f.path, source=f.source, license=f.license, credit=f.credit, alternates=rest)
        return None

    def _sfx_dirs(self) -> list[Path]:
        dirs: list[Path] = []
        if self.library_dir is not None:
            dirs.append(self.library_dir / "sfx")
        return dirs

    def _sfx_names(self) -> list[str]:
        from passes.context import builtin_sfx_names

        names = [p.stem.replace("_", " ") for d in self._sfx_dirs() if d.exists() for p in sorted(d.iterdir())
                 if p.suffix.lower() in (".wav", ".mp3", ".m4a", ".aiff")]  # fmt: skip
        return list(dict.fromkeys([*names, *builtin_sfx_names()]))

    def _find_sfx(self, name: str, fps: float) -> tuple[str, int] | None:
        want = re.sub(r"[^a-z0-9]", "", name.lower())
        for d in self._sfx_dirs():
            if not d.exists():
                continue
            for p in sorted(d.iterdir()):
                if (
                    p.suffix.lower() in (".wav", ".mp3", ".m4a", ".aiff")
                    and want
                    and want in re.sub(r"[^a-z0-9]", "", p.stem.lower())
                ):
                    return str(p), _frames(p, fps)
        from passes.context import builtin_sfx, builtin_sfx_names

        if name.strip().lower() in builtin_sfx_names():
            p = builtin_sfx(name.strip().lower())
            return str(p), _frames(p, fps)
        return None

    def _zoom_scale(self, ir: EditIR) -> float:
        if self.styles_dir is None or not ir.style:
            return 1.2
        try:
            from styles import load_pack

            pack, _ = load_pack(ir.style, self.styles_dir)
            return float(pack.zoom.punch_scale if pack.zoom.style == "punch" else pack.zoom.scale)
        except Exception:  # noqa: BLE001
            return 1.2

    def _feedback(self, base: EditIR, plan: Plan, request: str) -> None:
        if self.styles_dir is None or not base.style:
            return
        from polish.feedback import record

        try:
            record(self.styles_dir / base.style, base, plan.ops, request, plan.source)
        except OSError as err:
            log.warning("feedback not recorded", extra={"error": str(err)})


def lanes(ir: EditIR, lo: int, hi: int) -> list[dict[str, Any]]:
    """RangeTimeline lanes in track-map order (Video, Facecam, Zoom, Media, Captions, Graphics, SFX, Music)."""
    order = [("Video", "V1"), ("Facecam", "V2"), ("Zoom", "zoom"), ("Media", "V3"), ("Captions", "V4"),
             ("Graphics", "V5"), ("SFX", "A2"), ("Music", "A3")]  # fmt: skip
    out: list[dict[str, Any]] = []
    for name, key in order:
        items: list[Item] = []
        for it in ir.items:
            if it.record.end <= lo or it.record.start >= hi:
                continue
            if (key == "zoom" and it.kind == "zoom") or getattr(it, "track", None) == key:
                items.append(it)
        if items:
            out.append({
                "name": name,
                "items": [{"id": i.id, "start": _s(i.record.start, ir), "end": _s(i.record.end, ir), "label": label(i)}
                          for i in sorted(items, key=lambda i: i.record.start)],
            })  # fmt: skip
    return out


def _s(frames: int, ir: EditIR) -> float:
    return round(float(frames_to_seconds(frames, ir.timeline.fps)), 3)


def _frames(path: Path, fps: float) -> int:
    """A sound's length in timeline frames (WAV header; other formats get 1 s)."""
    try:
        with wave.open(str(path)) as w:
            return max(1, round(w.getnframes() / w.getframerate() * fps))
    except (wave.Error, EOFError, OSError):
        return round(fps)
