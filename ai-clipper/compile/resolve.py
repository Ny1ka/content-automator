"""Resolve compiler (§6.1, §7.7): build a DaVinci Resolve timeline from an Edit IR.

Builds the bins (CA/Source, CA/Inserts, CA/SFX, CA/Music, CA/Captions), imports media, creates
`<deliverable>_v{n}` at the IR's rate and resolution, and places items by the track map. Layers are
native Inspector transforms (crop, zoom, pan, tilt; units measured in ADR 0012). Zooms are Fusion
Transforms on the zoomed piece (the layer is split at zoom bounds). Captions are pre-rendered alpha
ProRes cards on V4 (ADR 0005). Every placed item carries an item marker whose customData is its IR id,
and a `v{n}.map.json` sidecar records the mapping (ADR 0003).

What Resolve can't take from the API yet is reported in `warnings`, never silently dropped.
"""

from __future__ import annotations

import json
import logging
import math
import subprocess
import time
from collections.abc import Callable, Collection, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path
from typing import Any

from edit_ir import (
    BwParams,
    Caption,
    Clip,
    Crop,
    DuckParams,
    EditIR,
    Effect,
    LutParams,
    MediaInsert,
    Music,
    Placement,
    SaturationParams,
    Sfx,
    Zoom,
    rescale,
)
from resolve_api import AppendSpec, Project, ResolveCallFailed, ResolveError, Timeline, TimelineItem

from .cards import pop_filter, render_card

log = logging.getLogger("compile.resolve")

BINS = ("CA/Source", "CA/Inserts", "CA/SFX", "CA/Music", "CA/Captions")
TRACK_NAMES = {
    ("video", 1): "V1 Main",
    ("video", 2): "V2 Layer",
    ("video", 3): "V3 Inserts",
    ("video", 4): "V4 Captions",
    ("video", 5): "V5 Graphics",
    ("audio", 1): "A1 Source",
    ("audio", 2): "A2 SFX",
    ("audio", 3): "A3 Music",
}
BLUR_SIZE = 18.0  # Fusion Blur on the source-resolution fill; visually matches the FFmpeg gblur sigma 40
BLUR_GAIN = 0.85  # ≈ FFmpeg eq=brightness=-0.12 on the fill


class TimelineExists(ResolveError):
    """The target timeline already exists; pass replace=True to rebuild it (never done silently)."""


# ---------------------------------------------------------------------------- geometry (ADR 0012)


def layer_props(
    src_w: int,
    src_h: int,
    W: int,
    H: int,
    crop: Crop | None,
    placement: Placement,
    fit: str,  # noqa: N803
) -> dict[str, float]:
    """Inspector properties that put the `crop` region of a source into the `placement` box.

    Measured on 21.0.3: the clip is first fitted (scale s0 = min(W/src_w, H/src_h), centred). Crop* are in
    fitted pixels and do not recentre. Zoom scales about the frame centre. Pan/Tilt are applied after zoom
    and move the image by Pan*fw/W and Tilt*fh/H timeline pixels (Tilt positive is up).
    """
    s0 = min(W / src_w, H / src_h)
    fw, fh = src_w * s0, src_h * s0
    cx, cy, cw, ch = (crop.x, crop.y, crop.w, crop.h) if crop else (0.0, 0.0, 1.0, 1.0)
    bw, bh = placement.w * W, placement.h * H
    rw, rh = cw * fw, ch * fh
    z = max(bw / rw, bh / rh) if fit == "cover" else min(bw / rw, bh / rh)
    dx, dy = (cx + cw / 2 - 0.5) * fw, (cy + ch / 2 - 0.5) * fh
    bx, by = (placement.x + placement.w / 2) * W, (placement.y + placement.h / 2) * H
    sx, sy = bx - W / 2 - z * dx, by - H / 2 - z * dy  # timeline px, y down

    def to_fitted_x(x: float) -> float:
        return (x - W / 2 - sx) / z + fw / 2

    def to_fitted_y(y: float) -> float:
        return (y - H / 2 - sy) / z + fh / 2

    left = max(cx * fw, to_fitted_x(placement.x * W), 0.0)
    right = max((1 - cx - cw) * fw, fw - to_fitted_x((placement.x + placement.w) * W), 0.0)
    top = max(cy * fh, to_fitted_y(placement.y * H), 0.0)
    bottom = max((1 - cy - ch) * fh, fh - to_fitted_y((placement.y + placement.h) * H), 0.0)
    props = {
        "ZoomX": round(z, 5),
        "ZoomY": round(z, 5),
        "Pan": round(sx * W / fw, 3),
        "Tilt": round(-sy * H / fh, 3),
        "CropLeft": round(left, 3),
        "CropRight": round(right, 3),
        "CropTop": round(top, 3),
        "CropBottom": round(bottom, 3),
    }
    return props


def caption_tilt(position_y: float, band_h: int, H: int) -> float:  # noqa: N803
    """Tilt for a W x band_h card so its centre sits where the FFmpeg compiler puts it."""
    top = max(2, int(round((position_y * H - band_h / 2) / 2)) * 2)
    centre = top + band_h / 2
    return round(-(centre - H / 2) * H / band_h, 3)


def zoom_scale_at(z: Zoom, frame: int) -> float:
    """Scale at a record frame (absolute), matching `compile.ffmpeg.zoom_expr`; 1.0 outside the zoom."""
    return z.scale_at(frame - z.record.start)


def zoom_keys(z: Zoom, start: int, end: int, ratio: Fraction, step: int = 2) -> list[tuple[int, float]]:
    """Fusion keys (comp frame, scale) for the piece [start, end) of zoom `z`. `ratio` = src fps / tl fps."""
    frames = sorted({start, end - 1, *range(start, end, step)})
    keys = [(round((f - start) * ratio), round(zoom_scale_at(z, f), 5)) for f in frames]
    out: list[tuple[int, float]] = []
    for k in keys:  # drop interior points of constant runs
        if len(out) >= 2 and out[-1][1] == k[1] and out[-2][1] == k[1]:
            out[-1] = k
        else:
            out.append(k)
    return out


# ---------------------------------------------------------------------------- caption cards


def encode_card(png: Path, frames: int, fps: Fraction, out: Path) -> Path:
    """A still PNG as an alpha ProRes 4444 clip of exactly `frames` frames at `fps` (ADR 0005)."""
    if out.exists():
        return out
    tmp = out.with_suffix(".tmp.mov")
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-loop", "1", "-framerate", f"{fps.numerator}/{fps.denominator}",
         "-i", str(png), "-frames:v", str(frames), "-c:v", "prores_ks", "-profile:v", "4444",
         "-pix_fmt", "yuva444p10le", "-alpha_bits", "8", str(tmp)],
        check=True, capture_output=True,
    )  # fmt: skip
    tmp.replace(out)
    return out


def encode_pop_card(png: Path, frames: int, fps: Fraction, out: Path) -> Path:
    """Like `encode_card`, with the pop-in baked into the clip's first frames (cards.pop_filter)."""
    if out.exists():
        return out
    from PIL import Image

    with Image.open(png) as im:
        w, h = im.size
    tmp = out.with_suffix(".tmp.mov")
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-loop", "1", "-framerate", f"{fps.numerator}/{fps.denominator}",
         "-i", str(png), "-vf", pop_filter(w, h), "-frames:v", str(frames), "-c:v", "prores_ks",
         "-profile:v", "4444", "-pix_fmt", "yuva444p10le", "-alpha_bits", "8", str(tmp)],
        check=True, capture_output=True,
    )  # fmt: skip
    tmp.replace(out)
    return out


CardEncoder = Callable[[Path, int, Fraction, Path], Path]


# ---------------------------------------------------------------------------- build


@dataclass
class MapEntry:
    ir_id: str
    role: str  # main | piece | fill | caption | sfx
    track: str
    record: tuple[int, int]
    source: str | None = None
    source_range: tuple[int, int] | None = None

    def to_json(self) -> dict[str, Any]:
        return {
            "ir_id": self.ir_id,
            "role": self.role,
            "track": self.track,
            "record": list(self.record),
            "source": self.source,
            "source_range": list(self.source_range) if self.source_range else None,
        }


@dataclass
class ResolveBuildResult:
    timeline: str
    items: int
    seconds: float
    warnings: list[str] = field(default_factory=lambda: list[str]())
    map: list[MapEntry] = field(default_factory=lambda: list[MapEntry]())
    map_path: Path | None = None
    render: Path | None = None
    render_s: float | None = None

    def to_json(self) -> dict[str, Any]:
        return {
            "timeline": self.timeline,
            "items": self.items,
            "build_s": round(self.seconds, 2),
            "warnings": self.warnings,
            "map": str(self.map_path) if self.map_path else None,
            "render": str(self.render) if self.render else None,
            "render_s": self.render_s,
        }


@dataclass
class _Piece:
    clip: Clip
    start: int  # record, absolute
    end: int
    zoom: Zoom | None


def _pieces(clip: Clip, zooms: Sequence[Zoom], edges: Sequence[int] = ()) -> list[_Piece]:
    """Split a clip's record range at the bounds of the zooms that target its track, and at `edges`
    (where a range effect starts or ends, so it can be graded on just those items)."""
    a, b = clip.record.start, clip.record.end
    mine = [z for z in zooms if z.target == clip.track and z.record.start < b and a < z.record.end]
    bounds = [x for z in mine for x in (z.record.start, z.record.end)] + list(edges)
    cuts = sorted({a, b, *(max(a, min(b, x)) for x in bounds)})
    out: list[_Piece] = []
    for s, e in zip(cuts, cuts[1:], strict=False):
        if e <= s:
            continue
        z = next((z for z in mine if z.record.start <= s and e <= z.record.end), None)
        out.append(_Piece(clip, s, e, z))
    return out


def compile_resolve(
    ir: EditIR,
    project: Project,
    *,
    work_dir: Path,
    replace: bool = False,
    map_path: Path | None = None,
    render_to: Path | None = None,
    encoder: CardEncoder = encode_card,
    progress: Callable[[str, float], None] | None = None,
    into: Timeline | None = None,
    only: Collection[str] | None = None,
) -> ResolveBuildResult:
    """Compile `ir` to a new timeline named `ir.timeline.name`.

    Patch mode (polish, ADR 0033): with `into`, place items on that existing timeline instead (a
    duplicate of the previous version), and with `only`, place just the items with those ids. Effects
    then grade only the pieces placed here, and the map lists only those entries.
    """
    t0 = time.perf_counter()

    def keep(item: Any) -> bool:
        return only is None or item.id in only

    tl_spec = ir.timeline
    fps, W, H = tl_spec.fps, tl_spec.width, tl_spec.height  # noqa: N806
    warnings: list[str] = []
    report = progress or _no_progress
    pool = project.media_pool

    existing = project.timeline(tl_spec.name) if into is None else None
    if existing is not None:
        if not replace:
            raise TimelineExists(f"timeline {tl_spec.name!r} already exists in {project.name!r}")
        pool.delete_timelines([existing])

    report("bins", 0.02)
    bins = {b.split("/")[-1]: pool.folder(b) for b in BINS}

    # media ---------------------------------------------------------------------------------------
    report("import", 0.05)
    src_ids = list(ir.sources)
    src_media = dict(
        zip(src_ids, pool.import_media([ir.sources[i].path for i in src_ids], bins["Source"]), strict=True)
    )
    sfx_items = sorted((i for i in ir.items if isinstance(i, Sfx) and keep(i)), key=lambda i: i.record.start)
    sfx_paths = sorted({s.asset for s in sfx_items})
    sfx_media = dict(zip(sfx_paths, pool.import_media(sfx_paths, bins["SFX"]), strict=True)) if sfx_paths else {}
    beds = sorted((i for i in ir.items if isinstance(i, Music) and keep(i)), key=lambda i: i.record.start)
    bed_paths = sorted({m.asset for m in beds})
    bed_media = dict(zip(bed_paths, pool.import_media(bed_paths, bins["Music"]), strict=True)) if bed_paths else {}

    caps = sorted((i for i in ir.items if isinstance(i, Caption) and keep(i)), key=lambda c: c.record.start)
    cards_dir = work_dir / "cards"
    cards_dir.mkdir(parents=True, exist_ok=True)
    report("captions", 0.1)

    def make_card(cap: Caption) -> tuple[Path, int]:
        png, band_h = render_card(cap, W, cards_dir)
        n = cap.record.duration
        pop = cap.style.animation == "pop"
        mov = cards_dir / f"{png.stem}_{n}f_{fps.numerator}_{fps.denominator}{'_pop' if pop else ''}.mov"
        enc = encode_pop_card if pop and encoder is encode_card else encoder
        return enc(png, n, fps, mov), band_h

    with ThreadPoolExecutor(max_workers=6) as ex:
        cards = list(ex.map(make_card, caps))
    card_media = pool.import_media([p for p, _ in cards], bins["Captions"]) if cards else []

    # timeline ------------------------------------------------------------------------------------
    report("timeline", 0.3)
    if into is not None:
        tl = into
    else:
        tl = pool.create_timeline(tl_spec.name, fps=fps, width=W, height=H)
        tl.ensure_tracks("video", 5)
        tl.ensure_tracks("audio", 3)
        for (kind, idx), name in TRACK_NAMES.items():
            try:
                tl.set_track_name(kind, idx, name)  # type: ignore[arg-type]
            except ResolveCallFailed:
                warnings.append(f"could not name track {kind} {idx}")

    zooms = [i for i in ir.items if isinstance(i, Zoom)]
    fx_edges = sorted(
        {
            x
            for e in ir.items
            if isinstance(e, Effect) and e.target in ("V1", "V2")
            for x in (e.record.start, e.record.end)
        }
    )
    all_clips = sorted((i for i in ir.items if isinstance(i, Clip)), key=lambda c: (c.track, c.record.start))
    clips = [c for c in all_clips if keep(c)]
    entries: list[MapEntry] = []
    count = 0

    # clips: one batch per video track --------------------------------------------------------------
    plan: dict[int, list[tuple[AppendSpec, dict[str, Any]]]] = {1: [], 2: []}
    for clip in clips:
        src = ir.sources[clip.source_id]
        media = src_media[clip.source_id]
        ratio = Fraction(src.fps) / Fraction(fps)
        contain_blur = clip.fit == "contain" and clip.background == "blur"
        if contain_blur and clip.track == "V1" and _v2_busy(all_clips, clip):
            warnings.append(f"{clip.id}: blurred fill skipped (V2 is busy over this range)")
            contain_blur = False
        main_track = 2 if (contain_blur and clip.track == "V1") else int(clip.track[1])
        props = layer_props(src.width, src.height, W, H, clip.crop, clip.placement, clip.fit)
        for n, piece in enumerate(_pieces(clip, zooms, fx_edges)):
            s_in = clip.source_in + rescale(piece.start - clip.record.start, fps, src.fps)
            s_out = s_in + rescale(piece.end - piece.start, fps, src.fps)
            rec = (piece.start, piece.end)
            role = "main" if n == 0 else "piece"
            if contain_blur:
                fill = layer_props(src.width, src.height, W, H, None, Placement(), "cover")
                plan[1].append(
                    (
                        AppendSpec(media, s_in, s_out, 1, piece.start, "both" if clip.audio else "video"),
                        {"ir": clip.id, "role": "fill", "props": fill, "blur": True, "rec": rec},
                    )
                )
            media_type = "video" if (contain_blur or not clip.audio or clip.track != "V1") else "both"
            plan[main_track].append(
                (
                    AppendSpec(media, s_in, s_out, main_track, piece.start, media_type),
                    {
                        "ir": clip.id,
                        "role": role,
                        "props": props,
                        "zoom": piece.zoom,
                        "ratio": ratio,
                        "rec": rec,
                        "src": (s_in, s_out),
                        "path": src.path,
                        "anchor": _anchor_in_source(piece.zoom, clip.crop) if piece.zoom else None,
                    },
                )
            )
        if clip.gain_db:
            warnings.append(f"{clip.id}: gain_db {clip.gain_db} not applied (no audio level API)")
        if clip.fade.in_frames or clip.fade.out_frames:
            warnings.append(f"{clip.id}: fades not applied (no API for clip fades)")

    for track in (1, 2):
        if not plan[track]:
            continue
        report(f"V{track}", 0.4 + 0.15 * track)
        specs = sorted(plan[track], key=lambda x: x[0].record)
        placed = pool.append(tl, [s for s, _ in specs])
        for (spec, meta), item in zip(specs, placed, strict=True):
            count += 1
            _check_span(item, meta["rec"], meta["ir"], warnings)
            item.set_props(meta["props"])
            if meta.get("blur"):
                item.add_fusion_blur(BLUR_SIZE, BLUR_GAIN)
            z: Zoom | None = meta.get("zoom")
            if z is not None:
                a, b = meta["rec"]
                item.add_fusion_zoom(zoom_keys(z, a, b, meta["ratio"]), pivot=meta["anchor"])
            _mark(item, meta["ir"] if z is None else f"{meta['ir']}|{z.id}", warnings)
            entries.append(
                MapEntry(meta["ir"], meta["role"], f"V{spec.track}", meta["rec"], meta.get("path"), meta.get("src"))
            )
            if z is not None:
                entries.append(MapEntry(z.id, "zoom", f"V{spec.track}", meta["rec"]))

    # captions on V4 -----------------------------------------------------------------------------
    if caps:
        report("V4 captions", 0.75)
        specs = [
            AppendSpec(m, 0, c.record.duration, 4, c.record.start, "video")
            for m, c in zip(card_media, caps, strict=True)
        ]
        placed = pool.append(tl, specs)
        for cap, (_, band_h), item in zip(caps, cards, placed, strict=True):
            count += 1
            _check_span(item, (cap.record.start, cap.record.end), cap.id, warnings)
            item.set_props({"Tilt": caption_tilt(cap.style.position_y, band_h, H)})
            _mark(item, cap.id, warnings)
            entries.append(MapEntry(cap.id, "caption", "V4", (cap.record.start, cap.record.end)))

    # sfx on A2 ----------------------------------------------------------------------------------
    if sfx_items:
        report("A2 sfx", 0.85)
        placed = pool.append(
            tl, [AppendSpec(sfx_media[s.asset], None, None, 2, s.record.start, "audio") for s in sfx_items]
        )
        for s, item in zip(sfx_items, placed, strict=True):
            count += 1
            entries.append(MapEntry(s.id, "sfx", "A2", (item.start, item.end), s.asset))
            if s.gain_db:
                warnings.append(f"{s.id}: gain_db {s.gain_db} not applied (no audio level API)")

    # music on A3 --------------------------------------------------------------------------------
    if beds:
        report("A3 music", 0.88)
        bed_specs: list[AppendSpec] = []
        for m in beds:
            media = bed_media[m.asset]
            mfps = Fraction(media.fps).limit_denominator(1001) if media.fps else fps
            a = rescale(m.source_in, fps, mfps)
            # never past the record end (that would lengthen the timeline); at most a source frame short,
            # under the fade-out
            b = math.floor(Fraction(m.source_in + m.record.duration) * mfps / fps)
            b = max(a + 1, min(b, media.frames) if media.frames > 0 else b)
            bed_specs.append(AppendSpec(media, a, b, 3, m.record.start, "audio"))
        placed = pool.append(tl, bed_specs)
        for m, item in zip(beds, placed, strict=True):
            count += 1
            entries.append(MapEntry(m.id, "music", "A3", (item.start, item.end), m.asset))
        warnings.append(
            f"music: gain {beds[0].gain_db} dB and fades not applied (no audio level API); lower A3 in the mixer"
        )

    # inserts on V3 -------------------------------------------------------------------------------
    ins = sorted((i for i in ir.items if isinstance(i, MediaInsert) and keep(i)), key=lambda i: i.record.start)
    if ins:
        report("V3 inserts", 0.9)
        count += _place_inserts(pool, tl, ins, bins["Inserts"], work_dir / "inserts", fps, W, H, entries, warnings)

    # effects ------------------------------------------------------------------------------------
    video_items = [i for t in (1, 2) for i in tl.items("video", t)]
    if into is not None:  # patch: grade only the pieces placed now
        mine_ids = {m.ir_id for m in entries}
        video_items = [i for i in video_items if any(cd.split("|")[0] in mine_ids for cd in i.custom_data())]
    for e in (i for i in ir.items if isinstance(i, Effect)):
        p = e.params
        mine = [it for it in video_items if e.record.start <= it.start and it.end <= e.record.end]
        try:
            if isinstance(p, SaturationParams):
                for it in mine:
                    it.set_cdl(saturation=p.amount)
            elif isinstance(p, BwParams):
                for it in mine:
                    it.set_cdl(saturation=1.0 - p.strength)
            elif isinstance(p, LutParams):
                for it in mine:
                    it.set_lut(p.path)
            elif isinstance(p, DuckParams):
                warnings.append(f"{e.id}: ducking isn't scriptable in Resolve; use Fairlight's sidechain on A3")
            else:
                warnings.append(f"{e.id}: effect {p.type} not compiled to Resolve yet")
        except ResolveCallFailed as err:
            warnings.append(f"{e.id}: {err}")
    for other in (i for i in ir.items if i.kind == "graphic" and keep(i)):
        warnings.append(f"{other.id}: {other.kind} items are not compiled to Resolve yet")
    warnings.append(f"loudness: not normalized to {ir.loudness_lufs} LUFS in Resolve (FFmpeg render does it)")

    if map_path is not None:
        map_path.parent.mkdir(parents=True, exist_ok=True)
        map_path.write_text(
            json.dumps(
                {"timeline": tl_spec.name, "ir_version": ir.version, "items": [m.to_json() for m in entries]}, indent=1
            )
        )
    result = ResolveBuildResult(tl_spec.name, count, time.perf_counter() - t0, warnings, entries, map_path)

    if render_to is not None:
        report("render", 0.9)
        t1 = time.perf_counter()
        result.render = render_timeline(project, tl, render_to, fps=fps, width=W, height=H)
        result.render_s = round(time.perf_counter() - t1, 2)
    report("done", 1.0)
    log.info("resolve build", extra=result.to_json())
    return result


STILL_EXT = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".heic")


def encode_still(path: Path, frames: int, fps: Fraction, out: Path, max_w: int, max_h: int) -> tuple[Path, int, int]:
    """A picture as a ProRes 4444 clip of exactly `frames` frames, no bigger than twice the timeline (a
    40-megapixel photo would make a huge file). Returns (clip, width, height)."""
    from PIL import Image

    with Image.open(path) as im:
        w, h = im.size
    s = min(1.0, 2 * max_w / w, 2 * max_h / h)
    w2, h2 = max(2, int(w * s) // 2 * 2), max(2, int(h * s) // 2 * 2)
    if not out.exists():
        tmp = out.with_suffix(".tmp.mov")
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-loop", "1", "-framerate", f"{fps.numerator}/{fps.denominator}",
             "-i", str(path), "-frames:v", str(frames), "-vf", f"scale={w2}:{h2}", "-c:v", "prores_ks",
             "-profile:v", "4444", "-pix_fmt", "yuva444p10le", "-alpha_bits", "8", str(tmp)],
            check=True, capture_output=True,
        )  # fmt: skip
        tmp.replace(out)
    return out, w2, h2


def _media_size(path: str) -> tuple[int, int]:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0",
         path], capture_output=True, text=True, check=False,
    ).stdout.strip()  # fmt: skip
    try:
        w, h = (int(x) for x in out.split(",")[:2])
        return w, h
    except ValueError:
        return 0, 0


def _place_inserts(
    pool: Any,
    tl: Timeline,
    ins: list[MediaInsert],
    bin_: Any,
    work: Path,
    fps: Fraction,
    W: int,  # noqa: N803
    H: int,  # noqa: N803
    entries: list[MapEntry],
    warnings: list[str],
) -> int:
    """Inserts on V3 with their placement, a marker on each with its source and credit. An open slot
    with no asset gets a disabled placeholder (it never renders) and a red timeline marker saying what to
    fill it with. If Resolve won't disable it, the placeholder is removed and only the marker stays."""
    from media.generate import slot_placeholder

    work.mkdir(parents=True, exist_ok=True)
    plan: list[tuple[MediaInsert, Path, int, int, bool]] = []  # (insert, clip file, w, h, placeholder)
    for m in ins:
        n = m.record.duration
        if not m.asset:
            png = slot_placeholder(m.query or "media", m.line or "", W, H, work)
            mov, w, h = encode_still(png, n, fps, work / f"{png.stem}_{n}f.mov", W, H)
            plan.append((m, mov, w, h, True))
        elif m.asset.lower().endswith(STILL_EXT):
            src = Path(m.asset)
            mov, w, h = encode_still(src, n, fps, work / f"{m.id}_{src.stem[:40]}_{n}f.mov", W, H)
            plan.append((m, mov, w, h, False))
        else:
            w, h = _media_size(m.asset)
            plan.append((m, Path(m.asset), w, h, False))
    media = pool.import_media([str(p) for _, p, _, _, _ in plan], bin_)
    specs: list[AppendSpec] = []
    for (m, path, _, _, _), mi in zip(plan, media, strict=True):
        if path.suffix == ".mov" and path.parent == work:
            specs.append(AppendSpec(mi, 0, m.record.duration, 3, m.record.start, "video"))
        else:
            mfps = Fraction(mi.fps).limit_denominator(1001) if mi.fps else fps
            a = rescale(m.source_in, fps, mfps)
            b = a + max(1, rescale(m.record.duration, fps, mfps))
            if mi.frames > 0 and b > mi.frames:
                warnings.append(f"{m.id}: the clip is shorter than the insert; it ends early")
                b = mi.frames
            specs.append(AppendSpec(mi, a, b, 3, m.record.start, "video"))
    placed = pool.append(tl, specs)
    n_placed = 0
    for (m, path, w, h, placeholder), item in zip(plan, placed, strict=True):
        n_placed += 1
        rec = (m.record.start, m.record.end)
        _check_span(item, rec, m.id, warnings)
        if w and h:
            try:
                item.set_props(layer_props(w, h, W, H, m.crop, m.placement, m.fit))
            except ResolveCallFailed as err:
                warnings.append(f"{m.id}: placement not set ({err})")
        if m.fit == "contain" and m.background == "blur":
            warnings.append(f"{m.id}: shown contained without the blurred fill the FFmpeg render adds")
        note = " · ".join(x for x in (m.credit, m.license, m.line and f"“{m.line[:80]}”") if x)
        try:
            item.add_marker(0, custom_data=m.id, note=note[:250])
        except ResolveCallFailed:
            warnings.append(f"{m.id}: item marker not written")
        if m.slot:
            what = f"Fill this slot: {m.query or 'media'}" + (f" (“{(m.line or '')[:60]}”)" if m.line else "")
            try:
                tl.add_marker(m.record.start, color="Red", name="Slot to fill", note=what, duration=m.record.duration,
                              custom_data=f"slot|{m.id}")  # fmt: skip
            except ResolveCallFailed:
                warnings.append(f"{m.id}: slot marker not written")
        if placeholder:
            try:
                item.set_enabled(False)
            except ResolveCallFailed:
                tl.delete_items([item])
                warnings.append(f"{m.id}: couldn't disable the slot placeholder, so it was removed (marker kept)")
                continue
        role = "slot" if placeholder else "insert"
        entries.append(MapEntry(m.id, role, "V3", (item.start, item.end), m.asset or str(path)))
    return n_placed


def render_timeline(project: Project, tl: Timeline, out: Path, *, fps: Fraction, width: int, height: int) -> Path:
    """Render with Resolve to `out` (mp4/H.264), at the timeline's own size and rate."""
    job = project.queue_render(
        tl,
        out.parent,
        out.stem,
        settings={
            "ExportVideo": True,
            "ExportAudio": True,
            "FormatWidth": width,
            "FormatHeight": height,
            "FrameRate": float(fps),
        },
    )
    try:
        project.render(job)
    finally:
        project.delete_render_job(job)
    got = sorted(out.parent.glob(out.stem + ".*"))
    if not got:
        raise ResolveCallFailed("render", (str(out),), "no output file")
    return got[0]


def _no_progress(_stage: str, _frac: float) -> None:
    return None


def _anchor_in_source(z: Zoom, crop: Crop | None) -> tuple[float, float]:
    """The zoom anchor (normalized to the visible layer) in normalized source coordinates."""
    cx, cy, cw, ch = (crop.x, crop.y, crop.w, crop.h) if crop else (0.0, 0.0, 1.0, 1.0)
    return cx + z.anchor_x * cw, cy + z.anchor_y * ch


def _v2_busy(clips: Sequence[Clip], clip: Clip) -> bool:
    return any(c.track == "V2" and c.record.start < clip.record.end and clip.record.start < c.record.end for c in clips)


def _check_span(item: TimelineItem, rec: tuple[int, int], ir_id: str, warnings: list[str]) -> None:
    got = (item.start, item.end)
    if got != rec:
        warnings.append(f"{ir_id}: placed at {got}, IR says {rec} (frame-rate conform)")


def _mark(item: TimelineItem, custom: str, warnings: list[str]) -> None:
    try:
        item.add_marker(0, custom_data=custom)
    except ResolveCallFailed:
        warnings.append(f"{custom}: item marker not written")


__all__ = [
    "MapEntry",
    "ResolveBuildResult",
    "TimelineExists",
    "caption_tilt",
    "compile_resolve",
    "encode_card",
    "encode_pop_card",
    "layer_props",
    "render_timeline",
    "zoom_keys",
    "zoom_scale_at",
]
