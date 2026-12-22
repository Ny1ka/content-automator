"""Audio of a reference (M4.2): loudness, music under the voice, sound effects, beats.

The sound classifier runs again on the reference, keeping every class (`sounds_raw.jsonl`): music and
speech set the music level, and effect classes (whoosh, boom, air horn, bells…) find SFX hits.

Constants (checked on renders with known SFX and music, eval/m42_measure_eval.py):
- `SFX_CONF`: an effect class at this confidence or more is a hit. `SFX_MERGE_S`: hits closer are one.
- `MUSIC_CONF` / `SPEECH_CONF`: a window is "music only" or "speech" at these.
- `BEAT_TOL_FRAMES`: a cut within this many frames of a beat is on the beat.
"""

# pyright: reportUnknownMemberType=false
from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np

from index.stages import sound_helper
from index.view import IndexView

SFX_CLASSES = (
    "whoosh_swoosh_swish", "boom", "air_horn", "slap_smack", "thump_thud", "glass_breaking", "bell",
    "chime", "cowbell", "camera", "reverse_beeps", "beep", "click", "zipper", "car_horn", "cash_register",
)  # fmt: skip
SFX_CONF = 0.4
SFX_MERGE_S = 0.4
MUSIC_CONF = 0.5
SPEECH_CONF = 0.5
BEAT_TOL_FRAMES = 2


def raw_sounds(view: IndexView) -> list[dict[str, Any]]:
    f = view.dir / "sounds_raw.jsonl"
    if not f.exists():
        r = subprocess.run(
            [str(sound_helper()), str(view.dir / "audio.wav"), "--window", "0.5", "--overlap", "0.5", "--min", "0.1"],
            capture_output=True, text=True, check=True,
        )  # fmt: skip
        f.write_text(r.stdout)
    return [json.loads(x) for x in f.read_text().splitlines() if x.startswith("{")]


def loudness(wav: Path) -> dict[str, float | None]:
    log = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostdin", "-nostats", "-i", str(wav), "-af", "ebur128=peak=true",
         "-f", "null", "-"],
        capture_output=True, text=True, check=False,
    ).stderr  # fmt: skip
    i = re.findall(r"I:\s*(-?[\d.]+) LUFS", log)
    tp = re.findall(r"Peak:\s*(-?[\d.]+) dBFS", log)
    return {"lufs": float(i[-1]) if i else None, "true_peak_db": float(tp[-1]) if tp else None}


def sfx_hits(rows: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    hits: list[dict[str, Any]] = []
    for r in rows:
        c: dict[str, float] = r.get("c") or {}
        best = max(((k, v) for k, v in c.items() if k in SFX_CLASSES), key=lambda kv: kv[1], default=None)
        if best is None or best[1] < SFX_CONF:
            continue
        t = float(r["t"])
        if hits and t - hits[-1]["t"] <= SFX_MERGE_S:
            if best[1] > hits[-1]["conf"]:
                hits[-1].update(kind=best[0], conf=round(best[1], 3))
            continue
        hits.append({"t": round(t, 3), "kind": best[0], "conf": round(best[1], 3)})
    return hits


def music_level(view: IndexView, rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Share of the video with music, and music loudness vs speech (dB; negative = under the voice)."""
    if not rows:
        return {"share": 0.0}
    music = [r for r in rows if (r.get("c") or {}).get("music", 0) >= MUSIC_CONF]
    share = len(music) / len(rows)
    out: dict[str, Any] = {"share": round(share, 2)}
    if not view.has("loudness_m.npy") or share < 0.1:
        return out
    lm = view.loudness

    def level(rs: Sequence[dict[str, Any]]) -> float | None:
        vals = [float(lm[min(len(lm) - 1, int(float(r["t"]) * 10))]) for r in rs]
        vals = [v for v in vals if v > -60]
        return float(np.median(vals)) if vals else None

    only = [r for r in music if (r.get("c") or {}).get("speech", 0) < 0.2]
    speech = [r for r in rows if (r.get("c") or {}).get("speech", 0) >= SPEECH_CONF]
    m, s = level(only), level(speech)
    if m is not None and s is not None:
        out["under_voice_db"] = round(m - s, 1)
    return out


def beat_alignment(view: IndexView, cuts: Sequence[float], fps: float) -> dict[str, Any] | None:
    """Share of cuts on a beat, and the share chance alone would give, when there's music to have beats."""
    from passes.beats import track_beats

    if len(cuts) < 4:
        return None
    beats = np.asarray(track_beats(view.dir / "audio.wav"))
    if len(beats) < 8:
        return None
    tol = BEAT_TOL_FRAMES / fps
    on = sum(1 for c in cuts if float(np.min(np.abs(beats - c))) <= tol)
    period = float(np.median(np.diff(beats)))
    return {
        "on_beat": round(on / len(cuts), 2),
        "chance": round(min(1.0, 2 * tol / max(period, 1e-6)), 2),
        "bpm": round(60 / period, 1) if period > 0 else None,
    }


def measure_audio(view: IndexView, cuts: Sequence[float], fps: float, has_music: bool | None = None) -> dict[str, Any]:
    rows = raw_sounds(view)
    hits = sfx_hits(rows)
    music = music_level(view, rows)
    minutes = max(view.duration / 60, 1e-6)
    out: dict[str, Any] = {
        **loudness(Path(str(view.manifest["vod"]["path"]))),  # the file itself: audio.wav is mono 16 kHz
        "music": music,
        "sfx": {"count": len(hits), "per_min": round(len(hits) / minutes, 2), "hits": hits},
        "reactions": {
            k: sum(1 for e in view.sound_events if e["type"] == k) for k in ("laugh", "scream", "gasp", "cheer")
        },
    }
    if has_music if has_music is not None else music["share"] >= 0.3:
        out["beats"] = beat_alignment(view, cuts, fps)
    return out
