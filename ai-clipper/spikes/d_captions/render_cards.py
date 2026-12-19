"""Spike (d): pre-rendered caption cards as alpha clips (ProRes 4444).

Renders N caption cards (one clip per card, matching the IR's one-item-per-
card granularity) for a 1080x1920 @ 60 fps short: Pillow draws RGBA frames
(stroke, fill, emphasis colour, a 4-frame "pop" scale-in, then a hold), and
ffmpeg's prores_ks encodes them as yuva444p10le. Reports render time per
card, file size, and verifies the alpha channel survived with ffprobe.

Why Pillow and not libass/drawtext: the Homebrew ffmpeg on this Mac has
neither libass nor freetype (docs/adr/0005-captions.md).

    uv run --with pillow python spikes/d_captions/render_cards.py OUT_DIR [N] [--band] [--jobs J]

--band renders a 1080x320 strip instead of the full frame; the strip is
placed with the item's Tilt in Resolve (or overlay y in the FFmpeg
compiler). --jobs renders cards in parallel processes.
"""

from __future__ import annotations

import argparse
import json
import shutil
import statistics
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 1080, 1920, 60
FONT = "/System/Library/Fonts/Supplemental/Arial Black.ttf"
SIZE = 88
STROKE = 10
FILL = (255, 255, 255, 255)
EMPHASIS = (255, 212, 0, 255)  # #FFD400, the "captions yellow" example in the spec
STROKE_FILL = (0, 0, 0, 255)
POP_FRAMES = 4
POP_FROM = 0.82
Y_CENTER = int(H * 0.70)
if "--band" in sys.argv:
    H, Y_CENTER = 320, 160

CARDS = [
    ("it's", "ECUADOR"),
    ("no", "WAY"),
    ("I'm deleting", "THE GAME"),
    ("chat stop", "TYPING"),
    ("look at the", "BOLLARD"),
] * 8


def draw_card(plain: str, emph: str, scale: float) -> Image.Image:
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    font = ImageFont.truetype(FONT, max(8, round(SIZE * scale)))
    stroke = max(1, round(STROKE * scale))
    words = [(plain + " ", FILL), (emph, EMPHASIS)]
    widths = [d.textlength(t, font=font) for t, _ in words]
    x0 = (W - sum(widths)) / 2
    # Two passes: every stroke first, then every fill. A single stroked draw
    # lets one glyph's outline bite into its neighbour's fill.
    for pass_stroke in (True, False):
        x = x0
        for (text, colour), w in zip(words, widths, strict=True):
            if pass_stroke:
                d.text(
                    (x, Y_CENTER),
                    text,
                    font=font,
                    fill=STROKE_FILL,
                    stroke_width=stroke,
                    stroke_fill=STROKE_FILL,
                    anchor="lm",
                )
            else:
                d.text((x, Y_CENTER), text, font=font, fill=colour, anchor="lm")
            x += w
    return img


def render_card(i: int, plain: str, emph: str, dur_s: float, out_dir: Path, ffmpeg: str) -> dict:
    n = round(dur_s * FPS)
    t0 = time.perf_counter()
    frames = []
    for f in range(POP_FRAMES):
        frames.append(draw_card(plain, emph, POP_FROM + (1 - POP_FROM) * (f + 1) / POP_FRAMES).tobytes())
    hold = draw_card(plain, emph, 1.0).tobytes()
    out = out_dir / f"cap_{i:03d}.mov"
    proc = subprocess.Popen(
        [
            ffmpeg,
            "-y",
            "-loglevel",
            "error",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgba",
            "-s",
            f"{W}x{H}",
            "-r",
            str(FPS),
            "-i",
            "-",
            "-c:v",
            "prores_ks",
            "-profile:v",
            "4444",
            "-pix_fmt",
            "yuva444p10le",
            "-alpha_bits",
            "16",
            "-vendor",
            "apl0",
            str(out),
        ],
        stdin=subprocess.PIPE,
    )
    assert proc.stdin is not None
    for fr in frames:
        proc.stdin.write(fr)
    for _ in range(n - POP_FRAMES):
        proc.stdin.write(hold)
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError(f"ffmpeg failed on card {i}")
    return {"file": out.name, "frames": n, "seconds": time.perf_counter() - t0, "bytes": out.stat().st_size}


def probe(ffprobe: str, path: Path) -> dict:
    out = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=codec_name,profile,pix_fmt,width,height,r_frame_rate,nb_frames",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(out.stdout)["streams"][0]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("out_dir", type=Path)
    ap.add_argument("n", type=int, nargs="?", default=len(CARDS))
    ap.add_argument("--band", action="store_true")  # read at import time (module-level H)
    ap.add_argument("--jobs", type=int, default=1)
    args = ap.parse_args()
    out_dir, n, jobs = args.out_dir, args.n, args.jobs
    out_dir.mkdir(parents=True, exist_ok=True)
    ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    assert ffmpeg and ffprobe
    draw_card("warm", "UP", 1.0)  # font load
    wall0 = time.perf_counter()
    with ProcessPoolExecutor(max_workers=jobs) as ex:
        futs = [ex.submit(render_card, i, p, e, 1.2, out_dir, ffmpeg) for i, (p, e) in enumerate(CARDS[:n])]
        rows = [f.result() for f in futs]
    wall = time.perf_counter() - wall0
    secs = [r["seconds"] for r in rows]
    draw_card(*CARDS[0], 1.0).save(out_dir / "cap_000_hold.png")
    print(
        json.dumps(
            {
                "cards": len(rows),
                "canvas": f"{W}x{H}",
                "jobs": jobs,
                "wall_s": round(wall, 2),
                "per_card_s": {"median": round(statistics.median(secs), 3), "max": round(max(secs), 3)},
                "total_s": round(sum(secs), 2),
                "avg_mb": round(statistics.mean(r["bytes"] for r in rows) / 1e6, 2),
                "probe": probe(ffprobe, out_dir / rows[0]["file"]),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
