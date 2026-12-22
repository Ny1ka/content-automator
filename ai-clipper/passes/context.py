"""What every pass receives besides the IR: the index, the style pack, and the source window."""

from __future__ import annotations

import subprocess
import wave
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path
from typing import Any

from edit_ir import Clip, EditIR, Item, parse_fps, rescale, seconds_to_frames
from index.paths import data_root
from index.view import IndexView
from styles.pack import StylePack

SOURCE_ID = "src_vod"


@dataclass(frozen=True)
class PassContext:
    view: IndexView
    style: StylePack
    style_dir: Path
    window: tuple[float, float]  # source seconds
    hook: str | None = None  # the hook line the clip label picked (pass 2's cold open)
    kind: str | None = None  # clip type (funny, crazy…) or segment activity (gameplay…): music mood
    library: Path | None = None  # the user's media library (pass 8 reads `music/` under it)
    media: Any = None  # a media.finder.Finder for pass 6 (None: self-made cards only)
    router: Any = None  # an ai.router.Router for pass 6's line choice (None: the rules fallback)
    report: dict[str, Any] = field(default_factory=lambda: dict[str, Any]())  # what passes want the build to say

    @property
    def vod(self) -> dict[str, object]:
        v: dict[str, object] = self.view.manifest["vod"]
        return v

    @property
    def vod_path(self) -> str:
        return str(self.vod["path"])

    @property
    def src_fps(self) -> Fraction:
        return parse_fps(self.vod["fps"])

    @property
    def src_size(self) -> tuple[int, int]:
        return int(str(self.vod["width"])), int(str(self.vod["height"]))

    @property
    def timeline_fps(self) -> Fraction:
        return Fraction(self.style.format.fps)

    def sfx_asset(self, name: str) -> Path:
        """A pack asset `assets/sfx/<name>.wav`, else a generated builtin (whoosh, pop)."""
        own = self.style_dir / "assets" / "sfx" / f"{name}.wav"
        return own if own.exists() else builtin_sfx(name)


# v2 (2026-12-21): the whoosh was 18 dB quieter than the pop (peak -17 dBFS, active RMS -32) and, at the
# presets' -10 dB, sat about 22 dB under the voice: barely audible. +13 dB brings its peak near the pop's.
SFX_RECIPE_VERSION = 2
_SFX_RECIPES = {
    "whoosh": "anoisesrc=d=0.45:c=pink:a=0.6,highpass=f=300,lowpass=f=5000,"
    "afade=t=in:d=0.3:curve=exp,afade=t=out:st=0.3:d=0.15,volume=13dB",
    "pop": "aevalsrc='sin(2*PI*(500+1800*exp(-35*t))*t)*exp(-22*t)':d=0.18:s=48000",
}


def builtin_sfx_names() -> list[str]:
    return sorted(_SFX_RECIPES)


def builtin_sfx(name: str) -> Path:
    if name not in _SFX_RECIPES:
        raise FileNotFoundError(f"no builtin sfx {name!r}; add assets/sfx/{name}.wav to the pack")
    out = data_root() / "assets" / "sfx" / f"{name}.v{SFX_RECIPE_VERSION}.wav"
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(".tmp.wav")
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-y",
                "-f",
                "lavfi",
                "-i",
                _SFX_RECIPES[name],
                "-ar",
                "48000",
                "-ac",
                "2",
                str(tmp),
            ],
            check=True,
        )
        tmp.replace(out)
    return out


def wav_seconds(path: Path) -> float:
    with wave.open(str(path)) as w:
        return w.getnframes() / w.getframerate()


class RecordMap:
    """Source seconds <-> record frames through the V1 clips (which are in record order)."""

    def __init__(self, ir: EditIR, src_fps: Fraction) -> None:
        self.tl_fps = ir.timeline.fps
        self.src_fps = src_fps
        self.v1: list[Clip] = sorted(
            (i for i in ir.items if isinstance(i, Clip) and i.track == "V1"), key=lambda c: c.record.start
        )

    def to_record(self, t: float) -> int | None:
        f = seconds_to_frames(t, self.src_fps)
        for c in self.v1:
            src_out = c.source_in + rescale(c.record.duration, self.tl_fps, self.src_fps)
            if c.source_in <= f < src_out:
                return c.record.start + rescale(f - c.source_in, self.src_fps, self.tl_fps)
        return None

    def clip_at(self, frame: int) -> Clip | None:
        for c in self.v1:
            if c.record.start <= frame < c.record.end:
                return c
        return None

    @property
    def duration(self) -> int:
        return self.v1[-1].record.end if self.v1 else 0


def with_items(ir: EditIR, items: list[Item], **fields: object) -> EditIR:
    """A copy of `ir` with new items (and fields), re-validated: passes can never emit a broken IR."""
    data: dict[str, object] = {k: getattr(ir, k) for k in type(ir).model_fields}
    data.update(fields)
    data["items"] = items
    return EditIR.model_validate(data)
