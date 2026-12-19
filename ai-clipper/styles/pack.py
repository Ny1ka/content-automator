"""Style packs (§7.3): a folder with `style.json` (measured parameters), `style.md`, assets/.

Phase 1 ships hand-written packs in `styles/builtin/`. Learn Style (Phase 4) writes the same schema.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

STYLE_SCHEMA_VERSION = "1.0"
BUILTIN_DIR = Path(__file__).resolve().parent / "builtin"


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class FormatSpec(_M):
    aspect: Literal["9:16", "1:1", "16:9", "4:5"]
    width: int
    height: int
    fps: int = 60
    layout: Literal["facecam_top", "center_crop", "square_pip"] = "facecam_top"
    facecam_share: float = Field(default=0.38, gt=0, lt=1)  # facecam_top: share of the height for the cam
    min_len_s: float = 15.0
    max_len_s: float = 60.0


class PacingSpec(_M):
    pause_mode: Literal["silence", "tighten"] = "tighten"
    dead_air_gap: float | None = 2.5  # cut pauses longer than this even in tighten mode
    max_dead_air_s: float = 1.0


class ZoomSpec(_M):
    enabled: bool = True
    triggers: list[Literal["loud_spike", "cue", "emphasis_word"]] = ["loud_spike", "cue"]
    scale: float = Field(default=1.2, gt=1.0, le=2.0)
    punch_scale: float = Field(default=1.3, gt=1.0, le=2.0)
    in_s: float = 0.15
    out_s: float = 0.25
    hold_s: float = 1.6
    style: Literal["smooth", "punch"] = "smooth"
    min_gap_s: float = 4.0
    max_per_min: float = 6.0


class CaptionSpec(_M):
    enabled: bool = True
    words_per_card: int = Field(default=3, ge=1, le=8)
    max_chars: int = 22
    font: str = "/System/Library/Fonts/Supplemental/Arial Black.ttf"
    size_px: int = 84
    fill: str = "#FFFFFF"
    emphasis_fill: str = "#FFD400"
    stroke_px: int = 9
    stroke_color: str = "#000000"
    position_y: float = 0.72
    uppercase: bool = True
    animation: Literal["none", "pop"] = "pop"
    pause_break_s: float = 0.35  # start a new card at pauses longer than this


class SfxSpec(_M):
    enabled: bool = True
    on_zoom: str | None = "whoosh"  # asset name in the pack (or builtin generated set)
    gain_db: float = -10.0
    min_gap_s: float = 3.0


class ColorSpec(_M):
    saturation: float = 1.1
    lut: str | None = None


class AudioSpec(_M):
    loudness_lufs: float = -14.0
    true_peak_db: float = -1.0


class StylePack(_M):
    schema_version: Literal["1.0"] = STYLE_SCHEMA_VERSION
    slug: str
    name: str
    format: FormatSpec
    pacing: PacingSpec = PacingSpec()
    zoom: ZoomSpec = ZoomSpec()
    captions: CaptionSpec = CaptionSpec()
    sfx: SfxSpec = SfxSpec()
    color: ColorSpec = ColorSpec()
    audio: AudioSpec = AudioSpec()


def load_pack(slug_or_path: str | Path) -> tuple[StylePack, Path]:
    """Load by builtin slug or by folder path. Returns the pack and its folder (for assets)."""
    p = Path(slug_or_path)
    folder = p if (p / "style.json").exists() else BUILTIN_DIR / str(slug_or_path)
    if not (folder / "style.json").exists():
        raise FileNotFoundError(f"no style pack {slug_or_path!r} (looked in {folder})")
    return StylePack.model_validate_json((folder / "style.json").read_text()), folder


def builtin_slugs() -> list[str]:
    return sorted(d.name for d in BUILTIN_DIR.iterdir() if (d / "style.json").exists())
