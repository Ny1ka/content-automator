"""A saved Twitch chat, added to a message: it goes to the job that reads that stream. And who to give credit to."""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

from chat import answer
from edit_ir import MediaInsert, Provenance, Range
from engine.build import credits, write_credits
from engine.edit import validate as validate_edit
from engine.moments import validate as validate_clips
from eval.polish_fixture import ir as fixture_ir
from index.vod import vod_hash
from tests.test_chat_service import Chat
from tests.test_chat_service import chat as chat  # the fixture
from twitch.chat import ChatUnreadable, is_chat, read_chat


@pytest.fixture
def replay(tmp_path: Path) -> Path:
    f = tmp_path / "vod 2241 chat.json"
    f.write_text(json.dumps({"streamer": {"name": "me"}, "comments": [{"content_offset_seconds": 3.0, "message": {}}]}))
    return f


def test_it_goes_to_the_job_that_reads_the_stream(chat: Chat, replay: Path) -> None:
    vod = str(chat.vod("2026-12-28 21-04-11.mkv"))
    t = chat.send("make a short of my best moment", footage=[vod], refs=[str(replay)])
    [job] = chat.jobs()
    assert job.params["chat_path"] == str(replay) and "refs" not in job.params  # it isn't a style to copy
    files = chat.parts(t, "files", role="user")[0]["files"]
    assert {(f["name"], f["meta"]) for f in files if f["ref"]} == {(replay.name, "Chat from this stream")}


def test_reading_a_stream_again_with_its_chat(chat: Chat, replay: Path) -> None:
    vod = str(chat.vod("2026-12-28 21-04-11.mkv"))
    chat.send("read this", footage=[vod], refs=[str(replay)])
    [job] = chat.jobs("index")
    assert job.params["chat_path"] == str(replay)


def test_with_several_streams_nobody_knows_whose_it_is(chat: Chat, replay: Path) -> None:
    vods = [str(chat.vod(f"2026-12-2{i} 21-04-11.mkv")) for i in (7, 8)]
    chat.send("make a short of my best moment", footage=vods, refs=[str(replay)])
    assert "chat_path" not in chat.jobs()[0].params
    for check in (validate_clips, lambda p: validate_edit({**p, "guidance": "x"}, [])):  # pyright: ignore[reportUnknownLambdaType, reportUnknownArgumentType, reportUnknownVariableType]
        with pytest.raises(ValueError, match="belongs to one video"):
            check({"footage": vods, "chat_path": str(replay)})


@pytest.mark.parametrize("text", ['{"window": 3}', "hello", "", "[1, 2]"])
def test_another_kind_of_file_is_said_and_nothing_starts(chat: Chat, tmp_path: Path, text: str) -> None:
    f = tmp_path / "settings.json"
    f.write_text(text)
    vod = str(chat.vod("2026-12-28 21-04-11.mkv"))
    t = chat.send("make a short of my best moment", footage=[vod], refs=[str(f)])
    assert not chat.jobs() and "settings.json isn't a saved Twitch chat" in chat.says(t)[-1]


def test_what_a_saved_chat_looks_like(tmp_path: Path, replay: Path) -> None:
    lines = tmp_path / "chat.jsonl"
    lines.write_text('{"t": 1.5, "user": "a", "text": "LUL"}\n')
    assert is_chat(replay) and is_chat(lines) and not is_chat(tmp_path / "gone.json")


def test_who_to_name_is_said_and_saved_with_the_video(tmp_path: Path) -> None:
    ir = fixture_ir()
    assert credits(ir) == [] and write_credits(ir, tmp_path / "a.mp4") is None

    def picture(n: int, who: str | None, license: str | None) -> MediaInsert:
        at, by = Range(start=n * 60, duration=30), Provenance(pass_name="test")
        return MediaInsert(
            id=f"media_{n}", record=at, provenance=by, asset="/x.png", source="commons", license=license, credit=who
        )

    ir = ir.model_copy(
        update={"items": [*ir.items, picture(1, "Ann, CC BY 4.0", "CC BY 4.0"), picture(2, "Zed", "own")]}
    )
    f = write_credits(ir, tmp_path / "a.mp4")
    assert f is not None and f == tmp_path / "a.credits.txt"
    assert "- Ann, CC BY 4.0" in f.read_text() and "Zed" not in f.read_text()

    said = "Done. When you post this, give credit to: Ann, CC BY 4.0."
    assert answer.done({"deliverables": [{"credits": credits(ir)}]}) == said
    assert answer.changed({"credits": credits(ir)}, []) == said
    assert answer.credit([str(i) for i in range(7)]).endswith("0; 1; 2; 3; 4; and two more.")


def test_a_chat_thats_cut_short_or_a_pipe_isnt_one(tmp_path: Path, replay: Path) -> None:
    cut = tmp_path / "cut.json"
    cut.write_bytes(replay.read_bytes()[:-20])
    lines = tmp_path / "cut.jsonl"
    lines.write_text('{"t": 1.5, "user": "a", "text": "LUL"}\n{"t": 2.5, "us')
    pipe = tmp_path / "pipe.json"
    os.mkfifo(pipe)
    (tmp_path / "link.json").symlink_to(pipe)
    for f in (cut, lines, pipe, tmp_path / "link.json"):
        assert not is_chat(f), f.name
        with pytest.raises(ChatUnreadable):
            read_chat(f)


def _index(chat: Chat, vod: Path, error: str) -> None:
    d = chat.engine.root / "index" / vod_hash(vod)
    d.mkdir(parents=True)
    (d / "manifest.json").write_text(json.dumps({"stages": {"twitch": {"status": "failed", "error": error}}}))


@pytest.mark.parametrize("ask", ["read this", "make a short of my best moment"])
def test_a_chat_that_couldnt_be_read_is_said(chat: Chat, replay: Path, ask: str) -> None:
    vod = chat.vod("2026-12-28 21-04-11.mkv")
    t = chat.send(ask, footage=[str(vod)], refs=[str(replay)])
    _index(chat, vod, "ChatUnreadable: KeyError: 'content_offset_seconds'")
    chat.work()
    assert f"I couldn't read the chat in {replay.name}, so I left it out." in " ".join(chat.says(t))


def test_twitch_being_away_isnt_blamed_on_the_file(chat: Chat, replay: Path) -> None:
    vod = chat.vod("2026-12-28 21-04-11.mkv")
    t = chat.send("read this", footage=[str(vod)], refs=[str(replay)])
    _index(chat, vod, "URLError: no route to host")
    chat.work()
    assert "couldn't read the chat" not in " ".join(chat.says(t))


def test_a_stream_already_being_read_is_read_again_with_its_chat(chat: Chat, replay: Path) -> None:
    vod = str(chat.vod("2026-12-28 21-04-11.mkv"))
    chat.send("read this", footage=[vod])
    chat.send("read this", footage=[vod], refs=[str(replay)])
    chat.send("read this", footage=[vod], refs=[str(replay)])
    assert [j.params.get("chat_path") for j in chat.jobs("index")] == [None, str(replay)]


def test_two_jobs_never_read_one_video_at_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from engine import api

    vod = tmp_path / "a.mp4"
    vod.write_bytes(b"x" * 100)
    inside, most, waited = [0], [0], threading.Event()

    class Vod:
        hash = "h"

    def index_vod(*_: Any, **__: Any) -> Any:
        inside[0] += 1
        most[0] = max(most[0], inside[0])
        waited.wait(5)
        inside[0] -= 1
        return Vod(), tmp_path, {}

    monkeypatch.setattr("index.pipeline.index_vod", index_vod)

    def progress(stage: str, _f: float, _eta: float | None) -> None:
        if stage == "index:wait":
            waited.set()

    both = [threading.Thread(target=api.run_index, args=({"vod": str(vod)}, progress)) for _ in range(2)]
    for r in both:
        r.start()
    for r in both:
        r.join(10)
    assert waited.is_set() and most == [1] and inside == [0]


def test_the_names_are_saved_for_a_video_that_was_already_there(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from engine.edit import render_version

    ir = fixture_ir()
    media = MediaInsert(id="media_1", record=Range(start=60, duration=30), provenance=Provenance(pass_name="test"),
                        asset="/x.png", source="commons", license="CC BY 4.0", credit="Ann, CC BY 4.0")  # fmt: skip
    ir = ir.model_copy(update={"items": [*ir.items, media]})

    def never(*_: object, **__: object) -> None:
        raise AssertionError("it was rendered already")

    monkeypatch.setattr("compile.ffmpeg.compile_ffmpeg", never)
    video = tmp_path / ir.job / f"{ir.timeline.name}.mp4"
    video.parent.mkdir()
    video.touch()
    svc, ctx = MagicMock(), MagicMock()
    svc.store.load.return_value = ir
    ctx.job.params = {"job": ir.job, "deliverable": ir.deliverable, "version": 1}
    render_version(ctx, svc=svc, renders=tmp_path)
    assert "- Ann, CC BY 4.0" in video.with_suffix(".credits.txt").read_text()
