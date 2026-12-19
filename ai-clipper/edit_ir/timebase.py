"""Frame-accurate rational time for the Edit IR (master prompt §6).

Rules:
- A frame rate is a `Fraction` (60, 30000/1001, ...), never a float.
- Positions and durations inside the IR are integer frames at a stated rate:
  record positions at the timeline rate, source positions at the source rate.
- Seconds only appear at the edges (transcripts, analysis) and are converted
  once, with round-half-up, by `seconds_to_frames`. Durations are summed as
  integers, so nothing accumulates float error.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction
from typing import Annotated

from pydantic import BeforeValidator, PlainSerializer, WithJsonSchema

# Broadcast rates are written as decimals in the wild; map them to their
# exact NTSC fractions instead of trusting the float.
_NTSC = {
    "23.976": Fraction(24000, 1001),
    "23.98": Fraction(24000, 1001),
    "29.97": Fraction(30000, 1001),
    "47.952": Fraction(48000, 1001),
    "59.94": Fraction(60000, 1001),
    "119.88": Fraction(120000, 1001),
}


def parse_fps(value: object) -> Fraction:
    """Accept 60, "60", "60/1", "30000/1001", "59.94", 59.94 or a Fraction."""
    if isinstance(value, Fraction):
        fps = value
    elif isinstance(value, bool):
        raise ValueError("fps cannot be a bool")
    elif isinstance(value, int):
        fps = Fraction(value)
    elif isinstance(value, float):
        fps = parse_fps(f"{value:.3f}".rstrip("0").rstrip("."))
    elif isinstance(value, str):
        text = value.strip()
        if text in _NTSC:
            fps = _NTSC[text]
        elif "/" in text:
            num, den = text.split("/", 1)
            fps = Fraction(int(num), int(den))
        else:
            fps = Fraction(text)
            near = _NTSC.get(f"{float(fps):.3f}".rstrip("0").rstrip("."))
            if near is not None and fps.denominator != 1:
                fps = near
    else:
        raise ValueError(f"unsupported fps value: {value!r}")
    if fps <= 0:
        raise ValueError(f"fps must be positive, got {fps}")
    return fps


def format_fps(fps: Fraction) -> str:
    return f"{fps.numerator}/{fps.denominator}"


Fps = Annotated[
    Fraction,
    BeforeValidator(parse_fps),
    PlainSerializer(format_fps, return_type=str),
    WithJsonSchema({"type": "string", "pattern": r"^\d+/\d+$"}),
]


def _round_half_up(x: Fraction) -> int:
    return math.floor(x + Fraction(1, 2))


def seconds_to_frames(seconds: float | Fraction, fps: Fraction) -> int:
    """Nearest frame boundary to `seconds` (round half up).

    A float is converted through its shortest decimal repr, so 0.1 means a
    tenth of a second, not the binary approximation of it.
    """
    sec = Fraction(repr(seconds)) if isinstance(seconds, float) else Fraction(seconds)
    return _round_half_up(sec * fps)


def frames_to_seconds(frames: int, fps: Fraction) -> Fraction:
    return Fraction(frames) / fps


def rescale(frames: int, from_fps: Fraction, to_fps: Fraction) -> int:
    """Convert a frame count/position between rates (nearest frame)."""
    if from_fps == to_fps:
        return frames
    return _round_half_up(Fraction(frames) * to_fps / from_fps)


def timecode(frames: int, fps: Fraction) -> str:
    """Non-drop-frame HH:MM:SS:FF, using the nominal (rounded-up) frame base."""
    base = math.ceil(fps)
    sign = "-" if frames < 0 else ""
    f = abs(frames)
    ff = f % base
    total_s = f // base
    return f"{sign}{total_s // 3600:02d}:{total_s // 60 % 60:02d}:{total_s % 60:02d}:{ff:02d}"


@dataclass(frozen=True, slots=True)
class Span:
    """Half-open frame interval [start, end). A plain value object for range math."""

    start: int
    end: int

    def __post_init__(self) -> None:
        if self.end < self.start:
            raise ValueError(f"span end {self.end} < start {self.start}")

    @property
    def duration(self) -> int:
        return self.end - self.start

    def overlaps(self, other: Span) -> bool:
        return self.start < other.end and other.start < self.end

    def contains(self, other: Span) -> bool:
        return self.start <= other.start and other.end <= self.end

    def intersect(self, other: Span) -> Span | None:
        s, e = max(self.start, other.start), min(self.end, other.end)
        return Span(s, e) if s < e else None

    def shift(self, delta: int) -> Span:
        return Span(self.start + delta, self.end + delta)
