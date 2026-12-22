# pyright: reportPrivateUsage=false, reportUnknownLambdaType=false, reportUnknownMemberType=false
"""ADR 0025: Learn Style (M4.4): measure a preset's references, update it, write style notes and a report."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from engine.cli import main as cli_main
from styles import learn as ln
from styles import notes as nt
from styles.measure import measure as me
from styles.measure import repeats as rp
from styles.store import PresetStore
from tests.test_measure import _speechy, measurement


@pytest.fixture
def store(tmp_path: Path) -> PresetStore:
    return PresetStore(tmp_path / "styles")


def _refs(store: PresetStore, tmp_path: Path, n: int) -> list[Path]:
    store.create("Creator")
    vids: list[Path] = []
    for k in range(n):
        v = tmp_path / f"clip{k}.mp4"
        v.write_bytes(b"x")
        store.add_ref("creator", str(v))
        vids.append(v)
    store.add_ref("creator", "https://www.youtube.com/watch?v=abc")
    return vids


def _fake_measure(tmp_path: Path, bad: str | None = None) -> Any:
    def measure_reference(video: Path, work: Path, progress: Any = None) -> dict[str, Any]:
        if video.name == bad:
            raise RuntimeError("no video stream")
        if progress is not None:
            progress("zoom", 0.5)
        k = int(video.stem[-1])
        return {
            **measurement(zoom={"per_min": 3.6 + 0.1 * k}, pacing={"per_min": [1.0, 6.0, 12.0][k % 3]}),
            "inserts": {"per_min": 0.0, "items": []},
            "video": str(video),
            "index": str(tmp_path / "idx" / video.stem),
        }

    return measure_reference


def test_learn_updates_the_preset_and_writes_notes_and_report(
    store: PresetStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _refs(store, tmp_path, 3)
    monkeypatch.setattr(me, "measure_reference", _fake_measure(tmp_path, bad="clip2.mp4"))
    stages: list[str] = []
    fetched: list[str] = []

    def fetch(url: str, progress: Any) -> Path:
        fetched.append(url)
        progress(1.0)
        video = tmp_path / "dl" / "clip9.mp4"
        video.parent.mkdir(exist_ok=True)
        video.write_bytes(b"\0")
        return video

    out = ln.learn(store, "creator", tmp_path / "work", progress=lambda s, f: stages.append(s), fetch_link=fetch)
    assert out["measured"] == 3 and out["of"] == 4 and fetched == ["https://www.youtube.com/watch?v=abc"]
    assert stages[0] == "download"
    assert stages[-1] == "done" and "notes" in stages and any(s.startswith("measure:") for s in stages)
    pack = store.pack("creator")
    assert pack.zoom.style == "punch" and pack.zoom.punch_scale == 1.25 and pack.format.aspect == "1:1"
    style = json.loads((store.folder("creator") / "style.json").read_text())
    assert style["provenance"]["zoom.punch_scale"] == "measured"
    refs = {r["value"].rsplit("/", 1)[-1]: r for r in store.refs("creator")["refs"]}
    assert refs["clip0.mp4"]["status"] == "measured" and refs["clip0.mp4"]["summary"]["captions"] is True
    assert refs["clip2.mp4"]["status"] == "failed" and "no video stream" in refs["clip2.mp4"]["error"]
    assert refs["watch?v=abc"]["status"] == "measured"  # downloaded, then measured like a file
    learning = store.get("creator")["learning"]
    assert learning["references"] == 3 and "zoom.punch_scale" in learning["signature"]
    assert "pacing.per_min" not in learning["signature"]  # 1 vs 6 cuts a minute
    folder = store.folder("creator")
    md = (folder / "style.md").read_text()
    assert len(md.split()) <= nt.MAX_WORDS and "Punch zooms to 1.25×" in md and "Always." in md
    page = (folder / "report.html").read_text()
    assert "zoom.punch_scale" in page and "<pre>" in page and "http" not in page.split("<body>")[1]
    assert store.get("creator")["report"] == str(folder / "report.html")


def test_learn_needs_a_measurable_reference(store: PresetStore, tmp_path: Path) -> None:
    store.create("Links")
    store.add_ref("links", "https://www.youtube.com/watch?v=abc")

    def fails(url: str, progress: Any) -> Path:
        raise RuntimeError("that video needs a login; save it and add the file instead")

    with pytest.raises(ValueError, match="no reference could be measured"):
        ln.learn(store, "links", tmp_path / "work", fetch_link=fails)
    ref = store.refs("links")["refs"][0]
    assert ref["status"] == "failed" and "needs a login" in ref["error"]
    with pytest.raises(ValueError, match="built-in"):
        ln.learn(store, "shorts_9x16", tmp_path / "work")


def test_learn_cancels_between_references(store: PresetStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _refs(store, tmp_path, 2)
    monkeypatch.setattr(me, "measure_reference", _fake_measure(tmp_path))
    with pytest.raises(InterruptedError):
        ln.learn(store, "creator", tmp_path / "work", cancelled=lambda: True)


def test_model_notes_kept_only_when_they_keep_the_numbers(store: PresetStore) -> None:
    pack = store.pack("shorts_9x16")
    agg = me.aggregate([measurement(), measurement()])
    base = nt.template_notes(pack, agg)

    def router(text: str) -> Any:
        return SimpleNamespace(run=lambda task, inputs: SimpleNamespace(value=SimpleNamespace(text=text)))

    good = base.replace("is what every reference does", "is what they all do")
    assert good != base
    assert nt.style_notes(pack, agg, router(good)) == good.strip() + "\n"
    assert nt.style_notes(pack, agg, router(base + "\nZoom to 3.7× often.")) == base  # a number it made up
    assert nt.style_notes(pack, agg, router("word " * 500)) == base
    assert nt.check_notes("cut at 0.8 s", "cut at 0.8 s") == []
    garbled = nt.check_notes("Punch zooms to 1.25°, 33°", "Punch zooms to 1.25×, 33%")  # a model swapped units
    assert garbled and "°" in garbled[0]


def test_compact_keeps_events_and_filler_away_from_them() -> None:
    sr = rp.SR
    x = np.arange(60 * sr, dtype=np.float32)  # the sample index, to see where pieces came from
    y, new_t = ln.compact(x, [10.0, 40.0])
    pad = int(ln.COMPACT_PAD_S * sr)
    assert new_t == [pad / sr, 3 * pad / sr]
    assert y[int(new_t[0] * sr)] == 10 * sr and y[int(new_t[1] * sr)] == 40 * sr
    filler = y[4 * pad :]
    assert len(filler) == 2 * int(ln.FILLER_S * sr)
    assert all(min(abs(v / sr - t) for t in (10.0, 40.0)) > 1.3 for v in filler[:: sr // 10])
    short, t2 = ln.compact(x[: 2 * sr], [1.9])  # an event near the end is padded, not cut short
    assert len(short) >= 2 * pad and t2 == [pad / sr]


def _wav(path: Path, x: np.ndarray) -> Path:
    pcm = (np.clip(x, -1, 1) * 32767).astype("<i2").tobytes()
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "s16le", "-ar", str(rp.SR), "-ac", "1", "-i", "-", str(path)],
        input=pcm,
        check=True,
    )
    return path


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")
def test_pooled_effects_find_the_creators_whoosh_across_clips(tmp_path: Path) -> None:
    from passes.context import builtin_sfx

    fx = rp.load_audio(builtin_sfx("whoosh"))
    vids: list[Path] = []
    times: list[list[float]] = []
    rng = np.random.default_rng(3)
    for k in range(3):
        x = _speechy(30.0, 40 + k)
        ts = [5.0, 13.0, 21.0]
        for t in ts:
            i = int((t + rng.uniform(-0.03, 0.03)) * rp.SR)
            x[i : i + len(fx)] += 0.5 * fx[: len(x) - i]
        vids.append(_wav(tmp_path / f"c{k}.wav", x))
        times.append(ts)
    out = ln.pooled_effects(vids, times)
    assert out is not None and out["pooled"] == 9 and out["share"] >= 0.75
    assert out["asset"] == "whoosh" and len(out["hits"]) == 3
    assert ln.pooled_effects(vids[:1], times[:1]) is None  # one reference: its own reading stands
    agg: dict[str, Any] = {"triggers.sfx": {"median": 0.0, "n": 3}}
    ln._apply_pooled(agg, out, None)
    assert agg["triggers.sfx"]["median"] == out["share"] and agg["audio.sfx.repeated.asset"] == "whoosh"


def test_cli_learn(store: PresetStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: Any) -> None:
    _refs(store, tmp_path, 2)
    monkeypatch.setattr(me, "measure_reference", _fake_measure(tmp_path))
    args = ["learn", "creator", "--dir", str(tmp_path / "styles"), "--work", str(tmp_path / "w"), "--no-ai"]
    assert cli_main([*args, "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["measured"] == 2 and out["patch"]["zoom"]["style"] == "punch"
    assert cli_main(["learn", "nope", "--dir", str(tmp_path / "styles"), "--no-ai"]) == 1
