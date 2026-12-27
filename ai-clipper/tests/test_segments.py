"""M3.4 Segments mode: detected activities, Twitch markers, pasted timestamps and search by description."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from engine.client import DaemonClient, RpcCallError
from engine.daemon import Daemon
from engine.panel_api import build_handler, register, validate_build
from engine.policy import EnginePolicy
from engine.segments import (
    _related,  # pyright: ignore[reportPrivateUsage]
    detected,
    find,
    find_many,
    from_markers,
    from_timestamps,
    list_segments,
    parse_clock,
    stem,
)
from engine.settings import Settings
from engine.worker import JobContext
from index.view import IndexView
from tests.test_engine_daemon import daemon as daemon  # pyright: ignore[reportUnusedImport]

from .test_passes import make_index

DUR = 3600.0


def _view(tmp_path: Path) -> IndexView:
    view = make_index(tmp_path, tmp_path / "vod.mp4", dur=DUR)
    (view.dir / "transcript.json").unlink()  # Find reads the timeline text when there is no transcript
    ctx = view.dir / "context"
    ctx.mkdir()
    segs = [
        {"id": 0, "start": 0, "end": 300, "activity": "setup", "game": "", "title": "Getting the stream ready"},
        {"id": 1, "start": 300, "end": 1500, "activity": "gameplay", "game": "Valorant", "title": "Ranked games"},
        {"id": 2, "start": 1500, "end": 2100, "activity": "gameplay", "game": "Valorant", "title": "Clutch rounds"},
        {"id": 3, "start": 2100, "end": 3600, "activity": "just_chatting", "game": "", "title": "Internship talk"},
    ]
    acts = [
        {"activity": "setup", "game": "", "start": 0, "end": 300, "segments": [0]},
        {"activity": "gameplay", "game": "Valorant", "start": 300, "end": 2100, "segments": [1, 2]},
        {"activity": "just_chatting", "game": "", "start": 2100, "end": 3600, "segments": [3]},
    ]
    (ctx / "segments.json").write_text(json.dumps({"segments": segs, "activities": acts}))
    rows: list[dict[str, Any]] = []
    for i in range(int(DUR // 20)):
        t = i * 20.0
        text = "so yeah anyway what do you think"
        if 2400 <= t < 2520:
            text = "the riot internship interview was about systems design and the internship offer"
        elif 900 <= t < 960:
            text = "that ace on haven was insane"
        rows.append({"start": t, "end": t + 20, "text": text, **({"ocr": ["HAVEN"]} if 900 <= t < 960 else {})})
    (ctx / "timeline.json").write_text(json.dumps({"windows": rows, "duration": DUR}))
    return view


def test_parse_clock_and_timestamps() -> None:
    assert parse_clock("1:02:03") == 3723 and parse_clock("2:17") == 137
    text = "Chapters\n0:00 Intro\n[12:30] - Ranked with friends\n1:05:12 R6 siege\n  45:00: Chatting\n2:00:00 too late"
    segs = from_timestamps(text, DUR)
    starts = [s["start"] for s in segs]
    assert starts == [0, 750, 2700]  # 1:05:12 and 2:00:00 are past the end of the hour-long VOD
    assert segs[-1]["end"] == DUR and segs[0]["end"] == 750
    assert [s["title"] for s in segs] == ["Intro", "Ranked with friends", "Chatting"]
    with pytest.raises(ValueError):
        from_timestamps("no times here", DUR)


def test_detected_and_markers(tmp_path: Path) -> None:
    view = _view(tmp_path)
    d = detected(view)
    assert [(s["start"], s["end"], s["activity"], s["title"]) for s in d] == [
        (0, 300, "setup", "Getting the stream ready"),
        (300, 2100, "gameplay", "Valorant"),
        (2100, 3600, "just_chatting", "Internship talk"),
    ]
    assert from_markers(view) == []
    (view.dir / "twitch.json").write_text(
        json.dumps({"markers": [{"t": 1200, "text": "ace"}, {"t": 30, "text": ""}, {"t": 1230, "text": "x"}]})
    )
    m = from_markers(view)
    assert [(s["start"], s["end"], s["title"]) for s in m] == [(30, 1200, "From marker 1"), (1230, DUR, "x")]


def test_find_by_description_grows_to_the_segment(tmp_path: Path) -> None:
    view = _view(tmp_path)
    hits = find(view, "the part where we talk about the Riot internship")
    assert hits[0]["start"] == 2100 and hits[0]["end"] == 3600 and hits[0]["title"] == "Internship talk"
    assert 2400 <= hits[0]["hit"] < 2520
    ace = find(view, "ace on Haven")[0]
    assert (ace["start"], ace["end"]) == (300, 1500)
    assert find(view, "basketball tournament") == []
    with pytest.raises(ValueError):
        find(view, "the a an")
    with pytest.raises(ValueError):
        list_segments(view, "magic")


def _second_view(tmp_path: Path) -> IndexView:
    """Another stream: mostly filler, with a door dash story at 40:00 and one passing internship mention."""
    d = tmp_path / "b"
    d.mkdir()
    view = _view(d)
    rows: list[dict[str, Any]] = []
    for i in range(int(DUR // 20)):
        t = i * 20.0
        text = "chat what are we doing today"
        if 2400 <= t < 2480:
            text = "my door dash driver ate the fries and the door dash support said nothing"
        elif t == 600:
            text = "i might apply for an internship"
        rows.append({"start": t, "end": t + 20, "text": text})
    (view.dir / "context" / "timeline.json").write_text(json.dumps({"windows": rows, "duration": DUR}))
    return view


def test_find_many_ranks_hits_across_vods_on_one_scale(tmp_path: Path) -> None:
    a = tmp_path / "a"
    a.mkdir()
    va, vb = _view(a), _second_view(tmp_path)
    dash = find_many([va, vb], "the door dash story")
    assert dash[0]["view"] == 1 and 2400 <= dash[0]["hit"] < 2480
    intern = find_many([va, vb], "talking about the riot internship")
    assert intern[0]["view"] == 0 and intern[0]["title"] == "Internship talk"  # the long talk beats a passing mention
    # one VOD: exactly what find gives
    one = find_many([va], "the part where we talk about the Riot internship")
    assert [{k: v for k, v in h.items() if k != "view"} for h in one] == find(
        va, "the part where we talk about the Riot internship"
    )


def test_build_accepts_longform_title_and_kind() -> None:
    p = {"vod": "x", "window": [300, 2100], "presets": ["longform_16x9"], "title": " Valorant ", "kind": "gameplay"}
    out = validate_build(p)
    assert out["title"] == "Valorant" and out["kind"] == "gameplay" and out["presets"] == ["longform_16x9"]
    with pytest.raises(ValueError):
        validate_build({**p, "kind": "../x"})


def test_segments_over_rpc_and_longform_build_job(
    tmp_path: Path, daemon: Daemon, monkeypatch: pytest.MonkeyPatch
) -> None:
    import shutil

    import engine.build as eb

    engine = daemon.engine
    register(daemon, engine, policy=EnginePolicy(Settings(engine.root), apply_background=lambda on: True))
    src = _view(tmp_path)
    dest = engine.root / "index" / ("f" * 16)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src.dir, dest)
    with DaemonClient(daemon.port, daemon.token) as c:
        out = c.call("segments.list", {"vod": "f" * 16, "source": "detected"})
        assert out["vod_hash"] == "f" * 16 and len(out["segments"]) == 3
        hits = c.call("segments.list", {"vod": "f" * 16, "source": "find", "text": "riot internship"})
        assert hits["segments"][0]["snippet"].startswith("the riot internship")
        with pytest.raises(RpcCallError, match="no timestamps"):
            c.call("segments.list", {"vod": "f" * 16, "source": "timestamps", "text": "hello"})
    seen: dict[str, Any] = {}

    def fake_build(view: Any, **kw: Any) -> list[eb.BuildResult]:
        seen.update(kw)
        return []

    monkeypatch.setattr(eb, "build", fake_build)
    settings = Settings(engine.root)
    settings.patch({"folders": {"library": str(tmp_path / "lib")}})
    p = validate_build(
        {"vod": "f" * 16, "window": [300, 2100], "presets": ["longform_16x9"], "title": "Valorant", "kind": "gameplay"}
    )
    job = engine.queue.submit("build", p)
    claimed = engine.queue.claim_next("w", ["build"])
    assert claimed is not None and claimed.id == job.id
    build_handler(engine, settings)(JobContext(engine.queue, claimed, "w"))
    assert seen["presets"] == ["longform_16x9"] and seen["window"] == (300.0, 2100.0)
    assert seen["label"] == {"title": "Valorant"} and seen["kind"] == "gameplay"
    assert seen["library"] == tmp_path / "lib"


def test_stemming_matches_word_forms_the_streamer_uses() -> None:
    assert [stem(w) for w in ("internships", "interns", "skins", "abilities", "playing", "boss", "Riot's")] == [
        "internship", "intern", "skin", "ability", "play", "boss", "riot",
    ]  # fmt: skip
    vocab = {"opera", "intern", "internship", "chrome", "gam"}
    assert _related("operagx", vocab) == {"opera"}
    assert _related("internship", vocab) == {"intern", "internship"}
    assert _related("ram", vocab) == set()
