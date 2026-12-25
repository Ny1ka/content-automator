"""Style check (§7.9, M4.5, ADR 0026): does an edit match its preset's references?

Two readings of the same metrics:
- **Plan** (instant): counted from the IR. The retry loop uses it. Re-planning is cheap, so a cut or zoom
  rate out of tolerance is fixed before anything renders.
- **Output** (minutes): the Learn Style analyzers run on the rendered video, exactly as on a reference.
  This is the honest check: what a viewer would measure. Its score is the preset's style score.

Tolerances come from how much the references themselves vary (`aggregate`'s min/max), never narrower than
a floor per metric. Rates get one more allowance: a 40 s short can't show 0.4 of a zoom, so a rate's
band is never narrower than one event over the output's length. A preset with no references is checked
against its own values (zoom scale, caption template, zoom cap, loudness).

Technical QC rides along: black and frozen frames, clipping, gaps on V1, captions off the frame, and caption
words the transcriber wasn't sure of (names are the usual misspelling).
"""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
from __future__ import annotations

import re
import statistics
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from edit_ir import Caption, Clip, EditIR, MediaInsert, Sfx, Zoom

from .pack import StylePack


@dataclass(frozen=True)
class Metric:
    label: str
    ref: str  # aggregate path
    unit: str = ""
    rel: float = 0.0  # floor of the half-band, as a share of the target
    abs: float = 0.0  # and in the metric's units
    rate: bool = False  # events a minute: the band is at least one event over the output
    weight: float = 1.0
    places: int = 1


# Floors: what still reads as "the same style" when every reference agrees exactly (ADR 0026).
METRICS: dict[str, Metric] = {
    "cuts_per_min": Metric("Cuts per minute", "pacing.per_min", rel=0.25, abs=0.5, rate=True, weight=2),
    "shot_s": Metric("Shot length", "pacing.shot_s.median", " s", rel=0.3, abs=0.5),
    "zooms_per_min": Metric("Zooms per minute", "zoom.per_min", rel=0.25, abs=0.5, rate=True, weight=2),
    "zoom_scale": Metric("Zoom size", "zoom.punch_scale", "×", abs=0.05, places=2),
    "words_per_card": Metric("Words per caption", "captions.words_per_card", abs=1.0, places=0),
    "caption_y": Metric("Caption height", "captions.position_y", abs=0.05, places=2),
    "caption_size": Metric("Caption size", "captions.size_px", " of height", rel=0.12, places=3),
    "sfx_per_min": Metric("Sound effects per minute", "audio.sfx.per_min", rel=0.3, abs=0.5, rate=True),
    "inserts_per_min": Metric("Media inserts per minute", "inserts.per_min", rel=0.3, abs=0.5, rate=True),
    "loudness": Metric("Loudness", "audio.lufs", " LUFS", abs=1.0),
}
TRUE_PEAK_MAX_DB = -1.0
BLACK_MIN_S = 0.1
FREEZE_MIN_S = 2.0
PIP_INSET = 0.2  # the PiP band keeps clear of this share of the window on each side (eval m45)
NAME_CONF = 0.5  # a capitalised caption word below this transcriber confidence gets a spelling check


@dataclass(frozen=True)
class Target:
    value: float
    lo: float
    hi: float
    source: str  # "references" | "preset"
    n: int = 0


@dataclass(frozen=True)
class Result:
    name: str
    label: str
    value: float | None
    target: float
    lo: float
    hi: float
    unit: str
    status: str  # "in" | "low" | "high" | "na"
    score: float
    source: str
    note: str = ""


# ------------------------------------------------------------------ targets


def _scale_path(pack: StylePack) -> str:
    return "zoom.punch_scale" if pack.zoom.style == "punch" else "zoom.scale"


def _band(m: Metric, med: float, lo: float, hi: float, tol: float) -> tuple[float, float]:
    floor = max(m.rel * abs(med), m.abs)
    lo, hi = min(lo, med - floor), max(hi, med + floor)
    return med - (med - lo) * tol, med + (hi - med) * tol


def targets(pack: StylePack, learning: dict[str, Any] | None) -> dict[str, Target]:
    """What each metric should be, and its tolerance. From the references when the preset learned from
    them, else from the preset's own values."""
    tol = pack.check.tolerance
    values: dict[str, Any] = (learning or {}).get("values") or {}
    out: dict[str, Target] = {}
    ref_h = float((values.get("layout.height") or {}).get("median") or pack.format.height)
    for name, m in METRICS.items():
        path = _scale_path(pack) if name == "zoom_scale" else m.ref
        v = values.get(path)
        if not isinstance(v, dict) or v.get("median") is None:
            continue
        med, lo, hi = float(v["median"]), float(v["min"]), float(v["max"])
        if name == "caption_size":  # pixels at the reference's size → share of the frame height
            med, lo, hi = med / ref_h, lo / ref_h, hi / ref_h
        a, b = _band(m, med, lo, hi, tol)
        out[name] = Target(round(med, 4), round(max(0.0, a), 4), round(b, 4), "references", int(v.get("n") or 1))
    z, c = pack.zoom, pack.captions
    own: dict[str, float] = {"loudness": pack.audio.loudness_lufs}
    if z.enabled:
        own["zoom_scale"] = z.punch_scale if z.style == "punch" else z.scale
    if c.enabled:
        own |= {
            "words_per_card": c.words_per_card,
            "caption_y": c.position_y,
            "caption_size": c.size_px / pack.format.height,
        }
    for name, val in own.items():
        if name == "loudness" or name not in out:  # loudness: the render aims at the preset's target
            a, b = _band(METRICS[name], val, val, val, tol)
            out[name] = Target(round(val, 4), round(a, 4), round(b, 4), "preset")
    if "zooms_per_min" not in out:
        cap = z.max_per_min if z.enabled else 0.0
        out["zooms_per_min"] = Target(round(cap / 2, 2), 0.0, cap, "preset")  # a cap, not a target
    ins = pack.inserts
    if ins.enabled and ins.per_min > 0 and "inserts_per_min" not in out:
        a, b = _band(METRICS["inserts_per_min"], ins.per_min, ins.per_min, ins.per_min, tol)
        out["inserts_per_min"] = Target(round(ins.per_min, 4), round(max(0.0, a), 4), round(b, 4), "preset")
    if not c.enabled:
        for name in ("words_per_card", "caption_y", "caption_size"):
            out.pop(name, None)
    return out


# ------------------------------------------------------------------ readings


def plan_values(ir: EditIR) -> dict[str, float]:
    """The metrics as the plan has them: counted from the IR. Only the edit's own cuts: the VOD's scene
    detector and the reference analyzer don't agree on the footage's own scene changes (eval m45), so
    those only stop retries that can't help (`source_cuts`)."""
    fps = float(ir.timeline.fps)
    minutes = max(1e-6, ir.duration / fps / 60)
    v1 = sorted((i for i in ir.items if isinstance(i, Clip) and i.track == "V1"), key=lambda i: i.record.start)
    zooms = [i for i in ir.items if isinstance(i, Zoom)]
    caps = [i for i in ir.items if isinstance(i, Caption)]
    out: dict[str, float] = {
        "cuts_per_min": max(0, len(v1) - 1) / minutes,
        "zooms_per_min": len(zooms) / minutes,
        "sfx_per_min": sum(1 for i in ir.items if isinstance(i, Sfx)) / minutes,
        "inserts_per_min": sum(1 for i in ir.items if isinstance(i, MediaInsert)) / minutes,
    }
    if v1:
        out["shot_s"] = statistics.median(c.record.duration / fps for c in v1)
    if zooms:
        out["zoom_scale"] = statistics.median(z.scale for z in zooms)
    if caps:
        out["words_per_card"] = statistics.median(len(c.words) for c in caps)
        out["caption_y"] = caps[0].style.position_y
        out["caption_size"] = caps[0].style.size_px / ir.timeline.height
    return out


def source_cuts(ir: EditIR, v1: list[Clip], view: Any) -> tuple[int, list[float]]:
    """Scene changes in the source inside the kept clips, and the shot lengths that leaves (seconds)."""
    fps = float(ir.timeline.fps)
    src = {k: float(s.fps) for k, s in ir.sources.items()}
    starts = sorted(a for a, _ in view.shots) if view is not None and view.has("shots.json") else []
    n, shots = 0, []
    for c in v1:
        a = c.source_in / src.get(c.source_id, fps)
        b = a + c.record.duration / fps
        inner = [t for t in starts if a + 0.05 < t < b - 0.05]
        n += len(inner)
        edges = [a, *inner, b]
        shots += [y - x for x, y in zip(edges, edges[1:], strict=False)]
    return n, shots


def layout_hint(ir: EditIR) -> dict[str, Any] | None:
    """Where the IR put the facecam, in the analyzer's layout terms; None: no facecam (full frame)."""
    v2 = [i for i in ir.items if isinstance(i, Clip) and i.track == "V2"]
    if not v2:
        return None
    p = v2[0].placement
    if p.w >= 0.98 and p.y <= 0.01:  # facecam across the top: a split
        return {"layout": "facecam_top", "split": round(p.y + p.h, 3)}
    # inside the window, like the analyzer's face box: a punch zoom moves the window's edge content too
    ix, iy = p.w * PIP_INSET, p.h * PIP_INSET
    box = [round(p.x + ix, 3), round(p.y + iy, 3), round(p.x + p.w - ix, 3), round(p.y + p.h - iy, 3)]
    return {"layout": "pip", "split": None, "box": box}


def output_values(m: dict[str, Any], pack: StylePack) -> dict[str, float]:
    """The metrics as the analyzers measured them on the rendered video."""

    def get(path: str) -> float | None:
        cur: Any = m
        for k in path.split("."):
            cur = cur.get(k) if isinstance(cur, dict) else None
        return float(cur) if isinstance(cur, int | float) and not isinstance(cur, bool) else None

    out: dict[str, float] = {}
    for name, metric in METRICS.items():
        v = get(_scale_path(pack) if name == "zoom_scale" else metric.ref)
        if v is None:
            continue
        if name == "caption_size":
            v /= float(m["layout"].get("height") or pack.format.height)
        out[name] = v
    if not m["captions"].get("present"):
        for name in ("words_per_card", "caption_y", "caption_size"):
            out.pop(name, None)
    if (m["zoom"].get("per_min") or 0) == 0:
        out.pop("zoom_scale", None)
    return out


# ------------------------------------------------------------------ compare


def compare(
    values: dict[str, float], tg: dict[str, Target], duration_s: float, *, inserts_built: bool = True
) -> list[Result]:
    out: list[Result] = []
    for name, t in tg.items():
        m = METRICS[name]
        lo, hi = t.lo, t.hi
        if m.rate and duration_s > 0:  # one event more or less is never out of style
            one = 60.0 / duration_s
            lo, hi = min(lo, max(0.0, t.value - one)), max(hi, t.value + one)
        v = values.get(name)
        note = ""
        if name == "inserts_per_min" and not inserts_built:
            v, note = None, "Inserts are off in this preset: turn them on to match the references"
        if v is None:
            out.append(Result(name, m.label, None, t.value, lo, hi, m.unit, "na", 0.0, t.source, note))
            continue
        half = max((hi - lo) / 2, 1e-6)
        if lo <= v <= hi:
            status, score = "in", 1.0
        else:
            status = "low" if v < lo else "high"
            score = max(0.0, 1.0 - (lo - v if v < lo else v - hi) / half)
        r = round
        out.append(
            Result(
                name, m.label, r(v, 4), r(t.value, 4), r(lo, 4), r(hi, 4), m.unit, status, r(score, 3), t.source, note
            )
        )
    order = {"low": 0, "high": 0, "in": 1, "na": 2}
    return sorted(out, key=lambda x: (order[x.status], -METRICS[x.name].weight))


def score(results: list[Result]) -> int | None:
    rs = [r for r in results if r.status != "na"]
    if not rs:
        return None
    w = sum(METRICS[r.name].weight for r in rs)
    return round(100 * sum(METRICS[r.name].weight * r.score for r in rs) / w)


def failing(results: list[Result]) -> list[Result]:
    return [r for r in results if r.status in ("low", "high")]


# ------------------------------------------------------------------ retry


def adjust(
    pack: StylePack, results: list[Result], *, duration_s: float = 60.0, source_cuts_per_min: float = 0.0
) -> tuple[StylePack, list[str]] | None:
    """A copy of the pack with the passes behind failing rate metrics re-tuned, or None when nothing is left
    to try. Values the user set by hand are left alone, and the preset itself is never changed.

    `source_cuts_per_min`: the footage's own scene changes. Tightening fewer pauses can't remove those, so
    when they alone are over the band the pacing is left as it is."""
    bad = {r.name: r for r in failing(results)}
    hand = {k for k, v in pack.provenance.items() if v == "hand"}
    why: list[str] = []
    pacing, zoom = pack.pacing, pack.zoom
    cuts = bad.get("cuts_per_min") or bad.get("shot_s")
    if cuts is not None and pacing.pause_mode == "tighten" and "pacing.min_pause_s" not in hand:
        fewer = cuts.status == "high" if cuts.name == "cuts_per_min" else cuts.status == "low"
        if fewer and source_cuts_per_min > (cuts.hi if cuts.name == "cuts_per_min" else 0.0):
            fewer = None  # the footage cuts this much by itself
        cur = pacing.min_pause_s if pacing.min_pause_s is not None else 0.4
        new = cur if fewer is None else round(min(1.2, cur + 0.2), 2) if fewer else round(max(0.25, cur - 0.1), 2)
        if new != cur:
            pacing = pacing.model_copy(update={"min_pause_s": new})
            why.append(f"{'fewer' if fewer else 'more'} cuts: tighten pauses from {new} s")
    zr = bad.get("zooms_per_min")
    if zr is not None and zoom.enabled:
        upd: dict[str, Any] = {}
        if zr.status == "low":
            missing = [t for t in ("reaction", "emphasis_word") if t not in zoom.triggers]
            if missing and "zoom.triggers" not in hand:
                upd["triggers"] = [*zoom.triggers, *missing]
                why.append(f"more zooms: also on {', '.join(m.replace('_', ' ') for m in missing)}")
            elif zoom.min_gap_s > 1.5 and "zoom.min_gap_s" not in hand:
                upd["min_gap_s"] = round(max(1.5, zoom.min_gap_s * 0.7), 2)
                why.append(f"more zooms: at least {upd['min_gap_s']} s apart")
            if zoom.max_per_min < zr.hi and "zoom.max_per_min" not in hand:
                upd["max_per_min"] = round(zr.hi, 1)
        elif "zoom.max_per_min" not in hand:
            # the zoom pass caps zooms per 60 s window: on a shorter clip the cap is the count
            minutes = min(1.0, duration_s / 60)
            cap = float(max(1, int(zr.hi * minutes))) if minutes < 1 else max(1.0, round(zr.hi, 1))
            if cap < zoom.max_per_min:
                upd["max_per_min"] = cap
                why.append(f"fewer zooms: at most {cap:g} {'in this clip' if minutes < 1 else 'a minute'}")
        if upd:
            zoom = zoom.model_copy(update=upd)
    if not why:
        return None
    return pack.model_copy(update={"pacing": pacing, "zoom": zoom}), why


# ------------------------------------------------------------------ technical QC


def _ffmpeg_detect(video: Path, vf: str) -> str:
    r = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostdin", "-i", str(video), "-vf", vf, "-an", "-f", "null", "-"],
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    return r.stderr


def black_frames(video: Path) -> list[tuple[float, float]]:
    log = _ffmpeg_detect(video, f"blackdetect=d={BLACK_MIN_S}:pix_th=0.10")
    return [(float(a), float(b)) for a, b in re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", log)]


def frozen_frames(video: Path) -> list[tuple[float, float]]:
    log = _ffmpeg_detect(video, f"freezedetect=n=-60dB:d={FREEZE_MIN_S}")
    starts = [float(x) for x in re.findall(r"freeze_start: ([\d.]+)", log)]
    ends = [float(x) for x in re.findall(r"freeze_end: ([\d.]+)", log)]
    if len(ends) < len(starts):  # frozen until the end: no freeze_end is printed
        d = re.search(r"Duration: (\d+):(\d+):([\d.]+)", log)
        end = int(d[1]) * 3600 + int(d[2]) * 60 + float(d[3]) if d else starts[-1] + FREEZE_MIN_S
        ends.append(end)
    return list(zip(starts, ends, strict=True))


def qc_plan(ir: EditIR, view: Any = None) -> list[dict[str, Any]]:
    """Problems visible in the plan itself."""
    fps = float(ir.timeline.fps)
    out: list[dict[str, Any]] = []
    v1 = sorted((i for i in ir.items if isinstance(i, Clip) and i.track == "V1"), key=lambda i: i.record.start)
    pos = 0
    for c in v1:
        if c.record.start > pos:
            out.append({"code": "v1_gap", "severity": "fail", "t": round(pos / fps, 2),
                        "message": f"Nothing on V1 for {(c.record.start - pos) / fps:.2f} s"})  # fmt: skip
        pos = max(pos, c.record.start + c.record.duration)
    if v1 and pos < ir.duration:
        out.append({"code": "v1_gap", "severity": "fail", "t": round(pos / fps, 2), "message": "V1 ends early"})
    h = ir.timeline.height
    for c in (i for i in ir.items if isinstance(i, Caption)):
        lines = 2 if len(c.text) > 16 else 1
        half = c.style.size_px * 1.2 * lines / 2 / h
        if c.style.position_y - half < 0 or c.style.position_y + half > 1:
            out.append({"code": "caption_off_frame", "severity": "fail", "t": round(c.record.start / fps, 2),
                        "message": f"Caption “{c.text}” runs off the frame"})  # fmt: skip
            break
    for c in (i for i in ir.items if isinstance(i, Clip)):
        p = c.placement
        if p.x < -0.001 or p.y < -0.001 or p.x + p.w > 1.001 or p.y + p.h > 1.001:
            out.append({"code": "off_screen", "severity": "warn", "t": round(c.record.start / fps, 2),
                        "message": f"{c.track} clip reaches past the frame"})  # fmt: skip
    if view is not None:
        unsure = _unsure_names(ir, view)
        if unsure:
            out.append({"code": "check_spelling", "severity": "warn", "t": None,
                        "message": f"Check the spelling of: {', '.join(unsure[:6])}", "words": unsure})  # fmt: skip
    return out


def _unsure_names(ir: EditIR, view: Any) -> list[str]:
    """Capitalised caption words the transcriber was unsure of: names are where captions go wrong."""
    conf: dict[str, float] = {}
    for w in view.words:
        k = re.sub(r"[^\w']", "", w.text).lower()
        conf[k] = min(conf.get(k, 1.0), float(w.conf))
    out: list[str] = []
    for c in (i for i in ir.items if isinstance(i, Caption)):
        for cw in c.words:
            raw = re.sub(r"[^\w']", "", cw.text)
            if len(raw) < 3 or not raw[0].isupper() or raw.lower() in _COMMON or raw.isupper():
                continue  # "I", "A", sentence starts like "What", shouted "NO": not names
            if conf.get(raw.lower(), 1.0) < NAME_CONF and raw not in out:
                out.append(raw)
    return out


_COMMON = {"i", "the", "a", "and", "but", "so", "oh", "what", "that", "this", "it", "we", "you", "no", "yes", "okay"}


def qc_output(video: Path, m: dict[str, Any] | None, pack: StylePack) -> list[dict[str, Any]]:
    """Problems only the render shows."""
    out: list[dict[str, Any]] = []
    dip = pack.transitions.duration_s + 0.05 if pack.transitions.kind == "dip" else 0.0
    for a, b in black_frames(video):
        if b - a > dip:
            out.append({"code": "black", "severity": "fail", "t": round(a, 2), "message": f"Black for {b - a:.1f} s"})
    for a, b in frozen_frames(video):
        out.append(
            {"code": "frozen", "severity": "warn", "t": round(a, 2), "message": f"Picture frozen for {b - a:.1f} s"}
        )
    tp = (m or {}).get("audio", {}).get("true_peak_db")
    if isinstance(tp, int | float) and tp > TRUE_PEAK_MAX_DB:
        out.append({"code": "clipping", "severity": "fail", "t": None, "message": f"Audio peaks at {tp:.1f} dBTP"})
    return out


# ------------------------------------------------------------------ the check


def check_plan(ir: EditIR, pack: StylePack, learning: dict[str, Any] | None, view: Any = None) -> dict[str, Any]:
    tg = targets(pack, learning)
    tg.pop("loudness", None)  # the render sets it
    tg.pop("sfx_per_min", None)  # the analyzer hears every effect-like sound, the plan only its own
    dur = ir.duration / float(ir.timeline.fps)
    res = compare(plan_values(ir), tg, dur, inserts_built=_inserts_built(ir, pack))
    v1 = sorted((i for i in ir.items if isinstance(i, Clip) and i.track == "V1"), key=lambda i: i.record.start)
    src = source_cuts(ir, v1, view)[0] / max(1e-6, dur / 60)
    qc = qc_plan(ir, view)
    band = next((r for r in res if r.name == "cuts_per_min"), None)
    if band is not None and src > band.hi:
        qc.append({"code": "busy_footage", "severity": "warn", "t": None,
                   "message": f"The footage changes scene about {src:.0f} times a minute by itself; "
                   f"the references cut at most {band.hi:.1f}"})  # fmt: skip
    return {
        "score": score(res),
        "metrics": [asdict(r) for r in res],
        "qc": qc,
        "results": res,
        "duration_s": round(dur, 2),
        "source_cuts_per_min": round(src, 2),
    }


def _inserts_built(ir: EditIR, pack: StylePack | None = None) -> bool:
    """Whether the insert rate is checked: pass 6 ran (Phase 5), or the IR has inserts anyway."""
    return (pack is not None and pack.inserts.enabled) or any(isinstance(i, MediaInsert) for i in ir.items)


def open_slots(ir: EditIR) -> int:
    """Slots that render nothing: they count as planned inserts (external-media plan §3.6)."""
    return sum(1 for i in ir.items if isinstance(i, MediaInsert) and i.slot and not i.asset)


def check_output(
    video: Path,
    ir: EditIR | None,
    pack: StylePack,
    learning: dict[str, Any] | None,
    work: Path,
    *,
    progress: Any = None,
) -> dict[str, Any]:
    """Measure the rendered `video` like a reference and compare. Minutes: the full analyzers run."""
    from .measure.measure import measure_reference

    m = measure_reference(video, work, progress=progress, layout_hint=layout_hint(ir) if ir else None)
    tg = targets(pack, learning)
    duration = float(m["layout"].get("duration_s") or (ir.duration / float(ir.timeline.fps) if ir else 0.0))
    values = output_values(m, pack)
    if ir is not None and open_slots(ir) and duration > 0 and "inserts_per_min" in values:
        values["inserts_per_min"] += open_slots(ir) / (duration / 60)
    res = compare(values, tg, duration, inserts_built=ir is not None and _inserts_built(ir, pack))
    return {
        "score": score(res),
        "metrics": [asdict(r) for r in res],
        "qc": qc_output(video, m, pack),
        "index": m.get("index"),
    }


def learning_for(folder: Path) -> dict[str, Any] | None:
    """What Learn Style found for the preset in `folder` (refs.json), or None."""
    import json

    f = folder / "refs.json"
    try:
        data = json.loads(f.read_text())
    except (FileNotFoundError, ValueError):
        return None
    out = data.get("learning")
    return out if isinstance(out, dict) else None
