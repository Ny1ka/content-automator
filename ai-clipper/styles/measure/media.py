"""Small ffmpeg helpers shared by the analyzers."""

from __future__ import annotations

import subprocess
from pathlib import Path


def frame_size(video: Path) -> tuple[int, int] | None:
    """(width, height) of the first video stream, or None when ffprobe can't read it."""
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
         "-of", "csv=p=0", str(video)],
        capture_output=True, text=True, check=False,
    ).stdout.strip().split(",")  # fmt: skip
    if len(out) != 2 or not all(x.isdigit() for x in out):
        return None
    return int(out[0]), int(out[1])
