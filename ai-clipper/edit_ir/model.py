"""Edit IR v1: the single source of truth for a generated edit (master prompt §6).

Resolve timelines and FFmpeg renders are compiled from this. Conventions:
- Record positions (`record`) are integer frames at `timeline.fps`, from 0.
- Source positions (`source_in`) are integer frames at that source's fps.
- Every item has a stable, prefixed id and a `provenance` saying which pass
  (and which style rule, from which inputs) created it.
- One item per caption card / SFX hit / insert / zoom, never one giant overlay.
"""

from __future__ import annotations

from collections import Counter
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .timebase import Fps, Span

SCHEMA_VERSION = "1.1"  # 1.1 (Phase 5): optional insert fields (role, confidence, licence, slot)

TrackId = Literal["V1", "V2", "V3", "V4", "V5", "A1", "A2", "A3"]

# Tracks where two items may never overlap in time. A2 (SFX) may stack hits.
SINGLE_ITEM_TRACKS: frozenset[str] = frozenset({"V1", "V2", "V3", "V4", "V5", "A3"})


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Provenance(_Model):
    pass_name: str
    rule: str | None = None
    style: str | None = None
    inputs: dict[str, Any] = Field(default_factory=dict)
    windows: list[str] = Field(default_factory=list)


class Range(_Model):
    """Record range on the timeline: [start, start + duration) in timeline frames."""

    start: int = Field(ge=0)
    duration: int = Field(gt=0)

    @property
    def end(self) -> int:
        return self.start + self.duration

    @property
    def span(self) -> Span:
        return Span(self.start, self.end)


class Crop(_Model):
    """Normalized source crop rectangle (0-1), applied before scaling into the frame."""

    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    w: float = Field(gt=0, le=1)
    h: float = Field(gt=0, le=1)

    @model_validator(mode="after")
    def _inside(self) -> Crop:
        if self.x + self.w > 1 + 1e-9 or self.y + self.h > 1 + 1e-9:
            raise ValueError("crop rectangle extends outside the source frame")
        return self


class Placement(_Model):
    """Where a cropped source lands in the output frame, normalized (0-1)."""

    x: float = 0.0
    y: float = 0.0
    w: float = Field(default=1.0, gt=0)
    h: float = Field(default=1.0, gt=0)


class Fade(_Model):
    in_frames: int = Field(default=0, ge=0)
    out_frames: int = Field(default=0, ge=0)


class _Item(_Model):
    id: str
    record: Range
    provenance: Provenance


class Clip(_Item):
    """A source segment: A-roll on V1, facecam/PiP on V2."""

    kind: Literal["clip"] = "clip"
    track: Literal["V1", "V2"] = "V1"
    source_id: str
    source_in: int = Field(ge=0)
    crop: Crop | None = None
    placement: Placement = Placement()
    # cover: fill the placement box (crop is pre-shaped to its aspect); contain: fit inside it,
    # letterboxed, with `background` filling the rest of the box.
    fit: Literal["cover", "contain"] = "cover"
    background: Literal["none", "blur"] = "none"
    audio: bool = True
    gain_db: float = 0.0
    fade: Fade = Fade()

    def source_out(self, timeline_fps: Any, source_fps: Any) -> int:
        from .timebase import rescale

        return self.source_in + rescale(self.record.duration, timeline_fps, source_fps)


Easing = Literal["linear", "ease_in", "ease_out", "ease_in_out"]


def _smooth(u: float) -> float:
    u = min(1.0, max(0.0, u))
    return u * u * (3 - 2 * u)


class ZoomKey(_Model):
    frame: int = Field(ge=0)  # offset from the zoom's record.start
    scale: float = Field(ge=1.0, le=4.0)
    x: float = Field(default=0.5, ge=0, le=1)  # normalized focus point
    y: float = Field(default=0.5, ge=0, le=1)


class Zoom(_Item):
    """Emphasis zoom over a record range of a video track (not an item on a track)."""

    kind: Literal["zoom"] = "zoom"
    target: Literal["V1", "V2"] = "V1"
    style: Literal["punch", "smooth"] = "smooth"
    scale: float = Field(gt=1.0, le=4.0)
    in_frames: int = Field(default=0, ge=0)
    out_frames: int = Field(default=0, ge=0)
    easing: Easing = "ease_in_out"
    anchor_x: float = Field(default=0.5, ge=0, le=1)
    anchor_y: float = Field(default=0.5, ge=0, le=1)
    # Optional explicit zoom/pan path. When set it overrides scale/ramps/anchor:
    # compilers interpolate between keys with `easing`.
    keys: list[ZoomKey] = Field(default_factory=lambda: list[ZoomKey]())

    @model_validator(mode="after")
    def _ramps_fit(self) -> Zoom:
        if self.in_frames + self.out_frames > self.record.duration:
            raise ValueError(f"{self.id}: in+out ramps exceed the zoom duration")
        if self.style == "punch" and (self.in_frames or self.out_frames):
            raise ValueError(f"{self.id}: punch zooms have no ramps")
        frames = [k.frame for k in self.keys]
        if frames != sorted(set(frames)) or (frames and frames[-1] > self.record.duration):
            raise ValueError(f"{self.id}: zoom keys must be increasing and inside the range")
        return self

    def scale_at(self, offset: int) -> float:
        """Scale at `offset` frames from record.start (1.0 outside the zoom). Keys interpolate linearly;
        ramps use smoothstep. Both compilers draw exactly this curve."""
        if offset < 0 or offset > self.record.duration:
            return 1.0
        if self.keys:
            ks = self.keys
            if offset <= ks[0].frame:
                return ks[0].scale
            for a, b in zip(ks, ks[1:], strict=False):
                if offset <= b.frame:
                    return a.scale + (b.scale - a.scale) * (offset - a.frame) / max(1, b.frame - a.frame)
            return ks[-1].scale
        if self.style == "punch" or (self.in_frames == 0 and self.out_frames == 0):
            return self.scale
        d, i, o = self.record.duration, max(1, self.in_frames), max(1, self.out_frames)
        k = self.scale - 1
        if offset < i:
            return 1 + k * _smooth(offset / i)
        if offset > d - o:
            return 1 + k * _smooth((d - offset) / o)
        return self.scale

    def keyframes(self) -> list[ZoomKey]:
        """The zoom as explicit keys (offsets from record.start), whichever way it was written."""
        if self.keys:
            return list(self.keys)
        d, ax, ay = self.record.duration, self.anchor_x, self.anchor_y
        if self.style == "punch":
            return [ZoomKey(frame=0, scale=self.scale, x=ax, y=ay), ZoomKey(frame=d, scale=self.scale, x=ax, y=ay)]
        pts = [(0, 1.0), (self.in_frames, self.scale), (d - self.out_frames, self.scale), (d, 1.0)]
        out: list[ZoomKey] = []
        for f, sc in pts:
            if out and out[-1].frame == f:
                out[-1] = ZoomKey(frame=f, scale=sc, x=ax, y=ay)
            else:
                out.append(ZoomKey(frame=f, scale=sc, x=ax, y=ay))
        return out


class CaptionWord(_Model):
    text: str
    start: int  # record frame
    end: int  # record frame, exclusive
    emphasis: bool = False


class CaptionStyle(_Model):
    font: str
    size_px: int = Field(gt=0)
    fill: str = "#FFFFFF"
    emphasis_fill: str = "#FFD400"
    stroke_px: int = Field(default=8, ge=0)
    stroke_color: str = "#000000"
    position_y: float = Field(default=0.7, ge=0, le=1)  # card centre, fraction of frame height
    uppercase: bool = False
    animation: Literal["none", "pop"] = "pop"


class Caption(_Item):
    """One caption card on V4."""

    kind: Literal["caption"] = "caption"
    track: Literal["V4"] = "V4"
    text: str
    words: list[CaptionWord]
    style: CaptionStyle

    @model_validator(mode="after")
    def _words_inside(self) -> Caption:
        for w in self.words:
            if not (self.record.start <= w.start < w.end <= self.record.end):
                raise ValueError(f"{self.id}: word {w.text!r} [{w.start},{w.end}) outside the card")
        return self


class Sfx(_Item):
    kind: Literal["sfx"] = "sfx"
    track: Literal["A2"] = "A2"
    asset: str
    gain_db: float = 0.0
    trigger: str | None = None  # id of the item that caused it (zoom_…, media_…, clip_…)


InsertRole = Literal["referential", "illustrative", "reaction", "callback"]


class MediaInsert(_Item):
    """External media over the footage on V3 (pass 6, external-media plan §3).

    A **slot** (`slot=True`) is an essential insert the planner couldn't fill with confidence (§3.6). With
    an `asset` (a self-made text card) that card renders; with no asset nothing renders, and Resolve shows
    a disabled placeholder and a marker to fill it by hand.
    """

    kind: Literal["media"] = "media"
    track: Literal["V3"] = "V3"
    asset: str = ""
    source_in: int = Field(default=0, ge=0)  # timeline frames into a video asset
    crop: Crop | None = None  # the part of the asset to show (a VOD replay shows only the gameplay)
    placement: Placement = Placement()
    fit: Literal["cover", "contain"] = "cover"
    # contain only: what fills the rest of the box. blur: a blurred, darkened copy; none: the footage
    # shows through (cards and stickers with their own transparency).
    background: Literal["blur", "none"] = "blur"
    query: str | None = None
    alternates: list[str] = Field(default_factory=list)
    role: InsertRole | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    source: str | None = None  # library | commons | pexels | link | generated | vod | chat
    license: str | None = None
    credit: str | None = None
    line: str | None = None  # what was said that called for it
    slot: bool = False

    @model_validator(mode="after")
    def _asset_or_slot(self) -> MediaInsert:
        if not self.asset and not self.slot:
            raise ValueError(f"{self.id}: an insert needs an asset unless it's an open slot")
        return self


class Music(_Item):
    kind: Literal["music"] = "music"
    track: Literal["A3"] = "A3"
    asset: str
    source_in: int = Field(default=0, ge=0)
    gain_db: float = -18.0
    fade: Fade = Fade()


class Graphic(_Item):
    kind: Literal["graphic"] = "graphic"
    track: Literal["V5"] = "V5"
    asset: str
    placement: Placement = Placement()


class VolumeKey(_Model):
    frame: int = Field(ge=0)  # offset from the effect's record.start
    gain_db: float


class BwParams(_Model):
    type: Literal["bw"] = "bw"
    strength: float = Field(default=1.0, ge=0, le=1)


class LutParams(_Model):
    type: Literal["lut"] = "lut"
    path: str
    strength: float = Field(default=1.0, ge=0, le=1)


class SaturationParams(_Model):
    type: Literal["saturation"] = "saturation"
    amount: float = Field(ge=0, le=4)  # 1.0 = unchanged


class VolumeParams(_Model):
    """Volume automation; gain between keys is linear in dB."""

    type: Literal["volume"] = "volume"
    keys: list[VolumeKey] = Field(min_length=1)


class DuckParams(_Model):
    """Lower `target` (usually A3 music) while `trigger` tracks have signal."""

    type: Literal["duck"] = "duck"
    trigger: list[TrackId] = Field(default_factory=lambda: list[TrackId](["A1"]))
    depth_db: float = Field(default=-8.0, le=0)
    attack_ms: int = Field(default=80, ge=0)
    release_ms: int = Field(default=300, ge=0)


EffectParams = Annotated[
    BwParams | LutParams | SaturationParams | VolumeParams | DuckParams,
    Field(discriminator="type"),
]


class Effect(_Item):
    """Typed range effect applied to a track over `record` (never an opaque string)."""

    kind: Literal["effect"] = "effect"
    target: TrackId = "V1"
    params: EffectParams

    @model_validator(mode="after")
    def _fits(self) -> Effect:
        p = self.params
        audio = self.target.startswith("A")
        if isinstance(p, VolumeParams | DuckParams) != audio:
            raise ValueError(f"{self.id}: {p.type} cannot target {self.target}")
        if isinstance(p, VolumeParams):
            frames = [k.frame for k in p.keys]
            if frames != sorted(set(frames)) or frames[-1] > self.record.duration:
                raise ValueError(f"{self.id}: volume keys must be increasing and inside the range")
        return self


Item = Annotated[
    Clip | Zoom | Caption | Sfx | MediaInsert | Music | Graphic | Effect,
    Field(discriminator="kind"),
]

ID_PREFIX: dict[str, str] = {
    "clip": "clip_",
    "zoom": "zoom_",
    "caption": "cap_",
    "sfx": "sfx_",
    "media": "media_",
    "music": "music_",
    "graphic": "gfx_",
    "effect": "fx_",
}


class Source(_Model):
    id: str = Field(pattern=r"^src_[a-z0-9_]+$")
    path: str
    vod_hash: str | None = None
    fps: Fps
    duration_frames: int = Field(gt=0)
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    has_audio: bool = True


class TimelineSpec(_Model):
    name: str
    fps: Fps
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    sample_rate: int = 48000


class EditIR(_Model):
    schema_version: Literal["1.0", "1.1"] = SCHEMA_VERSION
    job: str
    deliverable: str
    version: int = Field(ge=1)
    timeline: TimelineSpec
    sources: dict[str, Source]
    items: list[Item] = Field(default_factory=lambda: list[Item]())
    loudness_lufs: float = -14.0
    style: str | None = None

    @property
    def duration(self) -> int:
        v1 = [i.record.end for i in self.items if isinstance(i, Clip) and i.track == "V1"]
        return max(v1, default=0)

    def by_id(self, item_id: str) -> Item:
        for it in self.items:
            if it.id == item_id:
                return it
        raise KeyError(item_id)

    def on_track(self, track: str) -> list[Item]:
        return sorted((i for i in self.items if track_of(i) == track), key=lambda i: i.record.start)

    def overlapping(self, span: Span) -> list[Item]:
        return [i for i in self.items if i.record.span.overlaps(span)]

    @model_validator(mode="after")
    def _invariants(self) -> EditIR:
        ids = Counter(i.id for i in self.items)
        dupes = [k for k, n in ids.items() if n > 1]
        if dupes:
            raise ValueError(f"duplicate item ids: {dupes}")
        for it in self.items:
            if not it.id.startswith(ID_PREFIX[it.kind]):
                raise ValueError(f"{it.id}: {it.kind} ids must start with {ID_PREFIX[it.kind]!r}")
        for key, src in self.sources.items():
            if key != src.id:
                raise ValueError(f"source key {key!r} != source id {src.id!r}")
        for it in self.items:
            if isinstance(it, Clip):
                src = self.sources.get(it.source_id)
                if src is None:
                    raise ValueError(f"{it.id}: unknown source {it.source_id!r}")
                if it.source_out(self.timeline.fps, src.fps) > src.duration_frames:
                    raise ValueError(f"{it.id}: source range runs past the end of {src.id}")
        for track in SINGLE_ITEM_TRACKS:
            items = self.on_track(track)
            for a, b in zip(items, items[1:], strict=False):
                if a.record.end > b.record.start:
                    raise ValueError(f"overlap on {track}: {a.id} and {b.id}")
        return self


def track_of(item: Item) -> str | None:
    """The track an item occupies, or None for range overlays (zooms, effects)."""
    if isinstance(item, Zoom | Effect):
        return None
    return item.track
