"""Spike (c), pre-render option: an animated punch-in rendered by ffmpeg.

Builds a 1080p60 synthetic source, then renders a zoom item the way a
style pack describes one: 1.00 -> SCALE over IN_S with ease-in-out, hold,
back out over OUT_S, centred on an anchor point (e.g. the facecam box).
Per-frame crop expressions (evaluated on `t`) + scale, VideoToolbox encode.

Reports wall time per second of zoomed footage for h264_videotoolbox and
ProRes 422 (an intermediate Resolve can cut frame-accurately).

    DYLD_LIBRARY_PATH=... uv run python spikes/c_zoom/prerender_zoom.py OUT_DIR
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

W, H, FPS = 1920, 1080, 60
SEG_S = 3.0
SCALE, IN_S, OUT_S = 1.25, 0.25, 0.25
AX, AY = 0.78, 0.22  # anchor as a fraction of the frame (top-right facecam)


def ease_expr(t: str = "t") -> str:
    """z(t): smoothstep in, hold, smoothstep out, as an ffmpeg expression in variable `t`."""
    k = SCALE - 1
    s_in = f"({t}/{IN_S})"
    s_out = f"(({SEG_S}-{t})/{OUT_S})"
    smooth = lambda u: f"({u}*{u}*(3-2*{u}))"  # noqa: E731
    return f"if(lt({t},{IN_S}),1+{k}*{smooth(s_in)},if(gt({t},{SEG_S - OUT_S}),1+{k}*{smooth(s_out)},{SCALE}))"


def render(ffmpeg: str, src: Path, out: Path, codec_args: list[str]) -> float:
    # NOTE: crop's w/h are evaluated once at init, so a crop+scale chain
    # silently renders a *static* frame (found in this spike, see ADR 0004).
    # zoompan evaluates zoom/x/y per output frame; with d=1 it maps one
    # input frame to one output frame. `it` is the input timestamp.
    z = ease_expr("it")
    cx = f"(iw*0.5+(iw*{AX}-iw*0.5)*(zoom-1)/{SCALE - 1})"
    cy = f"(ih*0.5+(ih*{AY}-ih*0.5)*(zoom-1)/{SCALE - 1})"
    x = f"max(0,min(iw-iw/zoom,{cx}-iw/zoom/2))"
    y = f"max(0,min(ih-ih/zoom,{cy}-ih/zoom/2))"
    vf = f"zoompan=z='{z}':x='{x}':y='{y}':d=1:s={W}x{H}:fps={FPS},setsar=1"
    t0 = time.perf_counter()
    subprocess.run(
        [ffmpeg, "-y", "-loglevel", "error", "-i", str(src), "-t", str(SEG_S), "-vf", vf, *codec_args, "-an", str(out)],
        check=True,
    )
    return time.perf_counter() - t0


def bar_width(ffmpeg: str, path: Path, t: float) -> int:
    """Width in px of the first full colour bar on the middle row.

    Position alone is ambiguous under an off-centre zoom (a later edge can
    land where an earlier one was); a full bar's width scales with zoom."""
    raw = subprocess.run(
        [
            ffmpeg,
            "-loglevel",
            "error",
            "-ss",
            str(t),
            "-i",
            str(path),
            "-frames:v",
            "1",
            "-vf",
            f"crop=w={W}:h=1:x=0:y={H // 2}",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "gray",
            "-",
        ],
        capture_output=True,
        check=True,
    ).stdout
    edges = [i for i in range(1, len(raw)) if abs(raw[i] - raw[i - 1]) > 40]
    return edges[1] - edges[0] if len(edges) > 1 else -1


def main() -> int:
    out_dir = Path(sys.argv[1])
    out_dir.mkdir(parents=True, exist_ok=True)
    ffmpeg = shutil.which("ffmpeg")
    assert ffmpeg
    src = out_dir / "src.mov"
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"testsrc2=s={W}x{H}:r={FPS}:d={SEG_S}",
            "-c:v",
            "prores_ks",
            "-profile:v",
            "2",
            str(src),
        ],
        check=True,
    )
    results = {
        "segment_s": SEG_S,
        "h264_videotoolbox_s": round(
            render(ffmpeg, src, out_dir / "zoom_vt.mp4", ["-c:v", "h264_videotoolbox", "-b:v", "20M"]), 3
        ),
        "prores422_s": round(
            render(ffmpeg, src, out_dir / "zoom_prores.mov", ["-c:v", "prores_videotoolbox", "-profile:v", "standard"]),
            3,
        ),
    }
    # mid-zoom frame for a visual check
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-loglevel",
            "error",
            "-ss",
            "1.5",
            "-i",
            str(out_dir / "zoom_vt.mp4"),
            "-frames:v",
            "1",
            str(out_dir / "zoom_mid.png"),
        ],
        check=True,
    )
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-loglevel",
            "error",
            "-ss",
            "1.5",
            "-i",
            str(src),
            "-frames:v",
            "1",
            str(out_dir / "src_mid.png"),
        ],
        check=True,
    )
    results["bar_width_px"] = {
        f"t={t}": bar_width(ffmpeg, out_dir / "zoom_prores.mov", t) for t in (0.0, 0.1, 0.25, 1.5, 2.9)
    }
    results["bar_width_px_source"] = bar_width(ffmpeg, src, 1.5)
    results["realtime_factor_vt"] = round(SEG_S / results["h264_videotoolbox_s"], 1)
    print(json.dumps(results, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
