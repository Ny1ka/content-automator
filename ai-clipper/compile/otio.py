"""OpenTimelineIO export (M7.3, ADR 0037): an edit for free Resolve, Premiere and anything else that reads OTIO.

    compile_otio(ir, out=Path("short.otio"), work_dir=...) -> OtioResult

What it carries:
- **The cut:** V1 (the A-roll), V2 (the facecam), A1 (V1's audio), with source ranges at each source's own
  rate.
- **Inserts:** on V3. Pictures become still clips; videos are referenced directly.
- **Captions:** on V4, as alpha ProRes cards (the same Pillow-drawn cards the Resolve build uses, ADR 0005).
- **Sound:** sound effects on A2, music on A3.
- **Markers:** slots to fill, as markers with their note.
- **An FCP 7 XML twin:** `<name>.xml`, the same timeline for Premiere (ADR 0039). Empty tracks collapse
  there, so captions can sit on a lower track number.
- **Its media:** every file it uses sits in `media/` next to the .otio (symlinks, or copies with
  `media="copy"`), and the references point there. Resolve's importer looks for source clips in the
  .otio's own folder and ignores paths outside it (ADR 0037), so the export is one self-contained folder.

What it can't carry: OTIO has no standard for transforms, colour or volume. Zooms, crops and placement,
colour effects, gains and fades go into each item's `metadata["content_automator"]`, and a short list of
what to redo by hand comes back in `OtioResult.manual` (and the .otio's own metadata). Studio users get
all of it from the Resolve build; this export is the portable cut.
"""

from __future__ import annotations

import contextlib
import importlib
import os
import re
import shutil
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path
from typing import Any, Literal, cast
from urllib.parse import unquote, urlparse

from edit_ir import Caption, Clip, EditIR, Effect, Item, MediaInsert, Music, Placement, Sfx, Zoom
from edit_ir.timebase import rescale
from passes.beats import probe_duration

from .cards import render_card
from .resolve import encode_card, encode_still

CardEncoder = Callable[[Path, int, Fraction, Path], Path]
StillEncoder = Callable[[Path, int, Fraction, Path, int, int], tuple[Path, int, int]]
PictureRenderer = Callable[[EditIR, Path, Path], Path]  # (picture-only IR, out, work_dir) -> the render
STILL_EXT = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".heic", ".bmp", ".tif", ".tiff")
KEY = "content_automator"
# OTIO is C++ bindings without type stubs: typed as Any here, checked by the tests instead.
otio: Any = importlib.import_module("opentimelineio")


@dataclass
class OtioResult:
    out: Path
    tracks: dict[str, int]  # track name -> clips placed
    manual: list[str] = field(default_factory=lambda: list[str]())  # what a person redoes by hand
    seconds: float = 0.0
    baked: bool = False  # the picture (layout, zooms, colour) is one rendered file on V1
    media: list[Path] = field(default_factory=lambda: list[Path]())  # the files in `media/`, as referenced
    xml: Path | None = None  # the same timeline as FCP 7 XML, for Premiere (ADR 0039)


def _rate(fps: Fraction) -> float:
    return float(fps)


def _rt(frames: int, fps: Fraction) -> Any:
    return otio.opentime.RationalTime(frames, _rate(fps))


def _range(start: int, duration: int, fps: Fraction) -> Any:
    return otio.opentime.TimeRange(_rt(start, fps), _rt(duration, fps))


def _ref(path: str | Path, available: Any = None) -> Any:
    p = Path(path).expanduser().resolve()
    return otio.schema.ExternalReference(target_url=p.as_uri(), available_range=available)


def _probed(path: str | Path, fps: Fraction, needs: int) -> Any:
    """The file's own length at `fps`, never shorter than what the clip uses (`needs` frames). FCP XML (the
    Premiere route) writes it on every file; a missing or unreadable file gets just `needs`."""
    frames = needs
    if Path(path).is_file():
        with contextlib.suppress(Exception):
            frames = max(needs, int(probe_duration(Path(path)) * fps))
    return _range(0, frames, fps)


def _meta(item: Item, **extra: Any) -> dict[str, Any]:
    keep = {"id": item.id, "kind": item.kind}
    return {KEY: {**keep, **{k: v for k, v in extra.items() if v not in (None, [], {})}}}


def _tracks(name: str, kind: str, items: Sequence[tuple[int, int, Any]], fps: Fraction) -> list[Any]:
    """Clips placed at their record frames, with gaps between. Items that overlap (two sound effects at
    once are allowed on A2) go on extra lanes, "A2 (2)" and so on, so nothing is dropped."""
    lanes: list[list[tuple[int, int, Any]]] = []
    for it in sorted(items, key=lambda x: x[0]):
        lane = next((ln for ln in lanes if ln[-1][0] + ln[-1][1] <= it[0]), None)
        if lane is None:
            lanes.append([it])
        else:
            lane.append(it)
    out: list[Any] = []
    for k, lane in enumerate(lanes, start=1):
        tr = otio.schema.Track(name=name if k == 1 else f"{name} ({k})", kind=kind)
        at = 0
        for start, dur, clip in lane:
            if start > at:
                tr.append(otio.schema.Gap(source_range=_range(0, start - at, fps)))
            tr.append(clip)
            at = start + dur
        out.append(tr)
    return out


def compile_otio(  # noqa: C901
    ir: EditIR,
    out: Path,
    *,
    work_dir: Path,
    card_encoder: CardEncoder = encode_card,
    still_encoder: StillEncoder = encode_still,
    bake: bool | None = None,
    picture_renderer: PictureRenderer | None = None,
    media: Literal["link", "copy"] = "link",
) -> OtioResult:
    """`bake`: render the picture (V1/V2 layout, zooms, colour) to one file on V1, because OTIO can't carry
    crops or transforms. None (the default) bakes when the edit needs them: any crop, placement, facecam
    or zoom, which every vertical short has. Captions, inserts and all the audio stay separate either way."""
    t0 = time.perf_counter()
    fps, W, H = ir.timeline.fps, ir.timeline.width, ir.timeline.height  # noqa: N806
    assets = work_dir / "otio_assets"
    assets.mkdir(parents=True, exist_ok=True)
    manual: list[str] = []
    zooms = [z for z in ir.items if isinstance(z, Zoom)]

    def zooms_on(c: Clip) -> list[dict[str, Any]]:
        a, b = c.record.start, c.record.end
        return [z.model_dump(mode="json", include={"id", "record", "scale", "style", "keys", "anchor_x", "anchor_y"})
                for z in zooms if z.target == c.track and z.record.start < b and z.record.end > a]  # fmt: skip

    lanes: dict[str, list[tuple[int, int, Any]]] = {k: [] for k in ("V1", "V2", "V3", "V4", "A1", "A2", "A3")}
    clips = [i for i in ir.items if isinstance(i, Clip)]
    if bake is None:
        bake = bool(zooms) or any(c.track == "V2" or c.crop or c.placement != Placement() for c in clips)
    picture_fx = [e for e in ir.items if isinstance(e, Effect) and e.target in ("V1", "V2")]
    if bake:
        picture = _bake_picture(ir, [*clips, *zooms, *picture_fx], assets, picture_renderer)
        meta = {KEY: {"baked": True, "carries": "V1/V2 layout, zooms, colour"}}
        lanes["V1"].append((0, ir.duration, otio.schema.Clip(
            name=f"{ir.timeline.name}_picture", media_reference=_ref(picture, _range(0, ir.duration, fps)),
            source_range=_range(0, ir.duration, fps), metadata=meta)))  # fmt: skip
    for c in clips:
        src = ir.sources[c.source_id]
        n_src = rescale(c.record.duration, fps, src.fps)
        avail = _range(0, src.duration_frames, src.fps)
        srange = _range(c.source_in, n_src, src.fps)
        layout = {"crop": c.crop.model_dump() if c.crop else None, "placement": c.placement.model_dump(),
                  "fit": c.fit, "background": c.background}  # fmt: skip
        if not bake:
            v = otio.schema.Clip(name=c.id, media_reference=_ref(src.path, avail), source_range=srange,
                                 metadata=_meta(c, layout=layout, zooms=zooms_on(c)))  # fmt: skip
            lanes[c.track].append((c.record.start, c.record.duration, v))
        if c.track == "V1" and c.audio and src.has_audio:
            a = otio.schema.Clip(name=f"{c.id}_audio", media_reference=_ref(src.path, avail), source_range=srange,
                                 metadata=_meta(c, gain_db=c.gain_db or None, fade=c.fade.model_dump()))  # fmt: skip
            lanes["A1"].append((c.record.start, c.record.duration, a))
        if not bake and (c.track == "V2" or c.crop or c.placement != Placement()):
            manual.append(f"{c.id}: crop/position ({c.track})")

    for m in (i for i in ir.items if isinstance(i, MediaInsert)):
        meta = _meta(m, query=m.query, line=m.line, credit=m.credit, license=m.license, slot=m.slot or None,
                     placement=m.placement.model_dump(), fit=m.fit)  # fmt: skip
        if m.slot or not m.asset:
            continue  # a slot is a marker below, not a clip
        if Path(m.asset).suffix.lower() in STILL_EXT:
            mov, _, _ = still_encoder(Path(m.asset), m.record.duration, fps,
                                      assets / f"{m.id}_{m.record.duration}f.mov", W, H)  # fmt: skip
            clip = otio.schema.Clip(name=m.id, media_reference=_ref(mov, _range(0, m.record.duration, fps)),
                                    source_range=_range(0, m.record.duration, fps), metadata=meta)  # fmt: skip
        else:
            srange = _range(m.source_in, m.record.duration, fps)
            ref = _ref(m.asset, _probed(m.asset, fps, m.source_in + m.record.duration))
            clip = otio.schema.Clip(name=m.id, media_reference=ref, source_range=srange, metadata=meta)
        lanes["V3"].append((m.record.start, m.record.duration, clip))
        if m.fit != "cover" or m.placement.w < 1 or m.placement.h < 1 or m.crop:
            manual.append(f"{m.id}: size/position on V3")

    for cap in (i for i in ir.items if isinstance(i, Caption)):
        png, _ = render_card(cap, W, assets)
        mov = card_encoder(png, cap.record.duration, fps, assets / f"{png.stem}_{cap.record.duration}f.mov")
        clip = otio.schema.Clip(name=cap.id, media_reference=_ref(mov, _range(0, cap.record.duration, fps)),
                                source_range=_range(0, cap.record.duration, fps),
                                metadata=_meta(cap, text=cap.text, animation=cap.style.animation))  # fmt: skip
        lanes["V4"].append((cap.record.start, cap.record.duration, clip))

    for s in (i for i in ir.items if isinstance(i, Sfx)):
        clip = otio.schema.Clip(name=s.id, media_reference=_ref(s.asset, _probed(s.asset, fps, s.record.duration)),
                                source_range=_range(0, s.record.duration, fps),
                                metadata=_meta(s, gain_db=s.gain_db or None, trigger=s.trigger))  # fmt: skip
        lanes["A2"].append((s.record.start, s.record.duration, clip))
        if s.gain_db:
            manual.append(f"{s.id}: volume {s.gain_db:+.0f} dB")

    for mu in (i for i in ir.items if isinstance(i, Music)):
        ref = _ref(mu.asset, _probed(mu.asset, fps, mu.source_in + mu.record.duration))
        clip = otio.schema.Clip(name=mu.id, media_reference=ref,
                                source_range=_range(mu.source_in, mu.record.duration, fps),
                                metadata=_meta(mu, gain_db=mu.gain_db, fade=mu.fade.model_dump()))  # fmt: skip
        lanes["A3"].append((mu.record.start, mu.record.duration, clip))
        manual.append(f"{mu.id}: music volume {mu.gain_db:+.0f} dB")

    if zooms and not bake:
        manual.append(f"{len(zooms)} zoom{'s' if len(zooms) != 1 else ''} (in each clip's metadata)")
    effects = [e for e in ir.items if isinstance(e, Effect)]
    manual += [f"{e.id}: {e.params.type} on {e.target}" for e in effects if not (bake and e in picture_fx)]

    tl = otio.schema.Timeline(name=ir.timeline.name)
    tl.global_start_time = _rt(0, fps)
    for name in ("V1", "V2", "V3", "V4", "A1", "A2", "A3"):
        kind = otio.schema.TrackKind.Video if name.startswith("V") else otio.schema.TrackKind.Audio
        tl.tracks.extend(_tracks(name, kind, lanes[name], fps))

    v1 = next((t for t in tl.tracks if t.name == "V1"), None)
    for m in (i for i in ir.items if isinstance(i, MediaInsert) and i.slot):
        what = f"Fill this slot: {m.query or 'media'}" + (f" (“{m.line}”)" if m.line else "")
        mk = otio.schema.Marker(name=what, marked_range=_range(m.record.start, m.record.duration, fps),
                                color=otio.schema.MarkerColor.RED, metadata=_meta(m, slot=True))  # fmt: skip
        (v1 or tl.tracks).markers.append(mk)

    tl.metadata[KEY] = {
        "job": ir.job, "deliverable": ir.deliverable, "version": ir.version, "fps": str(fps), "width": W,
        "height": H, "style": ir.style, "baked_picture": bake, "manual": manual,
        "effects": [e.model_dump(mode="json") for e in effects],
    }  # fmt: skip
    out.parent.mkdir(parents=True, exist_ok=True)
    files, missing = _gather_media(tl, out.parent / "media", copy=media == "copy")
    manual += [f"relink {m.name}: the file is missing" for m in missing]
    tl.metadata[KEY]["manual"] = manual
    otio.adapters.write_to_file(tl, str(out))
    xml = out.with_suffix(".xml")
    otio.adapters.write_to_file(tl, str(xml), adapter_name="fcp_xml")  # otio-fcp-adapter
    counts = {cast(str, t.name): sum(isinstance(c, otio.schema.Clip) for c in t) for t in tl.tracks}
    return OtioResult(out, counts, manual, round(time.perf_counter() - t0, 2), baked=bake, media=files, xml=xml)


def _gather_media(tl: Any, folder: Path, *, copy: bool) -> tuple[list[Path], list[Path]]:
    """Put every referenced file in `folder` and point the references at it. Same file, one entry; two
    files with one name get a numbered prefix. A symlink falls back to a copy where links can't be made.
    A missing file keeps its original reference and comes back in the second list, to relink by hand.

    Names are plain ASCII: Resolve 21 can't open a percent-encoded URL with parentheses in it (ADR 0037),
    and a name with nothing to encode reads the same in every editor."""
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.iterdir():
        if old.is_symlink():  # links from an earlier export of this folder; real files are left alone
            old.unlink()
    placed: dict[Path, Path] = {}
    missing: dict[Path, None] = {}
    for clip in tl.find_clips():
        ref = clip.media_reference
        src = Path(unquote(urlparse(str(ref.target_url)).path))
        if not src.is_file():
            missing[src] = None
            continue
        if src not in placed:
            safe = re.sub(r"[^A-Za-z0-9._-]", "_", src.stem) + src.suffix.lower()
            dest = folder / safe
            n = 1
            while dest.name in {d.name for d in placed.values()}:
                dest, n = folder / f"{n}_{safe}", n + 1
            if dest.is_symlink() or dest.exists():
                dest.unlink()
            if copy:
                shutil.copy2(src, dest)
            else:
                try:
                    os.symlink(src, dest)
                except OSError:
                    shutil.copy2(src, dest)
            placed[src] = dest
        ref.target_url = placed[src].absolute().as_uri()
    return list(placed.values()), list(missing)


def _bake_picture(ir: EditIR, items: Sequence[Item], assets: Path, renderer: PictureRenderer | None) -> Path:
    """The picture alone (no captions, inserts or sound) rendered by the FFmpeg compiler, from the same IR."""
    from polish.edit import rebuild

    picture_ir = rebuild(ir, items=list(items))
    out = assets / f"{ir.timeline.name}_picture.mp4"
    if renderer is not None:
        return renderer(picture_ir, out, assets / "picture_work")
    from .ffmpeg import compile_ffmpeg

    return compile_ffmpeg(picture_ir, out, work_dir=assets / "picture_work").out
