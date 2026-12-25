# pyright: reportUnknownMemberType=false
"""ADR 0022: Apple SoundAnalysis sound events: folding, events, the stage, Tier 0 signals and badges."""

from __future__ import annotations

import json
import shutil
import stat
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

import index.stages as stages
from engine.detect import _sound_badges, sources  # pyright: ignore[reportPrivateUsage]
from engine.find import SOUND_WEIGHTS, find_candidates, per_second_signals
from index import sounds as snd
from index.runner import StageContext
from index.view import IndexView

from .test_passes import make_index


def row(t: float, **c: float) -> dict[str, Any]:
    return {"t": t, "d": 1.0, "c": c}


def test_kind_scores_take_the_strongest_class() -> None:
    s = snd.kind_scores({"laughter": 0.4, "belly_laugh": 0.7, "screaming": 0.2, "sigh": 0.9, "speech": 0.8})
    assert s == {"laugh": 0.7, "scream": 0.2, "gasp": 0.0, "cheer": 0.0}  # sigh and speech don't count


def test_events_merge_close_windows_per_kind() -> None:
    rows = [
        row(10.0, laughter=0.6),
        row(10.5, laughter=0.8),
        row(11.0, laughter=0.3),  # under the threshold
        row(12.0, laughter=0.55),  # 0.5 s after the last event window ended: merged
        row(20.0, laughter=0.9, screaming=0.45),
        row(5.0, gasp=0.49),  # just under
    ]
    ev = snd.events(rows)
    assert ev == [
        {"type": "laugh", "start": 10.0, "end": 13.0, "peak": 0.8},
        {"type": "laugh", "start": 20.0, "end": 21.0, "peak": 0.9},
        {"type": "scream", "start": 20.0, "end": 21.0, "peak": 0.45},
    ]


def test_per_second_and_signal() -> None:
    series = snd.per_second([row(2.5, laughter=0.7), row(3.5, laughter=0.4), row(8.0, shout=0.9)], 10.0)
    assert series.shape == (10, len(snd.KIND_ORDER))
    lau = series[:, snd.KIND_ORDER.index("laugh")]
    assert np.allclose(lau[2:5], [0.7, 0.7, 0.4]) and lau[0] == 0
    sig = snd.signal(series, "laugh")
    assert sig[4] == 0.0 and sig[2] == pytest.approx(0.7, abs=1e-6)  # 0.4 is below the laugh threshold
    assert snd.signal(series, "scream")[8] == pytest.approx(0.9, abs=1e-6)


def _fake_helper(tmp_path: Path, rows: list[dict[str, Any]], code: int = 0) -> Path:
    data = tmp_path / "rows.jsonl"
    data.write_text("".join(json.dumps(r) + "\n" for r in rows))
    exe = tmp_path / "ca-sound"
    exe.write_text(
        f"#!{sys.executable}\nimport sys\nsys.stdout.write(open({str(data)!r}).read())\n"
        f"sys.stderr.write('boom')\nsys.exit({code})\n"
    )
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    return exe


def test_stage_sounds_writes_events_and_series(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    exe = _fake_helper(tmp_path, [row(1.0, laughter=0.9), row(1.5, laughter=0.8), row(4.0, cheering=0.7)])
    monkeypatch.setattr(stages, "sound_helper", lambda: exe)
    vod: Any = SimpleNamespace(duration_s=6.0)
    out = stages.stage_sounds(StageContext(vod=vod, dir=tmp_path, params={}, stage="sounds"))
    assert out == {"windows": 3, "laugh": 1, "scream": 0, "gasp": 0, "cheer": 1}
    data = json.loads((tmp_path / "sounds.json").read_text())
    assert data["classifier"] == "apple-soundanalysis-v1" and data["kinds"] == list(snd.KIND_ORDER)
    assert [e["type"] for e in data["events"]] == ["laugh", "cheer"]
    assert np.load(tmp_path / "sounds.npy").shape == (6, 4)


def test_stage_sounds_reports_helper_failure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    exe = _fake_helper(tmp_path, [], code=1)
    monkeypatch.setattr(stages, "sound_helper", lambda: exe)
    vod: Any = SimpleNamespace(duration_s=6.0)
    with pytest.raises(RuntimeError, match="ca-sound failed: boom"):
        stages.stage_sounds(StageContext(vod=vod, dir=tmp_path, params={}, stage="sounds"))


def _with_sounds(tmp_path: Path, laugh_at: list[int], dur: float = 120.0) -> IndexView:
    view = make_index(tmp_path, tmp_path / "vod.mp4", dur=dur)
    rows = [row(float(t) + h, laughter=0.9) for t in laugh_at for h in (0.0, 0.5, 1.0, 1.5)]
    np.save(view.dir / "sounds.npy", snd.per_second(rows, dur).astype(np.float16))
    (view.dir / "sounds.json").write_text(json.dumps({"events": snd.events(rows)}))
    return IndexView(view.dir)


def test_tier0_ranks_the_laugh_first(tmp_path: Path) -> None:
    view = _with_sounds(tmp_path, [95])
    sig, _ = per_second_signals(view)
    assert set(SOUND_WEIGHTS) <= set(sig)
    assert sig["laugh"][95] == pytest.approx(0.9, abs=0.01) and sig["laugh"][10] == 0

    def rank(**w: float) -> int:
        cands = find_candidates(view, k=4, min_len=10, max_len=30, weights=w)
        return next((c.rank for c in cands if c.start <= 95 <= c.end), 99)

    assert rank() < rank(**{k: 0.0 for k in SOUND_WEIGHTS})  # the laugh lifts its window
    hit = next(c for c in find_candidates(view, k=4, min_len=10, max_len=30) if c.start <= 95 <= c.end)
    assert hit.signals["laugh"] > 0


def test_no_sounds_stage_changes_nothing(tmp_path: Path) -> None:
    view = make_index(tmp_path, tmp_path / "vod.mp4", dur=120.0)
    sig, _ = per_second_signals(view)
    assert all(float(sig[k].sum()) == 0 for k in SOUND_WEIGHTS)
    assert view.sound_events == [] and view.sounds is None
    assert "laughs and screams" not in sources(view)


def test_sound_badges(tmp_path: Path) -> None:
    view = _with_sounds(tmp_path, [20, 30])
    assert _sound_badges(view, (10.0, 40.0)) == [{"icon": "laugh", "label": "Laughing ×2"}]
    assert _sound_badges(view, (25.0, 29.0)) == []
    assert sources(view)[0] == "laughs and screams"


@pytest.mark.skipif(shutil.which("swiftc") is None or sys.platform != "darwin", reason="needs swiftc on macOS")
@pytest.mark.integration
def test_real_classifier_hears_a_tone_as_not_laughter(tmp_path: Path) -> None:
    import subprocess

    wav = tmp_path / "tone.wav"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=f=440:d=3", "-ar", "16000", str(wav)], check=True
    )
    out = subprocess.run([str(stages.sound_helper()), str(wav)], capture_output=True, text=True, check=True)
    rows = [json.loads(x) for x in out.stdout.splitlines()]
    assert len(rows) >= 4
    assert not snd.events(rows)
