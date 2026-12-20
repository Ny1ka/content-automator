"""Pass 8, music (§7.5): a bed from the user's library, chosen by mood, faded, ducked under the voice.

- Tracks live under `<library>/music/`. A track's moods come from a sidecar `<track>.json`
  (`{"mood": ["chill", "lofi"]}`) or, failing that, from words in its file name ("chill_lofi_01.mp3").
- Wanted moods come from `music.mood_by_type[ctx.kind]` (clip type for shorts, segment activity for
  long-form). Matching tracks are picked deterministically per deliverable; untagged tracks are the
  fallback; with nothing suitable the pass leaves the IR alone.
- The bed covers the whole timeline (looping the track back to back when it's short), with fades, at
  `music.gain_db`, and a `duck` effect on A3 triggered by the voice on A1.
- `music.beat_sync` moves cuts forward onto the nearest beat within `max_shift_frames`, only into
  silence that trim already removed (never into speech), shifting everything after the cut.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from fractions import Fraction
from pathlib import Path

from edit_ir import (
    Clip,
    DuckParams,
    EditIR,
    Effect,
    Fade,
    IdAllocator,
    Item,
    Music,
    Provenance,
    Range,
    rescale,
    seconds_to_frames,
)

from .context import PassContext, with_items

log = logging.getLogger("passes.music")

AUDIO_EXT = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".aif", ".aiff"}


def moods_of(track: Path) -> set[str]:
    side = track.with_suffix(".json")
    if side.exists():
        try:
            m = json.loads(side.read_text()).get("mood", [])
            return {str(x).lower() for x in ([m] if isinstance(m, str) else m)}
        except (OSError, ValueError, AttributeError):
            pass
    return {w for w in re.split(r"[^a-z]+", track.stem.lower()) if len(w) > 2}


def library_tracks(library: Path | None) -> list[Path]:
    root = (library / "music") if library else None
    if root is None or not root.is_dir():
        return []
    return sorted(p for p in root.rglob("*") if p.suffix.lower() in AUDIO_EXT and not p.name.startswith("."))


def pick_track(tracks: list[Path], wanted: list[str], seed: str, known_moods: set[str]) -> Path | None:
    tagged = [t for t in tracks if moods_of(t) & set(wanted)]
    pool = tagged or [t for t in tracks if not moods_of(t) & known_moods]
    if not pool:
        return None
    k = int(hashlib.sha1(seed.encode()).hexdigest(), 16) % len(pool)
    return pool[k]


def beat_sync(ir: EditIR, beats_rec: list[int], max_shift: int, src_fps: Fraction) -> tuple[EditIR, int]:
    """Push each V1 cut forward to a beat (record frames) when the removed gap after it allows."""
    v1 = sorted((i for i in ir.items if isinstance(i, Clip) and i.track == "V1"), key=lambda c: c.record.start)
    items: list[Item] = list(ir.items)
    moved = 0
    offset = 0
    for cur, nxt in zip(v1, v1[1:], strict=False):
        cut = cur.record.end + offset
        gap_src = nxt.source_in - cur.source_out(ir.timeline.fps, src_fps)
        room = min(max_shift, rescale(max(0, gap_src), src_fps, ir.timeline.fps))
        later = [b for b in beats_rec if cut <= b <= cut + room]
        if not later or later[0] == cut:
            continue
        d = later[0] - cut
        out: list[Item] = []
        for it in items:
            r = it.record
            if r.start >= cut:
                out.append(it.model_copy(update={"record": Range(start=r.start + d, duration=r.duration)}))
            elif r.end >= cut and (r.end > cut or isinstance(it, Clip)):
                # clips ending at the cut take the extra frames from the removed gap; items across it stretch
                out.append(it.model_copy(update={"record": Range(start=r.start, duration=r.duration + d)}))
            else:
                out.append(it)
        items = out
        offset += d
        moved += 1
    return with_items(ir, items), moved


def music(ir: EditIR, ctx: PassContext) -> EditIR:
    spec = ctx.style.music
    if not spec.enabled:
        return ir
    tracks = library_tracks(ctx.library)
    known = {m for ms in spec.mood_by_type.values() for m in ms}
    wanted = spec.mood_by_type.get(ctx.kind or "", ["chill"])
    track = pick_track(tracks, wanted, ir.deliverable, known)
    if track is None:
        log.info("no music", extra={"library": str(ctx.library), "wanted": wanted, "tracks": len(tracks)})
        return ir
    from .beats import probe_duration, track_beats

    fps = ir.timeline.fps
    length = seconds_to_frames(probe_duration(track), fps)
    if length <= fps:
        return ir
    moved = 0
    if spec.beat_sync and spec.max_shift_frames > 0:
        total_s = float(Fraction(ir.duration) / fps) + 30
        beats = [seconds_to_frames(b, fps) for b in track_beats(track, max_s=min(total_s, float(length / fps)))]
        if beats:
            period = beats[1] - beats[0] if len(beats) > 1 else length
            # the track loops back to back, so its beat grid repeats every `length` frames
            grid = sorted({b + k * length for k in range(ir.duration // length + 1) for b in beats})
            ir, moved = beat_sync(ir, grid, spec.max_shift_frames, ctx.src_fps)
            log.info("beat sync", extra={"moved": moved, "period": period})
    total = ir.duration
    ids = IdAllocator(i.id for i in ir.items)
    prov = Provenance(
        pass_name="music",
        rule=f"music.mood_by_type[{ctx.kind}]={wanted}",
        style=ctx.style.slug,
        inputs={"track": track.name, "moods": sorted(moods_of(track)), "beat_synced_cuts": moved},
    )
    beds: list[Item] = []
    start = 0
    while start < total:
        dur = min(length, total - start)
        first, last = start == 0, start + dur >= total
        fade = Fade(
            in_frames=seconds_to_frames(spec.fade_in_s, fps) if first else 0,
            out_frames=min(dur, seconds_to_frames(spec.fade_out_s, fps)) if last else 0,
        )
        beds.append(
            Music(
                id=ids.new("music"),
                record=Range(start=start, duration=dur),
                provenance=prov,
                asset=str(track),
                gain_db=spec.gain_db,
                fade=fade,
            )
        )
        start += dur
    duck = Effect(
        id=ids.new("effect"),
        record=Range(start=0, duration=total),
        provenance=prov,
        target="A3",
        params=DuckParams(trigger=["A1"], depth_db=spec.duck_db),
    )
    return with_items(ir, [*ir.items, *beds, duck])
