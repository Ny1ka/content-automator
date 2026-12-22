"""Measure reference videos and turn the numbers into style.json values (M4.2, §7.3 step 2).

`measure_reference` indexes one video (reference.py) and runs every analyzer. `aggregate` takes the
median across references. `style_patch` maps it onto StylePack fields; every value it sets is recorded
as "measured" by `PresetStore.update(..., source="measured")`. Code measures; no model is called.
"""

from __future__ import annotations

import json
import math
import statistics
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from index.view import IndexView

from . import audio as au
from . import captions as cap
from . import color as col
from . import cuts as cu
from . import inserts as im
from . import motion as mo
from . import repeats as rp
from . import verify as vf
from .layout import bands, face_bands, facecam_band
from .reference import frames, index_reference, read_motion

MEASURE_VERSION = 4  # 2: pixel jump cuts, pop from pixels, repeated effects. 3: inserts. 4: event times
MIN_GAP_SHARE = 0.5  # the pack's minimum gap between zooms, as a share of the shortest gaps seen
SFX_ON_ZOOM = 0.3  # share of zooms with a recognized effect within TRIGGER_S that turns effects on
TRIGGER_S = 0.5  # a zoom "lands on" something within this of its start
# Across references: a number whose middle half spans at most this share of its median, or a choice this
# share of references make, is the style's signature; the rest varies from video to video (M4.4 shows
# which, M4.5 widens tolerances for it).
SIGNATURE_SPREAD = 0.25
SIGNATURE_SHARE = 0.6
NOT_STYLE = {"layout.height"}  # facts about the file, never part of a signature
INSERTS_ON_PER_MIN = 0.5  # references with at least this many inserts a minute (median) turn inserts on

Progress = Callable[[str, float], None]


def measure_view(view: IndexView) -> dict[str, Any]:
    lay: dict[str, Any] = view.read_json("layout_ref.json")
    fps = 30.0  # the reference proxy's rate
    fr = frames(view)
    motion = read_motion(view)
    bs = bands(lay)
    proxy = view.dir / "proxy.mp4"
    fb = face_bands(lay)
    diffs = vf.band_diffs(proxy, bs) if proxy.exists() else None
    pixel = cu.pixel_jumps(diffs, fps, fb, _voice_pauses(view)) if fb and diffs is not None else []
    cuts = cu.detect_cuts(
        [a for a, _ in view.shots[1:]],
        fr["t"],
        fr["ydif"],
        motion,
        fps,
        steady_band=facecam_band(lay),
        face_bands=fb,
        pixel_cuts=pixel,
    )
    found = vf.check(proxy, mo.all_band_events(motion, cuts, fps), bs, fps)
    zooms = vf.merge([*found, *vf.punches(proxy, motion, bs, fps, cuts)], fps)
    # inserted media is measured on its own: its edges aren't the creator's cuts and what moves inside it
    # isn't their zooms (zooms come first so that a punch in and out isn't taken for an insert)
    media = im.measure_inserts(view, [(e.start, e.end) for _, e in zooms], [b for b in bs if len(b) == 2])
    spans = [(float(i["start"]), float(i["end"])) for i in media["items"]]
    pad = 2.5 / fps
    zooms = [(b, e) for b, e in zooms if not any(a - pad <= e.start <= z + pad for a, z in spans)]
    cuts = [c for c in cuts if not any(a - pad <= c <= z + pad for a, z in spans)]
    # a zoom's frames change a lot, so a cut detector may flag them: they're not cuts
    cuts = [c for c in cuts if not any(e.start - 1.5 / fps <= c <= e.end + 1.5 / fps for _, e in zooms)]
    zoom = mo.summarize([e for _, e in zooms], view.duration)
    zoom["bands"] = [b for b, e in zooms if e.kind == "in"]
    zoom["available"] = bool(motion)
    pacing = cu.measure_cuts(cuts, view.duration, fr["t"], fr["yavg"], fr["ydif"], fps, diffs)
    sound = au.measure_audio(view, cuts, fps)
    ins = [e for _, e in zooms if e.kind == "in"]
    zoom["in_times"] = [round(e.start, 3) for e in ins]
    zoom["holds"] = [[round(e.start, 3), round(e.end, 3)] for e in ins]  # the zoom-in moves; the hold follows
    sound["sfx"]["repeated"] = repeated_effects(view, [e.start for e in ins])
    media_fx = repeated_effects(view, [float(i["start"]) for i in media["items"]])
    hit = set(media_fx.get("times") or [])
    for i in media["items"]:
        i["sfx"] = media_fx.get("asset") if round(float(i["start"]), 3) in hit else None
    media["sfx"] = media_fx
    return {
        "version": MEASURE_VERSION,
        "layout": lay,
        "pacing": pacing,
        "pauses": _pauses(view),
        "zoom": zoom,
        "triggers": triggers(view, ins, sound["sfx"]["hits"], sound["sfx"]["repeated"]),
        "captions": cap.measure_captions(view, int(lay["width"]), int(lay["height"])),
        "audio": sound,
        "color": col.measure_color(fr),
        "inserts": media,
    }


def measure_reference(
    video: Path, work: Path, *, progress: Progress | None = None, layout_hint: dict[str, Any] | None = None
) -> dict[str, Any]:
    t0 = time.monotonic()
    view = index_reference(video, work, progress=progress, layout_hint=layout_hint)
    cached = view.dir / "measurements.json"
    if cached.exists():
        data: dict[str, Any] = json.loads(cached.read_text())
        if data.get("version") == MEASURE_VERSION:
            return {**data, "index": str(view.dir)}
    out = {
        **measure_view(view),
        "video": str(video),
        "seconds": round(time.monotonic() - t0, 1),
        "index": str(view.dir),
    }
    cached.write_text(json.dumps(out, indent=1))
    return out


def _voice_pauses(view: IndexView) -> list[tuple[float, float]]:
    sil: dict[str, Any] = view.read_json("silences.json") if view.has("silences.json") else {}
    voice: list[dict[str, Any]] = sil.get("voice") or []
    return [(float(x["start"]), float(x["end"])) for x in voice]


def _pauses(view: IndexView) -> dict[str, Any]:
    """Pauses left in the edit: the voice detector's silences (word gaps from Whisper's timings as a
    fallback; they run long)."""
    sil: dict[str, Any] = view.read_json("silences.json") if view.has("silences.json") else {}
    voice: list[dict[str, Any]] = sil.get("voice") or []
    gaps = [float(x["end"]) - float(x["start"]) for x in voice]
    if not gaps:
        ws = view.words if view.has("transcript.json") else []
        gaps = [b.start - a.end for a, b in zip(ws, ws[1:], strict=False) if b.start > a.end]
    if not gaps:
        return {}
    gaps.sort()
    return {"p90_s": round(gaps[int(0.9 * (len(gaps) - 1))], 2), "max_s": round(gaps[-1], 2)}


def repeated_effects(view: IndexView, times: Sequence[float]) -> dict[str, Any]:
    """An effect sample reused at the zooms (repeats.py), and which available effect it's closest to."""
    from passes.context import builtin_sfx, builtin_sfx_names

    if len(times) < 2:
        return {"share": None}
    x = rp.load_audio(Path(str(view.manifest["vod"]["path"])))
    out = rp.repeated(x, times)
    if out["times"]:
        near = rp.nearest_asset(x, out["times"], {n: builtin_sfx(n) for n in builtin_sfx_names()})
        if near:
            out["asset"], out["asset_score"] = near
    return out


def triggers(
    view: IndexView,
    zoom_ins: Sequence[mo.ZoomEvent],
    sfx: Sequence[dict[str, Any]],
    repeated: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """What zooms land on: a loud spike, a laugh or scream, a sound effect, or a word right then."""
    if not zoom_ins:
        return {}
    spikes = [float(e["start"]) for e in view.audio_events] if view.has("audio_events.json") else []
    reacts = [float(e["start"]) for e in view.sound_events]
    hits = [float(h["t"]) for h in sfx]
    word_starts = [w.start for w in view.words] if view.has("transcript.json") else []

    def share(ts: Sequence[float]) -> float:
        return round(sum(1 for z in zoom_ins if any(abs(t - z.start) <= TRIGGER_S for t in ts)) / len(zoom_ins), 2)

    return {
        "loud_spike": share(spikes),
        "reaction": share(reacts),
        # a recognized effect at the zoom, or a sample repeated across zooms, whichever finds more
        "sfx": max(share(hits), float((repeated or {}).get("share") or 0.0)),
        "word": share(word_starts),
    }


# ------------------------------------------------------------------ across references


def _med(xs: Sequence[Any]) -> float | None:
    vals = [float(x) for x in xs if isinstance(x, int | float) and not isinstance(x, bool)]
    return round(statistics.median(vals), 3) if vals else None


def _get(m: dict[str, Any], path: str) -> Any:
    cur: Any = m
    for k in path.split("."):
        if not isinstance(cur, dict) or k not in cur:
            return None
        cur = cur[k]  # pyright: ignore[reportUnknownVariableType]
    return cur  # pyright: ignore[reportUnknownVariableType]


NUMERIC = (
    "layout.duration_s", "layout.height", "layout.split",
    "pacing.per_min", "pacing.shot_s.median", "pacing.hook.cuts_first_3s", "pacing.transitions.per_min",
    "pauses.p90_s",
    "zoom.per_min", "zoom.scale", "zoom.punch_scale", "zoom.punch_share", "zoom.in_s", "zoom.out_s", "zoom.hold_s",
    "zoom.min_gap_s",
    "triggers.loud_spike", "triggers.reaction", "triggers.sfx",
    "captions.size_px", "captions.words_per_card", "captions.max_chars", "captions.position_y",
    "captions.line_height", "captions.uppercase_share", "captions.pop_share", "captions.lead_s",
    "audio.lufs", "audio.true_peak_db", "audio.music.share", "audio.music.under_voice_db", "audio.sfx.per_min",
    "audio.beats.on_beat", "audio.beats.chance",
    "color.brightness", "color.contrast", "color.saturation",
    "inserts.per_min", "inserts.duration_s.p25", "inserts.duration_s.p75",
)  # fmt: skip
CHOICES = (
    "audio.sfx.repeated.asset", "inserts.placement", "inserts.sfx.asset", "layout.aspect", "layout.layout",
    "captions.font", "captions.fill", "captions.stroke_color", "captions.emphasis_fill", "pacing.transitions.kind",
)  # fmt: skip


def aggregate(ms: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Medians of numbers and the most common choice across references, with the spread of each number.

    Works the same for two similar videos or fifty clips of one creator. `agreement` says, per field, how
    closely the references agree (the middle half's spread over the median for numbers, the winning
    share for choices), and `signature` lists the fields they agree on."""
    out: dict[str, Any] = {"references": len(ms)}
    agree: dict[str, float] = {}
    signature: list[str] = []
    for path in NUMERIC:
        vals = [v for m in ms if isinstance(v := _get(m, path), int | float) and not isinstance(v, bool)]
        if vals:
            med = _med(vals)
            out[path] = {"median": med, "min": round(min(vals), 3), "max": round(max(vals), 3), "n": len(vals)}
            if len(vals) >= 2 and med is not None:
                q1, q3 = statistics.quantiles(vals, n=4, method="inclusive")[::2]
                spread = (q3 - q1) / max(abs(med), 1e-6) if med else (0.0 if q3 == q1 else 1.0)
                agree[path] = round(spread, 3)
                if spread <= SIGNATURE_SPREAD and path not in NOT_STYLE:
                    signature.append(path)
    for path in CHOICES:
        vals = [v for m in ms if (v := _get(m, path)) is not None]
        if vals:
            out[path] = max(vals, key=vals.count)  # a tie goes to the first reference
            if len(vals) >= 2:
                share = vals.count(out[path]) / len(vals)
                agree[path] = round(share, 3)
                if share >= SIGNATURE_SHARE:
                    signature.append(path)
    out["agreement"] = agree
    out["signature"] = signature
    out["captions.present"] = sum(1 for m in ms if _get(m, "captions.present")) >= max(1, len(ms) / 2)
    # inserts pool across references: the rules count every insert seen
    pooled: list[dict[str, Any]] = []
    for ref, m in enumerate(ms):
        items: list[dict[str, Any]] = _get(m, "inserts.items") or []
        keep = ("start", "kind", "triggers", "duration", "placement", "sfx")
        pooled += [{"ref": ref, **{k: i.get(k) for k in keep}} for i in items]
    out["inserts.items"] = pooled
    return out


def style_patch(agg: dict[str, Any], height_px: int) -> dict[str, Any]:
    """StylePack values from the aggregate. Only what was measured; the rest stays as the base preset."""

    def med(path: str) -> float | None:
        v = agg.get(path)
        return float(v["median"]) if isinstance(v, dict) and v.get("median") is not None else None  # pyright: ignore[reportUnknownMemberType, reportUnknownArgumentType]

    patch: dict[str, dict[str, Any]] = {}
    fmt: dict[str, Any] = {}
    aspect = agg.get("layout.aspect")
    if aspect in ("9:16", "1:1", "16:9", "4:5"):
        fmt["aspect"] = aspect
        fmt["width"], fmt["height"] = {
            "9:16": (1080, 1920),
            "1:1": (1080, 1080),
            "16:9": (1920, 1080),
            "4:5": (1080, 1350),
        }[aspect]
        height_px = fmt["height"]
    lay = agg.get("layout.layout")
    split = med("layout.split")
    if lay == "facecam_top" and split:
        fmt["layout"], fmt["facecam_share"] = "facecam_top", round(min(0.6, max(0.2, split)), 2)
    elif lay == "pip":
        fmt["layout"] = "square_pip" if aspect == "1:1" else "full" if aspect == "16:9" else "center_crop"
    elif lay == "full":
        fmt["layout"] = "full" if aspect == "16:9" else "center_crop"
    dur = agg.get("layout.duration_s")
    if isinstance(dur, dict):
        fmt["min_len_s"] = max(5.0, math.floor(float(dur["min"]) * 0.5))  # pyright: ignore[reportUnknownArgumentType]
        fmt["max_len_s"] = max(fmt["min_len_s"] + 5, math.ceil(float(dur["max"]) * 1.2))  # pyright: ignore[reportUnknownArgumentType]
    if fmt:
        patch["format"] = fmt
    if (p := med("pauses.p90_s")) is not None:
        patch["pacing"] = {"max_dead_air_s": round(min(3.0, max(0.2, p)), 2)}
    z: dict[str, Any] = {}
    per_min = med("zoom.per_min")
    if per_min is not None:
        z["enabled"] = per_min >= 0.5
        z["max_per_min"] = round(max(1.0, per_min * 1.25), 1)
    if (sc := med("zoom.scale")) is not None and sc > 1:
        z["scale"] = round(min(2.0, max(1.05, sc)), 2)
    if (pc := med("zoom.punch_scale")) is not None and pc > 1:
        z["punch_scale"] = round(min(2.0, max(1.05, pc)), 2)
    if (ps := med("zoom.punch_share")) is not None:
        z["style"] = "punch" if ps >= 0.5 else "smooth"
    for src, dst in (("zoom.in_s", "in_s"), ("zoom.out_s", "out_s"), ("zoom.hold_s", "hold_s")):
        if (v := med(src)) is not None:
            z[dst] = round(max(0.0, v), 2)
    if (g := med("zoom.min_gap_s")) is not None:
        z["min_gap_s"] = round(max(0.0, g * MIN_GAP_SHARE), 2)  # a few references show gaps, not the floor
    if z.get("style") == "punch":
        z["in_s"] = z["out_s"] = 0.0
    trig: list[str] = []
    if (med("triggers.loud_spike") or 0) >= 0.3 or (med("triggers.reaction") or 0) >= 0.3:
        trig.append("loud_spike")
    if (med("triggers.reaction") or 0) >= 0.3:
        trig.append("reaction")
    if trig:
        z["triggers"] = [*trig, "cue"]
    if z:
        patch["zoom"] = z
    c: dict[str, Any] = {"enabled": bool(agg.get("captions.present"))}
    if c["enabled"]:
        if (w := med("captions.words_per_card")) is not None:
            c["words_per_card"] = int(min(8, max(1, round(w))))
        if (mc := med("captions.max_chars")) is not None:
            c["max_chars"] = int(max(8, mc))
        if (y := med("captions.position_y")) is not None:
            c["position_y"] = round(min(0.95, max(0.05, y)), 2)
        if (sz := med("captions.size_px")) is not None:
            c["size_px"] = int(round(sz * height_px / max(1, med("layout.height") or height_px)))
        elif (lh := med("captions.line_height")) is not None:
            c["size_px"] = int(round(lh * height_px * cap.PX_PER_BOX))
        if (u := med("captions.uppercase_share")) is not None:
            c["uppercase"] = u >= 0.9
        if (pop := med("captions.pop_share")) is not None:
            c["animation"] = "pop" if pop >= 0.3 else "none"
        for src, dst in (
            ("captions.fill", "fill"),
            ("captions.stroke_color", "stroke_color"),
            ("captions.emphasis_fill", "emphasis_fill"),
            ("captions.font", "font"),
        ):
            if isinstance(agg.get(src), str):
                c[dst] = agg[src]
    patch["captions"] = c
    # The classifier misses quiet effects under speech and hears in-game clicks as effects, so only a
    # positive, zoom-aligned reading changes the pack; anything else leaves the base preset's choice.
    if (med("triggers.sfx") or 0) >= SFX_ON_ZOOM:
        patch["sfx"] = {"enabled": True}
        if isinstance(asset := agg.get("audio.sfx.repeated.asset"), str):
            patch["sfx"]["on_zoom"] = asset
    mu: dict[str, Any] = {}
    if (share := med("audio.music.share")) is not None:
        mu["enabled"] = share >= 0.3
    if (uv := med("audio.music.under_voice_db")) is not None:
        mu["gain_db"] = round(min(-6.0, max(-30.0, -14.0 + uv)), 1)  # voice sits near -14 LUFS
    if (ob := med("audio.beats.on_beat")) is not None:
        mu["beat_sync"] = ob >= max(0.5, 2 * (med("audio.beats.chance") or 0))
    if mu:
        patch["music"] = mu
    if (lufs := med("audio.lufs")) is not None:
        patch["audio"] = {"loudness_lufs": round(min(-9.0, max(-23.0, lufs)), 1)}
    kind = agg.get("pacing.transitions.kind")
    if kind in ("cut", "dip", "fade"):
        patch["transitions"] = {"kind": kind, "duration_s": 0.0 if kind == "cut" else 0.25}
        if (tp := med("pacing.transitions.per_min")) is not None:
            patch["transitions"]["per_min"] = round(tp, 2)
    if (ipm := med("inserts.per_min")) is not None:
        items: list[dict[str, Any]] = agg.get("inserts.items") or []
        ins: dict[str, Any] = {"enabled": ipm >= INSERTS_ON_PER_MIN, "per_min": round(ipm, 2)}
        if items:
            ins["rules"] = im.rules(items)
            lo, hi = med("inserts.duration_s.p25"), med("inserts.duration_s.p75")
            if lo is not None and hi is not None:
                ins["min_s"], ins["max_s"] = round(max(0.3, lo), 2), round(max(lo + 0.1, hi), 2)
            if isinstance(pl := agg.get("inserts.placement"), str):
                ins["placement"] = pl
            with_fx = sum(1 for i in items if i.get("sfx")) / len(items)
            if with_fx >= SFX_ON_ZOOM and isinstance(fx := agg.get("inserts.sfx.asset"), str):
                ins["sfx"] = fx
        patch["inserts"] = ins
    return patch
