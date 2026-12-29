"""Clips to pick from, and questions about a stream (docs/CHAT_UI_SPEC.md §5, §6 and §8), over real methods and a
small made-up stream. Reading a video and building an edit are faked; finding, ranking and answering aren't."""

# pyright: reportUnknownMemberType=false
from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from chat.clips import which
from chat.stream import topic
from engine.detect import keep, load, save_new
from engine.edit import picked_moments, validate
from engine.moments import clip_file, rank
from engine.worker import JobContext
from eval.polish_fixture import ir as fixture_ir
from index.recorded import behind, recording
from index.view import IndexView
from index.vod import vod_hash

from .test_chat_changes import Edit
from .test_chat_service import Chat
from .test_chat_service import chat as chat  # the fixture

HOUR = 3600.0
# (when, what's said there)
SAID = [
    (300.0, "so I applied for the Riot internship last year and they never wrote back"),
    (900.0, "that knight sacrifice was the worst move of my life"),
    (1500.0, "no way he actually missed that shot"),
    (2100.0, "okay let's order some food before the next match"),
    (2700.0, "I can't believe the smoke alarm went off again"),
    (3300.0, "thanks for the raid everybody welcome in"),
]
LOUD = [(905.0, 14.0), (1504.0, 11.0), (2705.0, 9.0), (3305.0, 7.0), (2103.0, 5.0), (303.0, 3.0)]
PARTS = [(0.0, 1200.0, "Chess with viewers", "Chess"), (1200.0, 2400.0, "Ranked match", "Valorant"),
         (2400.0, HOUR, "Just talking", "")]  # fmt: skip


def stream(
    root: Path, video: Path, said: list[tuple[float, str]] = SAID, loud: list[tuple[float, float]] = LOUD
) -> Path:
    """What reading `video` leaves on disk."""
    d = root / "index" / vod_hash(video)
    (d / "context").mkdir(parents=True)
    words: list[list[Any]] = []
    for at, line in said:
        words += [[w, at + i * 0.4, at + i * 0.4 + 0.3, 0.9] for i, w in enumerate(line.split())]
    spoken = [[at, at + 8, line] for at, line in said]
    windows: list[dict[str, Any]] = [
        {"i": i, "start": i * 20.0, "end": i * 20.0 + 20, "text": "", "ocr": []} for i in range(int(HOUR / 20))
    ]
    parts = [{"id": i, "start": a, "end": b, "title": t, "activity": "gameplay" if g else "just_chatting", "game": g}
             for i, (a, b, t, g) in enumerate(PARTS)]  # fmt: skip
    acts = [{**{k: p[k] for k in ("start", "end", "activity", "game")}, "segments": [p["id"]]} for p in parts]
    stages: dict[str, Any] = {"context": {}, "vision": {}}
    vod: dict[str, Any] = {"hash": d.name, "path": str(video), "duration_s": HOUR}
    write: dict[str, Any] = {
        "manifest.json": {"vod": vod, "stages": stages},
        "transcript.json": {"words": words, "segments": spoken},
        "audio_events.json": {"events": [{"start": t, "end": t + 2, "delta_lu": x} for t, x in loud], "onsets": []},
        "context/timeline.json": {"windows": windows},
        "context/segments.json": {"segments": parts, "activities": acts},
    }
    np.save(d / "loudness_m.npy", np.full(int(HOUR * 10), -20.0, dtype=np.float32))
    for name, body in write.items():
        (d / name).write_text(json.dumps(body))
    return d


@pytest.fixture
def night(chat: Chat, monkeypatch: pytest.MonkeyPatch) -> Chat:
    """Last night's stream, already read."""

    def already_read(*_: Any, **__: Any) -> dict[str, Any]:
        return {}

    def picture(*_: Any, **__: Any) -> str:
        return "data:image/jpeg;base64,AA"

    stream(chat.engine.root, chat.vod("2026-12-20 21-04-11.mp4"))
    monkeypatch.setattr("engine.api.run_index", already_read)
    monkeypatch.setattr("engine.detect.thumbnail", picture)
    return chat


def cards(c: Chat, t: str) -> list[dict[str, Any]]:
    return c.parts(t, "clips")[-1]["clips"]


def built(c: Chat, ctx: JobContext) -> dict[str, Any]:
    """An edit for every clip that was picked."""
    out = c.finished(ctx)
    [d] = out["deliverables"]
    rows = [{**d, "title": w["title"], "footage": w["footage"], "moment": {"start": w["start"], "end": w["end"]}}
            for w in ctx.job.params["windows"]]  # fmt: skip
    return {**out, "deliverables": rows, "alternatives": []}


# ------------------------------------------------------------------ finding


def test_the_best_clips_from_last_night(night: Chat) -> None:
    t = night.send("find my best clips from last night")
    assert night.says(t) == ["I'll look through last night's stream for the moments that stand out."]
    night.work()
    assert night.says(t)[-1] == "Six moments stood out. Here are the best four. Pick the ones you want."
    four = cards(night, t)
    assert [c["picked"] for c in four] == [True, True, False, False]
    assert all(c["thumbnail"] and c["duration"] and c["title"] for c in four)
    assert four[0]["why"] == "25:00 · A loud reaction, you said “no way”"


def test_more_shows_the_next_four(night: Chat) -> None:
    t = night.send("find my best clips from last night")
    night.work()
    first = {c["key"] for c in cards(night, t)}
    messages = night.call("chat.get", id=t)["messages"]
    assert night.parts(t, "clips")[0]["more"]
    night.call("chat.act", message=messages[-1]["id"], action="more")
    assert [p["more"] for p in night.parts(t, "clips")] == [False, False]
    night.call("chat.act", message=messages[-1]["id"], action="more")  # pressed on cards that aren't the last
    assert len(night.parts(t, "clips")) == 2
    second = cards(night, t)
    assert len(second) == 2 and not first & {c["key"] for c in second} and not any(c["picked"] for c in second)
    assert night.says(t)[-1] == "Here are two more. That's all of them."
    night.send("more", t)
    assert night.says(t)[-1].startswith("That's all of them.")
    assert len(night.jobs("chat.clips")) == 1  # looked once


def test_clips_about_something_and_saying_so_when_there_are_none(night: Chat) -> None:
    t = night.send("show me clips where the smoke alarm goes off")
    night.work()
    assert night.says(t)[-1] == "One moment fits."
    assert "45:" in cards(night, t)[0]["why"] or "44:" in cards(night, t)[0]["why"]
    t = night.send("show me clips where I talk about lasagna")
    night.work()
    assert night.says(t)[-1] == "I couldn't find where you talk about lasagna in last night's stream."
    assert not night.parts(t, "clips")
    [offer] = [p["suggest"] for p in night.parts(t) if p.get("suggest")]
    night.send(offer[0], t)
    night.work()
    assert cards(night, t)


def test_several_streams_are_ranked_together_and_say_which(night: Chat) -> None:
    other = night.vod("2026-12-18 20-00-00.mp4")
    stream(night.engine.root, other, [(600.0, "what a ridiculous goal")], [(603.0, 40.0)])
    t = night.send("best clips from my last 2 streams")
    night.work()
    whys = [c["why"] for c in cards(night, t)]
    assert all(w.startswith(("Dec 18, ", "Dec 20, ")) for w in whys)


# ------------------------------------------------------------------ picking and building


def test_picking_and_building_them_together(night: Chat) -> None:
    night.result = lambda ctx: built(night, ctx)
    t = night.send("find my best clips from last night")
    night.work()
    m = night.call("chat.get", id=t)["messages"][-1]["id"]
    four = cards(night, t)
    night.call("chat.act", message=m, action="pick", args={"key": four[1]["key"], "on": False})
    night.call("chat.act", message=m, action="pick", args={"key": four[2]["key"], "on": True})
    assert [c["picked"] for c in cards(night, t)] == [True, False, True, False]
    kept = night.call("clips.list", vod=four[2]["vod"])["clips"]
    assert next(c for c in kept if c["id"] == four[2]["id"])["status"] == "approved"
    night.call("chat.act", message=m, action="build")
    assert night.says(t)[-1] == "Two vertical shorts, edited just the way you described it."
    [job] = night.jobs()
    assert [w["title"] for w in job.params["windows"]] == [four[0]["title"], four[2]["title"]]
    assert not any(c["picked"] for c in cards(night, t))  # pressed twice, it doesn't make them twice
    night.call("chat.act", message=m, action="build")
    assert len(night.jobs()) == 1
    night.work()
    assert night.says(t)[-1] == "Done. Here are two."
    assert len(night.parts(t, "result")) == 2
    assert [c["made"] for c in cards(night, t)] == [True, False, True, False]
    night.send("build the last one too", t)  # the cards are still there
    assert [w["title"] for w in night.jobs()[-1].params["windows"]] == [four[3]["title"]]


def test_one_of_several_edits_by_number(night: Chat) -> None:
    """ "make the second one shorter" is about the second video, not the one that happens to be open."""

    def two(ctx: JobContext) -> dict[str, Any]:
        out = built(night, ctx)
        second = fixture_ir().model_copy(update={"deliverable": "second"})
        if not night.svc.facts.store.versions(second.job, "second"):
            night.svc.facts.store.save(second, {"request": "build", "preset": "shorts_9x16", "window": [900, 930]})
        out["deliverables"][1]["name"] = "second"
        return out

    night.result = two
    t = night.send("find my best clips from last night")
    night.work()
    night.send("build the first two", t)
    night.work()
    assert night.call("chat.get", id=t)["current"]["deliverable"] == fixture_ir().deliverable
    night.send("bigger captions in the second one", t)
    assert night.call("chat.get", id=t)["current"]["deliverable"] == "second"
    assert night.parts(t, "plan")
    night.send("how long is the first one?", t)
    assert night.call("chat.get", id=t)["current"]["deliverable"] == fixture_ir().deliverable
    assert len(night.jobs()) == 1  # talking about them didn't make them again


def test_building_in_words(night: Chat) -> None:
    t = night.send("find my best clips from last night")
    night.work()
    four = cards(night, t)
    night.send("build the first three as square ones with big captions", t)
    p = night.jobs()[-1].params
    assert [w["title"] for w in p["windows"]] == [c["title"] for c in four[:3]]
    assert p["guidance"].startswith("a square short") and "captions bigger" in p["guidance"]


CARDS = [{"vod": "a", "id": str(i), "title": x} for i, x in enumerate(
    ("The mid rush", "Losing the pistol round", "Stalemate again", "A guess from one bollard"))]  # fmt: skip


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("build the first two", [0, 1]),
        ("ok ship the ones I ticked", [2]),
        ("build them", [2]),
        ("make all four", [0, 1, 2, 3]),
        ("the mid rush and the pistol round please", [0, 1]),
        ("leave the stalemate one out and render the rest", [0, 1, 3]),
        ("the opener and the closer", [0, 3]),
        ("everything except the first one", [1, 2, 3]),
    ],
)
def test_which_clips_a_message_means(text: str, want: list[int]) -> None:
    assert [CARDS.index(c) for c in which(text, CARDS, ["a:2"])] == want


def test_build_uses_the_style_in_the_strip(night: Chat) -> None:
    t = night.send("find my best clips from last night")
    night.work()
    m = next(m["id"] for m in night.call("chat.get", id=t)["messages"] if any(p["type"] == "clips" for p in m["parts"]))
    night.call("chat.act", message=m, action="build", args={"style": "shorts_1x1"})
    assert night.jobs()[-1].params["style"] == "shorts_1x1"


def test_the_edit_job_takes_picked_clips(tmp_path: Path) -> None:
    a, b = tmp_path / "a.mp4", tmp_path / "b.mp4"
    a.touch()
    b.touch()
    row = {"footage": str(a), "start": 1, "end": 9, "title": "One"}
    p = validate({"footage": [str(a)], "windows": [row]}, [])
    assert p["windows"] == [{"footage": str(a.resolve()), "start": 1.0, "end": 9.0, "title": "One"}]
    for bad in ([], [{**row, "end": 0}], [{**row, "footage": str(b)}], [row] * 13):
        with pytest.raises(ValueError):
            validate({"footage": [str(a)], "windows": bad}, [])


# ------------------------------------------------------------------ questions


def test_when_something_came_up(night: Chat) -> None:
    t = night.send("when did I talk about Riot?")
    said = night.says(t)[-1]
    assert said.startswith("It comes up here:\n\n5:0") and "Riot internship" in said
    assert said.endswith("Want a short of it?")
    night.send("yes please", t)
    [job] = night.jobs()
    assert job.params["window"][0] < 303 < job.params["window"][1]


def test_it_never_claims_what_isnt_there(night: Chat) -> None:
    for q in ("when did I talk about lasagna?", "did I mention the chess tournament in Paris?"):
        t = night.send(q)
        assert night.says(t)[-1].startswith("I couldn't find anything about"), night.says(t)


def test_looking_further_back(night: Chat) -> None:
    for day in (12, 13, 14):
        stream(night.engine.root, night.vod(f"2026-12-{day} 20-00-00.mp4"), [(60.0, f"the lasagna number {day}")])
    t = night.send("when did I talk about lasagna last night?")
    assert night.says(t)[-1].endswith("Want me to look further back?")
    night.send("yes", t)
    assert "Dec 14, 1:0" in night.says(t)[-1]


def test_what_happened(night: Chat) -> None:
    t = night.send("what happened last night?")
    said = night.says(t)[-1]
    lines = [x for x in said.splitlines() if "  " in x]
    assert said.startswith("Five parts stood out last night:") and len(lines) == 5
    assert lines[0] == "14:55  Chess with viewers. The sound suddenly jumps there."
    assert lines == sorted(lines)  # in the order it happened


@pytest.mark.parametrize(
    ("q", "says"),
    [
        ("how long was last night's stream?", "It was 1 hour long."),
        ("what games did I play last night?", "Chess. 20 minutes."),
        ("what was I saying at 15:00 in the vod?", "Around 15:00: “that knight sacrifice was the worst move"),
        ("what happened at 2:30:00 on stream?", "That stream is 1:00:00 long, so there's nothing at 2:30:00."),
        ("how many times did I say no way on stream?", "I heard “no way” once."),
        ("where are my markers from last night's stream?", "I don't see any markers"),
    ],
)
def test_other_questions(night: Chat, q: str, says: str) -> None:
    t = night.send(q)
    assert says in night.says(t)[-1]


def test_a_stream_that_hasnt_been_read_is_offered_and_then_answered(chat: Chat) -> None:
    video = chat.vod("2026-12-20 21-04-11.mp4")
    t = chat.send("when did I talk about Riot?")
    assert chat.says(t) == [
        "I haven't read last night's stream yet, so I can't say. Reading it takes about 25 minutes. Want me to?"
    ]
    assert not chat.jobs("index")  # never on its own

    def read(ctx: JobContext) -> dict[str, Any]:
        stream(chat.engine.root, video)
        return {"vod_hash": "x"}

    chat.engine.register("index", read)
    chat.send("yes", t)
    chat.work()
    assert chat.says(t)[-1].startswith("It comes up here:")


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("when did I talk about the rent hike on Sunday?", ["rent", "hike"]),
        ("what happened last night?", []),
        ("When did I talk about Riot on Dec 20?", ["Riot"]),
        ('when did I say "not today" on Friday?', ["not", "today"]),
        ("Where was I talking about my rent going up on the morning stream?", ["rent"]),
    ],
)
def test_what_a_question_is_about(text: str, want: list[str]) -> None:
    assert topic(text) == want


def test_quoted_words_are_what_is_counted(night: Chat) -> None:
    said = [(100.0, "not today chat"), (200.0, "it's not that"), (300.0, "I said not today")]
    video = night.vod("2026-12-19 21-00-00.mp4")
    stream(night.engine.root, video, said)
    t = night.send('how many times did I say "not today" on Saturday?')
    assert night.says(t)[-1] == "I heard “not today” twice."


def test_what_was_agreed_to_is_kept_while_its_read(chat: Chat) -> None:
    video = chat.vod("2026-12-10 21-04-11.mp4")

    def read(ctx: JobContext) -> dict[str, Any]:
        stream(chat.engine.root, video)
        return {"vod_hash": "x"}

    chat.engine.register("index", read)
    t = chat.send("when did I talk about Riot on Friday?")
    assert "Use that?" in chat.says(t)[-1]
    chat.send("yes", t)
    assert "haven't read" in chat.says(t)[-1]
    chat.send("yes", t)
    chat.work()
    assert chat.says(t)[-1].startswith("It comes up here:")


def test_markers_come_from_the_link_that_was_given(night: Chat, monkeypatch: pytest.MonkeyPatch) -> None:
    start = datetime(2026, 12, 20, 21, 4, 11).timestamp()
    monkeypatch.setitem(night.daemon.methods, "twitch.stream", lambda p: {"start": start, "duration_s": HOUR})
    video = night.tmp / "vods" / "2026-12-20 21-04-11.mp4"

    def read(ctx: JobContext) -> dict[str, Any]:
        page = {"vod_id": ctx.job.params["twitch_vod"], "markers": [{"t": 700.0, "text": "the clutch"}], "offset_s": 0}
        (night.engine.root / "index" / vod_hash(video) / "twitch.json").write_text(json.dumps(page))
        return {"vod_hash": "x"}

    night.engine.register("index", read)
    t = night.send("where are my markers? https://www.twitch.tv/videos/123456")
    assert night.says(t)[-1] == "I'll get your markers from Twitch first."
    night.work()
    assert "11:40  the clutch" in night.says(t)[-1]
    kept = night.engine.root / "index" / vod_hash(video) / "twitch.json"
    old = json.loads(kept.read_text())
    del old["offset_s"]  # read before its times were made the recording's own
    kept.write_text(json.dumps(old))
    t = night.send("where are my markers? https://www.twitch.tv/videos/123456")
    assert night.says(t)[-1] == "I'll get your markers from Twitch first."


# ------------------------------------------------------------------ a link to Twitch


def test_a_twitch_link_finds_this_macs_recording(night: Chat, monkeypatch: pytest.MonkeyPatch) -> None:
    night.vod("2026-12-10 20-00-00.mp4")
    start = datetime(2026, 12, 20, 21, 2).timestamp()
    page = {"start": start, "duration_s": HOUR}
    monkeypatch.setitem(night.daemon.methods, "twitch.stream", lambda p: page)
    t = night.send("https://www.twitch.tv/videos/123456 find the best clips")
    assert night.says(t)[-1].startswith("I'll look through your Dec 20 stream")
    [job] = night.jobs("chat.clips")
    assert job.params["twitch_vod"] == "123456" and job.params["footage"][0].endswith("2026-12-20 21-04-11.mp4")
    page["start"] = datetime(2026, 12, 1, 9, 0).timestamp()
    t = night.send("https://www.twitch.tv/videos/99 find the best clips")
    assert "That stream is from Dec 1, and I don't see a recording of it" in night.says(t)[-1]


def test_a_twitch_link_without_a_connection(night: Chat, monkeypatch: pytest.MonkeyPatch) -> None:
    def no(_: dict[str, Any]) -> Any:
        raise ValueError("Twitch isn't connected")

    monkeypatch.setitem(night.daemon.methods, "twitch.stream", no)
    night.vod("2026-12-10 20-00-00.mp4")
    t = night.send("https://www.twitch.tv/videos/123456 find the best clips")
    assert night.says(t)[-1].startswith("I can't tell which of your recordings that Twitch link is.")
    assert not night.jobs("chat.clips")


def test_the_only_recording_is_asked_about_not_assumed(night: Chat, monkeypatch: pytest.MonkeyPatch) -> None:
    def no(_: dict[str, Any]) -> Any:
        raise ValueError("Twitch isn't connected")

    monkeypatch.setitem(night.daemon.methods, "twitch.stream", no)
    t = night.send("https://www.twitch.tv/videos/123456 find the best clips")
    assert night.says(t)[-1].endswith("Is it that one?") and not night.jobs("chat.clips")
    night.send("yes", t)
    [job] = night.jobs("chat.clips")
    assert job.params["twitch_vod"] == "123456"


def test_a_recording_without_a_date_in_its_name(night: Chat, monkeypatch: pytest.MonkeyPatch) -> None:
    f = night.vod("stream.mp4")
    end = datetime(2026, 12, 8, 23, 0).timestamp()
    os.utime(f, (end, end))
    page = {"start": end - 9000, "duration_s": 9000.0}
    monkeypatch.setitem(night.daemon.methods, "twitch.stream", lambda p: page)
    t = night.send("https://www.twitch.tv/videos/5 find the best clips")
    assert night.jobs("chat.clips")[-1].params["footage"] == [str(f.resolve())], night.says(t)


def test_where_a_recording_and_a_stream_line_up() -> None:
    at = datetime(2026, 12, 20, 21, 0).timestamp()
    late = recording("2026-12-20 21-02-00.mp4", at + HOUR, HOUR)
    assert behind(late, HOUR, at, HOUR) == -120  # 10:00 on Twitch is 8:00 here
    downloaded = recording("stream.mp4", at + 2 * HOUR, HOUR)
    assert behind(downloaded, HOUR, at + 1800, HOUR) == 0
    only_a_day = recording("2026-12-20.mp4", at + 90 * HOUR, HOUR)
    assert behind(only_a_day, HOUR, at - 3 * HOUR, 2 * HOUR) == 0


# ------------------------------------------------------------------ the engine's side


def test_detecting_again_keeps_what_the_chat_found(tmp_path: Path) -> None:
    video = tmp_path / "v.mp4"
    video.write_bytes(b"x" * 100)
    d = stream(tmp_path, video)
    clip = {"id": "asked", "raw_score": 1.0, "start": 1.0, "end": 9.0}
    keep(d, IndexView(d), [clip])
    for new in ("one", "two"):
        save_new(d, {"clips": [{**clip, "id": new}]})
    assert [c["id"] for c in (load(d) or {})["clips"]] == ["two", "asked"]
    save_new(d, {"clips": [clip]})  # found again: it's still the chat's
    save_new(d, {"clips": [{**clip, "id": "three"}]})
    assert [c["id"] for c in (load(d) or {})["clips"]] == ["three", "asked"]


def test_picked_clips_keep_their_place_and_take_a_length() -> None:
    rows = [{"footage": f, "start": s, "end": s + 40, "title": "Stream moment"} for f, s in
            (("a", 100.0), ("gone", 5.0), ("b", 300.0), ("b", 900.0))]  # fmt: skip
    got = picked_moments(rows, ["a", "b"], [HOUR, HOUR], None)
    assert [(m.source, m.start, m.end, m.picked) for m in got] == [
        (0, 100.0, 140.0, 100.0), (1, 300.0, 340.0, 300.0), (1, 900.0, 940.0, 900.0)]  # fmt: skip
    short = picked_moments(rows, ["a", "b"], [HOUR, HOUR], 15.0)
    assert all(15 <= m.end - m.start < 25 for m in short) and short[0].start > 100
    assert short[0].to_json()["picked"] == 100.0  # its card is still the one that was made


def test_two_clips_with_one_title_are_two_edits(tmp_path: Path) -> None:
    from engine.build import build
    from tests.test_passes import make_index

    view = make_index(tmp_path, tmp_path / "vod.mp4")
    names = [
        build(
            view, presets=["shorts_9x16"], window=w, label={"title": "Stream moment"}, tag=tag, check=False,
            render=False, edits_root=tmp_path / "edits", renders_root=tmp_path / "r",
        )[0].deliverable
        for w, tag in (((2.0, 8.0), "2s"), ((9.0, 15.0), "9s"))
    ]  # fmt: skip
    assert names == ["stream_moment_2s_shorts_9x16", "stream_moment_9s_shorts_9x16"]


def test_ranking_only_where_most_of_it_is(tmp_path: Path) -> None:
    video = tmp_path / "v.mp4"
    video.write_bytes(b"x" * 100)
    v = IndexView(stream(tmp_path, video))
    assert rank([v], "") and rank([v], "knight sacrifice")
    [(vi, c)] = rank([v], "Riot internship")
    assert vi == 0 and c.start < 305 < c.end
    assert rank([v], "chess tournament Paris") == []


@pytest.mark.integration
def test_a_clip_as_a_video_of_its_own(tmp_path: Path) -> None:
    import subprocess

    video = tmp_path / "v.mkv"
    made = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=1280x720:r=30:d=6", "-f", "lavfi", "-i"]
    subprocess.run([*made, "sine=d=6", "-c:v", "h264_videotoolbox", "-c:a", "aac", str(video)], check=True)
    v = IndexView(stream(tmp_path, video))
    out = clip_file(v, {"start": 1.0, "end": 4.0})
    from index.vod import probe

    assert abs(probe(out).duration_s - 3.0) < 0.2 and probe(out).height == 540
    assert clip_file(v, {"start": 1.0, "end": 4.0}) == out


@pytest.mark.parametrize("q", ["What happened at 0:08?", "what happens at 0:08", "what was I saying at 0:08?"])
def test_a_time_in_the_open_edit_is_looked_up_in_its_stream(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, q: str
) -> None:
    edit = Edit(tmp_path, monkeypatch)
    video = edit.vod("2026-12-20 21-04-11.mp4")
    stream(edit.engine.root, video)
    seen: list[float] = []

    def source_of(_cur: object, at: float) -> tuple[str, float]:
        seen.append(at)
        return str(video), 300.0

    monkeypatch.setattr(edit.svc.facts, "source_of", source_of)
    edit.send(q, edit.t)
    assert seen == [8.0] and edit.new()[-1].startswith("Around 0:08: “so I applied for the Riot internship")
