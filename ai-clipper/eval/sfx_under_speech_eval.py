"""ADR 0023: how quiet a reused effect can be under speech and still be found (repeats.py).

    uv run python -m eval.sfx_under_speech_eval

Mixes each builtin effect under four minutes of the ranking VOD's speech (4150 s on) at N random event
times, each a frame off at random (as measured zoom starts are). Levels are the effect's RMS (over its
audible part) against the speech's RMS: 0 dB is as loud as the talking. Then it asks
`repeats.repeated` which events share it. "none" is the same speech and times without the effect:
any hit there is false.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import numpy as np

from passes.context import builtin_sfx
from styles.measure import repeats as rp

HERE = Path(__file__).parent
VOD = HERE / "vods" / "RANKING STREAMERS(pre-edit).mp4"
LEVELS_DB: tuple[float | None, ...] = (0.0, -6.0, -12.0, -18.0, None)
EVENTS = (3, 5, 10, 20)


def speech(at: float, dur: float) -> np.ndarray:
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", str(at), "-t", str(dur), "-i", str(VOD), "-map", "0:a:0", "-ac", "1",
         "-ar", str(rp.SR), "-f", "s16le", "-"],
        capture_output=True, check=True,
    ).stdout  # fmt: skip
    return (np.frombuffer(raw, np.int16) / 32768).astype(np.float32)


def _rms(x: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.square(x, dtype=np.float64))))


def main() -> int:
    base = speech(4150, 240)
    rows: list[dict[str, object]] = []
    for name in ("pop", "whoosh"):
        fx = rp.load_audio(builtin_sfx(name))
        fx = fx * (_rms(base) / _rms(fx[np.abs(fx) > 0.01 * np.abs(fx).max()]))  # 0 dB: as loud as the voice
        for n in EVENTS:
            rng = np.random.default_rng(n)
            ts = sorted(float(t) for t in rng.uniform(3, 235, n))
            jitter = rng.uniform(-0.033, 0.033, n)
            for db in LEVELS_DB:
                x = base.copy()
                if db is not None:
                    for t, j in zip(ts, jitter, strict=True):
                        i = int((t + j) * rp.SR)
                        x[i : i + len(fx)] += fx * 10 ** (db / 20)
                r = rp.repeated(x, ts)
                rows.append({"effect": name, "events": n, "db": db, "share": r["share"], "method": r["method"]})
    lines = ["# Reused effects under speech (ADR 0023)", "", "Effect level against the speech:", "",
             "| Effect | Events | Method | 0 dB | −6 dB | −12 dB | −18 dB | none |",
             "|---|---|---|---|---|---|---|---|"]  # fmt: skip
    for name in ("pop", "whoosh"):
        for n in EVENTS:
            rs = [r for r in rows if r["effect"] == name and r["events"] == n]
            lines.append(f"| {name} | {n} | {rs[0]['method']} | " + " | ".join(str(r["share"]) for r in rs) + " |")
    out = HERE / "results"
    (out / "sfx_under_speech.json").write_text(json.dumps(rows, indent=1))
    (out / "sfx_under_speech.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
