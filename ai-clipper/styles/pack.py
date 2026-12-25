"""Style packs (§7.3): a folder with `style.json` (measured parameters), `style.md`, assets/.

Phase 1 ships hand-written packs in `styles/builtin/`. Learn Style (Phase 4) writes the same schema.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

# 1.3 (M4.5): reaction zooms, min_pause_s, check. 1.2 (M4.3): inserts. 1.1 (M4.1): transitions,
# description, provenance. Older versions load.
STYLE_SCHEMA_VERSION = "1.3"
BUILTIN_DIR = Path(__file__).resolve().parent / "builtin"


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class FormatSpec(_M):
    aspect: Literal["9:16", "1:1", "16:9", "4:5"]
    width: int
    height: int
    fps: int = 60
    layout: Literal["facecam_top", "center_crop", "square_pip", "full"] = "facecam_top"
    facecam_share: float = Field(default=0.38, gt=0, lt=1)  # facecam_top: share of the height for the cam
    min_len_s: float = 15.0
    max_len_s: float = 60.0


class PacingSpec(_M):
    pause_mode: Literal["silence", "tighten"] = "tighten"
    dead_air_gap: float | None = 2.5  # cut pauses longer than this even in tighten mode
    # The longest pause left in the edit. Applied only when measured or set by hand (provenance), so
    # built-in presets keep the tuned keep_ranges padding.
    max_dead_air_s: float = 1.0
    # Pauses at least this long are tightened (each one is a jump cut); None: keep_ranges' default.
    # The style check's retry moves it to bring the cut rate into the references' range.
    min_pause_s: float | None = Field(default=None, ge=0.2, le=2.0)


class ZoomSpec(_M):
    enabled: bool = True
    # reaction: a laugh, scream, gasp or cheer (the sounds index, ADR 0022). emphasis_word: the words
    # said loudest against the line around them (a steady rhythm when a clip has few loud moments).
    triggers: list[Literal["loud_spike", "cue", "emphasis_word", "reaction"]] = ["loud_spike", "cue"]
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


class StructureSpec(_M):
    """Pass 2. Shorts can open on the hook line; long-form drops stretches the segment labels mark."""

    hook_first: bool = False  # a cold open: the hook line plays first, then the clip from its start
    hook_max_s: float = 4.0
    drop_activities: list[Literal["break", "setup", "other"]] = []  # segment activities cut from long-form
    min_drop_s: float = 20.0  # don't cut stretches shorter than this


class MusicSpec(_M):
    """Pass 8. Tracks come from the user's library `music/` folder, chosen by mood."""

    enabled: bool = False
    mood_by_type: dict[str, list[str]] = {
        "funny": ["funny", "upbeat"],
        "crazy": ["hype", "epic"],
        "cool": ["epic", "hype"],
        "wholesome": ["chill", "happy"],
        "informational": ["chill"],
        "trend_edit": ["hype"],
        "gameplay": ["upbeat", "chill"],
        "just_chatting": ["chill"],
        "reacting": ["chill", "upbeat"],
    }
    gain_db: float = Field(default=-20.0, le=0)
    duck_db: float = Field(default=-10.0, le=0)
    fade_in_s: float = 1.0
    fade_out_s: float = 2.0
    beat_sync: bool = False
    max_shift_frames: int = Field(default=4, ge=0, le=12)


class TransitionSpec(_M):
    """Between kept ranges. "cut" is a hard cut (no transition item)."""

    kind: Literal["cut", "fade", "dip", "whip", "zoom"] = "cut"
    duration_s: float = Field(default=0.0, ge=0, le=2.0)
    per_min: float = Field(default=0.0, ge=0)  # how often a non-cut transition appears


InsertMedia = Literal["text_card", "screenshot", "meme", "photo", "clip"]
InsertTrigger = Literal["says_what_it_shows", "names", "reaction", "loud", "pause", "line"]


class InsertRule(_M):
    """When the line before an insert has this trigger, the reference used this media this often."""

    trigger: InsertTrigger
    media: InsertMedia
    share: float = Field(ge=0, le=1)  # of the inserts with this trigger
    count: int = Field(default=0, ge=0)


class InsertSpec(_M):
    """External media over the footage (Pass 6, Phase 5). Learned from references in M4.3."""

    enabled: bool = False
    per_min: float = Field(default=0.0, ge=0)
    min_s: float = Field(default=0.8, gt=0)
    max_s: float = Field(default=3.0, gt=0)
    placement: Literal["full", "band", "box"] = "full"
    rules: list[InsertRule] = []
    sfx: str | None = None  # effect at each insert's start, an asset name like `SfxSpec.on_zoom`


class CheckSpec(_M):
    """The style check after a build (§7.9, ADR 0026)."""

    enabled: bool = True
    retries: int = Field(default=2, ge=0, le=2)  # re-plans when a metric is out of tolerance
    tolerance: float = Field(default=1.0, ge=0.5, le=3.0)  # widens (>1) or narrows every tolerance


Source = Literal["builtin", "hand", "measured"]


class StylePack(_M):
    schema_version: Literal["1.0", "1.1", "1.2", "1.3"] = STYLE_SCHEMA_VERSION
    slug: str = Field(pattern=r"^[a-z0-9][a-z0-9_]{1,39}$")
    name: str = Field(min_length=1, max_length=60)
    description: str = Field(default="", max_length=280)
    format: FormatSpec
    pacing: PacingSpec = PacingSpec()
    zoom: ZoomSpec = ZoomSpec()
    captions: CaptionSpec = CaptionSpec()
    sfx: SfxSpec = SfxSpec()
    color: ColorSpec = ColorSpec()
    audio: AudioSpec = AudioSpec()
    structure: StructureSpec = StructureSpec()
    music: MusicSpec = MusicSpec()
    transitions: TransitionSpec = TransitionSpec()
    inserts: InsertSpec = InsertSpec()
    check: CheckSpec = CheckSpec()
    # Where each value came from, by dotted path ("zoom.scale": "measured"). Missing = the pack's origin.
    provenance: dict[str, Source] = {}


SLUG_RE = r"^[a-z0-9][a-z0-9_]{1,39}$"


def load_pack(slug_or_path: str | Path, user_dir: Path | None = None) -> tuple[StylePack, Path]:
    """Load by slug (user packs in `user_dir`, then builtins) or by folder path. Returns the pack and its
    folder (for assets)."""
    p = Path(slug_or_path)
    if (p / "style.json").exists():
        folder = p
    elif user_dir is not None and (user_dir / str(slug_or_path) / "style.json").exists():
        folder = user_dir / str(slug_or_path)
    else:
        folder = BUILTIN_DIR / str(slug_or_path)
    if not (folder / "style.json").exists():
        raise FileNotFoundError(f"no style pack {slug_or_path!r} (looked in {folder})")
    return StylePack.model_validate_json((folder / "style.json").read_text()), folder


def builtin_slugs() -> list[str]:
    return sorted(d.name for d in BUILTIN_DIR.iterdir() if (d / "style.json").exists())
