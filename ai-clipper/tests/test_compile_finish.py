"""Caption pop-in in rendered pixels, and the post-render loudness trim (compile/)."""

# pyright: reportUnknownMemberType=false

from __future__ import annotations

import subprocess
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest

from compile.ffmpeg import LOUDNESS_TOL_LU, TRUE_PEAK_DB, measure_loudness, trim_loudness
from compile.resolve import encode_pop_card
from tests.test_passes import HAS_FFMPEG

pytestmark = pytest.mark.skipif(not HAS_FFMPEG, reason="needs ffmpeg")


def _alpha_width(mov: Path, frame: int, w: int, h: int) -> int:
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(mov), "-vf", f"select=eq(n\\,{frame})", "-frames:v", "1",
         "-f", "rawvideo", "-pix_fmt", "rgba", "-"],
        capture_output=True, check=True,
    ).stdout  # fmt: skip
    raw_b: bytes = raw
    a: np.ndarray = np.frombuffer(raw_b, dtype=np.uint8).reshape(h, w, 4)[:, :, 3]
    cols: np.ndarray = np.flatnonzero(np.asarray((a > 128).any(axis=0)))
    return int(cols[-1] - cols[0] + 1)


def test_pop_card_grows_in_then_holds(tmp_path: Path) -> None:
    from PIL import Image

    w, h = 400, 100
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    im.paste((255, 255, 255, 255), (50, 20, 350, 80))  # a 300 px wide "card"
    png = tmp_path / "card.png"
    im.save(png)
    mov = encode_pop_card(png, 12, Fraction(30), tmp_path / "card_pop.mov")
    first, settled = _alpha_width(mov, 0, w, h), _alpha_width(mov, 8, w, h)
    assert settled == 300
    assert 0.76 * 300 <= first <= 0.84 * 300  # starts at POP_FROM of its size, centred in the same frame
    frames = subprocess.run(
        ["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries",
         "stream=nb_read_frames", "-of", "csv=p=0", str(mov)],
        capture_output=True, text=True, check=True,
    ).stdout.strip()  # fmt: skip
    assert frames == "12"


def _tone(path: Path, amp: float) -> None:
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=black:s=64x64:r=30:d=6",
         "-f", "lavfi", "-i", f"sine=frequency=440:sample_rate=48000:duration=6,volume={amp}",
         "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", str(path)],
        check=True,
    )  # fmt: skip


def test_quiet_render_is_brought_up_to_target(tmp_path: Path) -> None:
    f = tmp_path / "quiet.mp4"
    _tone(f, 0.05)
    before, _ = measure_loudness(f)
    assert before is not None and before < -25
    gain = trim_loudness(f, -14.0)
    after, peak = measure_loudness(f)
    assert gain > 10 and after is not None and abs(after + 14.0) <= 0.5
    assert peak is not None and peak <= TRUE_PEAK_DB + 0.3
    assert trim_loudness(f, -14.0) == 0.0  # already within LOUDNESS_TOL_LU


def test_gain_stops_at_the_true_peak_ceiling(tmp_path: Path) -> None:
    f = tmp_path / "hot.mp4"
    _tone(f, 0.5)  # a sine's peak is close to its loudness: there is no room to reach -6 LUFS
    gain = trim_loudness(f, -6.0)
    _, peak = measure_loudness(f)
    assert gain > LOUDNESS_TOL_LU and peak is not None and peak <= TRUE_PEAK_DB + 0.3
