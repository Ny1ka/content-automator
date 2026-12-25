"""M5.4 callbacks from the VOD: chat cards and instant replays (media/callbacks.py, pass 6, compilers)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from compile.ffmpeg import _Graph, compile_ffmpeg, insert_layers  # pyright: ignore[reportPrivateUsage]
from edit_ir import Clip, MediaInsert
from index.view import IndexView
from media.callbacks import chat_callback, replay_callback
from passes import build_short
from styles import load_pack
from styles.pack import InsertRule, InsertSpec, StylePack
from tests.test_passes import HAS_FFMPEG, make_index
from tests.test_passes import synth_vod as synth_vod  # pyright: ignore[reportUnusedImport]  # fixture

CHAT = [
    {"t": 1.0, "user": "Spam_Bot", "text": "check out www.example.com for free stuff"},
    {"t": 2.0, "user": "ninja_fan99", "text": "is this the best map ever?"},
    {"t": 2.4, "user": "quiet_one", "text": "hello"},
]


def _chat_view(tmp_path: Path, chat: list[dict[str, Any]], shots: list[list[float]] | None = None) -> IndexView:
    d = tmp_path / "idx"
    d.mkdir(parents=True, exist_ok=True)
    (d / "chat_messages.jsonl").write_text("".join(json.dumps(m) + "\n" for m in chat))
    if shots is not None:
        (d / "shots.json").write_text(json.dumps({"shots": [{"start": a, "end": b} for a, b in shots]}))
    return IndexView(d)


def test_chat_callback_reads_names_and_words(tmp_path: Path) -> None:
    view = _chat_view(tmp_path, CHAT)
    got = chat_callback(view, "ninja fan says is this the best map ever", 3.0, 6.0)
    assert got is not None and got.user == "ninja_fan99" and got.confidence == 0.9
    read = chat_callback(view, "someone asked is it the best map ever", 3.0, 6.0)
    assert read is not None and read.confidence == pytest.approx(0.85)  # read out + "someone asked"
    asked = chat_callback(view, "yeah ninja I don't know", 3.0, 5.0)
    assert asked is not None and asked.confidence == 0.65  # the name, and their message is a question
    assert chat_callback(view, "quiet one is here", 3.0, 5.0) is not None
    assert chat_callback(view, "quiet one is here", 3.0, 5.0).confidence < 0.6  # pyright: ignore[reportOptionalMemberAccess]
    assert chat_callback(view, "check out example for free stuff", 3.0, 5.0) is None  # never a link
    assert chat_callback(view, "ninja fan says the best map ever", 40.0, 42.0) is None  # too long ago
    assert chat_callback(_chat_view(tmp_path / "e", []), "anything", 1.0, 2.0) is None


def test_replay_callback(tmp_path: Path) -> None:
    view = _chat_view(tmp_path, [], shots=[[0.0, 7.9], [7.9, 20.0]])
    snd = [{"type": "scream", "start": 9.5, "end": 10.0}]
    got = replay_callback(view, "oh what was that", 9.4, 1.5, sounds=snd)
    assert got is not None and got.src_end == pytest.approx(9.2) and got.src_start == pytest.approx(7.7)
    assert got.confidence == pytest.approx(0.85)  # a scream, "what was that", a cut inside the replay
    plain = replay_callback(view, "okay then", 9.4, 1.0, sounds=snd)
    assert plain is not None and plain.confidence == pytest.approx(0.6)
    assert replay_callback(view, "okay then", 3.0, 1.5, sounds=snd) is None  # no reaction near the line


SCRIPT = [(1.0, "okay let me see here"), (3.0, "ninja fan says is this the best map ever"), (8.0, "oh what was that")]


def _view(tmp_path: Path, vod: Path) -> IndexView:
    view = make_index(tmp_path, vod)
    words: list[list[Any]] = []
    for t0, sent in SCRIPT:
        t = t0
        for w in sent.split():
            words.append([w, round(t, 2), round(t + 0.3, 2), 0.95])
            t += 0.4
    (view.dir / "transcript.json").write_text(json.dumps({"words": words, "segments": []}))
    (view.dir / "sounds.json").write_text(json.dumps({"events": [{"type": "scream", "start": 9.5, "end": 10.0}]}))
    (view.dir / "chat_messages.jsonl").write_text("".join(json.dumps(m) + "\n" for m in CHAT))
    return IndexView(view.dir)


def _style() -> tuple[StylePack, Path]:
    style, folder = load_pack("shorts_9x16")
    rules = [
        InsertRule(trigger="line", media="screenshot", share=0.5, count=2),
        InsertRule(trigger="reaction", media="clip", share=0.8, count=3),
    ]
    ins = InsertSpec(enabled=True, per_min=20, min_s=1.0, max_s=2.0, placement="band", rules=rules)
    return style.model_copy(update={"inserts": ins}), folder


def test_pass6_places_a_chat_card_and_a_replay(
    tmp_path: Path, synth_vod: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CA_DATA_DIR", str(tmp_path / "data"))
    view = _view(tmp_path, synth_vod)
    style, folder = _style()
    report: dict[str, Any] = {}
    ir = build_short(view, style, folder, (0.5, 12.0), job="j", deliverable="d", media=None, report=report)
    ins = {m.source: m for m in ir.items if isinstance(m, MediaInsert)}
    card, replay = ins["chat"], ins["vod"]
    assert card.role == "callback" and card.fit == "contain" and card.background == "none" and Path(card.asset).exists()
    assert card.confidence == 0.9 and card.query and "ninja_fan99" in card.query and card.license == "own"
    assert 0 < card.placement.h < 0.3 and card.placement.y + card.placement.h <= 1
    with Image.open(card.asset) as im:
        assert im.mode == "RGBA" and im.getpixel((0, 0))[3] == 0  # pyright: ignore[reportIndexIssue,reportOptionalSubscript]
    fps = float(ir.timeline.fps)
    line_word = next(w for w in view.words if w.text == "ninja")
    assert abs(card.record.start / fps - (line_word.start - 0.5)) < 0.1  # up while the line is said
    assert replay.role == "callback" and replay.asset == str(synth_vod) and replay.fit == "cover"
    assert replay.source_in == round(7.7 * fps)  # 1.5 s ending 0.3 s before the scream at 9.5 s
    a_roll = next(c for c in ir.items if isinstance(c, Clip) and c.track == "V1")
    assert replay.crop == a_roll.crop  # only the gameplay, as the A-roll shows it
    assert replay.record.start / fps > (9.0 - 0.5)  # after the reaction, not over it


def test_compilers_crop_and_keep_cards_transparent(
    tmp_path: Path, synth_vod: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CA_DATA_DIR", str(tmp_path / "data"))
    view = _view(tmp_path, synth_vod)
    style, folder = _style()
    ir = build_short(view, style, folder, (0.5, 12.0), job="j", deliverable="d", media=None, report={})
    g = _Graph()
    insert_layers(g, ir, "v0")
    chains = "\n".join(g.chains)
    replay = next(m for m in ir.items if isinstance(m, MediaInsert) and m.source == "vod")
    if replay.crop is not None:
        assert f"crop=trunc(iw*{replay.crop.w:.6f}/2)*2" in chains
    assert "color=0x00000000" in chains and chains.count("gblur") == 0  # the card has no blurred backing
    if not HAS_FFMPEG:
        return
    out = compile_ffmpeg(ir, tmp_path / "o.mp4", work_dir=tmp_path / "w").out
    card = next(m for m in ir.items if isinstance(m, MediaInsert) and m.source == "chat")
    W, H = ir.timeline.width, ir.timeline.height  # noqa: N806
    t = (card.record.start + card.record.duration / 2) / float(ir.timeline.fps)
    png = tmp_path / "f.png"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.3f}", "-i", str(out), "-frames:v", "1", str(png)],
                   check=True)  # fmt: skip
    px = (
        Image.open(png)
        .convert("RGB")
        .getpixel((int(W * card.placement.x) + 14, int(H * (card.placement.y + card.placement.h / 2))))
    )
    assert isinstance(px, tuple) and max(px) < 70  # the card's dark bubble, in its box


@pytest.mark.skipif(not HAS_FFMPEG, reason="needs ffprobe for the replay's size")
def test_resolve_places_callbacks(tmp_path: Path, synth_vod: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from compile.resolve import compile_resolve
    from resolve_api import SPIKE_PREFIX
    from tests.test_compile_resolve import _fake_project  # pyright: ignore[reportPrivateUsage]

    monkeypatch.setenv("CA_DATA_DIR", str(tmp_path / "data"))
    view = _view(tmp_path, synth_vod)
    style, folder = _style()
    ir = build_short(view, style, folder, (0.5, 12.0), job="j", deliverable="d", media=None, report={})
    _, app = _fake_project()
    project = app.open_project(f"{SPIKE_PREFIX}-unit")
    res = compile_resolve(ir, project, work_dir=tmp_path / "w", encoder=lambda png, n, fps, out: out)  # pyright: ignore[reportUnknownLambdaType,reportUnknownArgumentType]
    tl = project.timeline(ir.timeline.name)
    assert tl is not None
    v3 = {it.custom_data()[0]: it for it in tl.items("video", 3)}
    replay = next(m for m in ir.items if isinstance(m, MediaInsert) and m.source == "vod")
    a_roll = next(c for c in ir.items if isinstance(c, Clip) and c.track == "V1")
    props = v3[replay.id].raw.props
    assert a_roll.crop is not None and a_roll.crop.w < 1  # corner cam: the A-roll is the gameplay part
    assert props["CropLeft"] or props["CropRight"]  # the replay shows the same part
    assert not any("blurred fill" in w for w in res.warnings)  # the chat card needs none
