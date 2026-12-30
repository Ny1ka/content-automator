"""A saved Twitch chat, added to a message: it goes to the job that reads that stream. And who to give credit to."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from chat import answer
from edit_ir import MediaInsert, Provenance, Range
from engine.build import credits, write_credits
from engine.edit import validate as validate_edit
from engine.moments import validate as validate_clips
from eval.polish_fixture import ir as fixture_ir
from tests.test_chat_service import Chat
from tests.test_chat_service import chat as chat  # the fixture
from twitch.chat import is_chat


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
