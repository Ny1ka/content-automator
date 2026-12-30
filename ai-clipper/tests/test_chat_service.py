"""The conversation over the real daemon methods, job queue and stores (docs/CHAT_UI_SPEC.md §9). Only the edit
job's work is faked, so these run in seconds."""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from chat.edits import merge
from chat.service import ChatService
from engine.api import Engine
from engine.chat_api import register_chat
from engine.daemon import Daemon
from engine.edit import understand
from engine.panel_api import register
from engine.policy import EnginePolicy
from engine.settings import Settings
from engine.worker import JobContext
from eval.polish_fixture import ir as fixture_ir

NOW = datetime(2026, 12, 21, 15, 0)
FORBIDDEN = re.compile(r"\b(index\w*|segments?|IR|polish|tier|candidates?|presets?)\b|!", re.IGNORECASE)


class Chat:
    """The daemon with the chat registered, answering in this thread, and jobs run when a test says so."""

    def __init__(self, tmp: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.tmp = tmp
        self.events: list[dict[str, Any]] = []
        self.live = False
        self.error: str | None = None
        self.result: Callable[[JobContext], dict[str, Any]] = self.finished
        self.boot()
        folders = {k: str(tmp / k) for k in ("vods", "styles", "renders")}
        self.settings.patch({"folders": folders, "ai": {"tier1": False, "tier2": False}})
        (tmp / "vods").mkdir()

        def publish(_daemon: Daemon, _method: str, params: dict[str, Any]) -> None:
            self.events.append(params)

        monkeypatch.setattr(Daemon, "publish", publish)

    def boot(self) -> None:
        """Start the engine on this data folder (again: a restart)."""
        engine = Engine(self.tmp / "data")
        daemon = Daemon(engine)
        policy = EnginePolicy(Settings(engine.root), apply_background=lambda on: True)
        policy.paused = lambda: self.live  # type: ignore[method-assign]
        self.settings = register(daemon, engine, policy=policy)
        daemon.listeners.clear()
        daemon.on_start.clear()
        self.svc: ChatService = register_chat(daemon, engine, self.settings, policy, run=lambda fn: fn())
        self.svc.now = lambda: NOW
        self.svc.facts._probe = lambda _p: 9000.0  # type: ignore[assignment]  # pyright: ignore[reportPrivateUsage]
        self.svc.facts._thumbnail = lambda _p, _t: None  # type: ignore[assignment]  # pyright: ignore[reportPrivateUsage]
        engine.register("edit", self.edit)
        engine.register("index", lambda ctx: {"vod_hash": "x"})
        self.daemon, self.engine = daemon, engine
        self.seq = max((int(e["seq"]) for e in engine.queue.events(limit=10_000)), default=0)

    def vod(self, name: str) -> Path:
        f = self.tmp / "vods" / name
        f.write_bytes(name.encode() * 50)
        return f

    def call(self, method: str, **p: Any) -> Any:
        return self.daemon.methods[method](p)

    def send(self, text: str = "", thread: str | None = None, **p: Any) -> str:
        return str(self.call("chat.send", text=text, thread=thread, **p)["thread"]["id"])

    def edit(self, ctx: JobContext) -> dict[str, Any]:
        ctx.progress("edit:index:1/1:audio", 0.2, 300.0)
        if self.error:
            raise RuntimeError(self.error)
        return self.result(ctx)

    def finished(self, ctx: JobContext) -> dict[str, Any]:
        ir = fixture_ir()
        store = self.svc.facts.store
        if not store.versions(ir.job, ir.deliverable):
            store.save(ir, {"request": "build", "preset": "shorts_9x16", "window": [4360, 4418]})
        style = ctx.job.params.get("style")
        d = {"name": ir.deliverable, "job": ir.job, "ir": "v1.ir.json", "video": None, "title": "The bot beats me",
             "footage": ctx.job.params["footage"][0]}  # fmt: skip
        alts = [{"start": 2892.0, "end": 2950.0, "label": "so close", "footage": ctx.job.params["footage"][0]}]
        return {"deliverables": [d], "alternatives": alts, "style": style, "style_name": style and "Vertical short",
                "searched": 1, "unreadable": []}  # fmt: skip

    def work(self) -> None:
        """Run every queued job, then deliver its events like the daemon does."""
        w = self.engine.worker(name="t")
        while w.run_once() is not None:
            self.deliver()
        self.deliver()

    def deliver(self) -> None:
        for ev in self.engine.queue.events(after=self.seq, limit=10_000):
            self.seq = int(ev["seq"])
            self.svc.on_job_event(ev)

    def jobs(self, kind: str = "edit") -> list[Any]:
        return list(reversed(self.engine.queue.list(kind=kind)))

    def parts(self, thread: str, kind: str = "text", role: str = "editor") -> list[dict[str, Any]]:
        got = self.call("chat.get", id=thread)["messages"]
        return [p for m in got if m["role"] == role for p in m["parts"] if p["type"] == kind]

    def says(self, thread: str) -> list[str]:
        out = [str(p["text"]) for p in self.parts(thread)]
        for t in out:
            assert not FORBIDDEN.search(t), t
        return out


@pytest.fixture
def chat(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Chat:
    return Chat(tmp_path, monkeypatch)


ASK = "a 60 second short of where I lose to the bot, big captions"


def test_an_edit_from_the_first_message_to_the_video(chat: Chat) -> None:
    chat.vod("2026-12-20 21-04-11.mp4")
    t = chat.send(ASK)
    assert chat.says(t) == [
        "A 60-second vertical short of where you lose to the bot, edited just the way you described it. I'll look "
        "through last night's stream. This is the first time I've seen this stream, so it'll take about 25 minutes. "
        "I'll let you know."
    ]
    [job] = chat.jobs()
    assert job.params["style"] is None and job.params["guidance"] == ASK.lower()
    assert chat.call("chat.list")["threads"][0]["working"] is True
    chat.work()
    done = chat.call("chat.get", id=t)
    assert done["working"] is False and done["title"] == "The bot beats me"
    assert chat.says(t)[1:] == [
        "Done. Two moments fit, and I used the best one.",
        "Not the right one? There's also one at 48:12.",
    ]
    [result] = chat.parts(t, "result")
    assert result["view"]["range"] == "1:12:40–1:13:38" and result["view"]["match"] is None
    [work] = chat.parts(t, "work")
    assert work["view"]["over"] and work["view"]["summary"].startswith("Edited in")
    kinds = [e["type"] for e in chat.events]
    assert "message" in kinds and "work" in kinds and "thread" in kinds


def test_the_steps_use_plain_words_and_show_the_time_left(chat: Chat, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("chat.steps.STEADY_S", 0.0)
    chat.vod("2026-12-20 21-04-11.mp4")
    seen: list[dict[str, Any]] = []

    def slow(ctx: JobContext) -> dict[str, Any]:
        chat.deliver()
        seen.append(chat.parts(t, "work")[0]["view"])
        chat.live = True
        seen.append(chat.parts(t, "work")[0]["view"])
        return chat.finished(ctx)

    chat.result = slow
    t = chat.send(ASK)
    chat.work()
    assert [s["label"] for s in seen[0]["steps"]] == [
        "Reading last night's stream",
        "Finding where you lose to the bot",
        "Editing it the way you asked",
        "Checking the cuts and sound",
    ]
    assert seen[0]["steps"][0]["status"] == "active" and seen[0]["eta"] == "5 min left" and not seen[0]["paused"]
    assert seen[1]["paused"] and seen[1]["eta"] == ""


@pytest.mark.parametrize(
    ("setup", "text", "send", "style"),
    [
        ("none", ASK, {}, None),
        ("shorts_1x1", ASK, {}, "shorts_1x1"),
        ("shorts_1x1", ASK, {"style": "none"}, None),
        ("none", ASK, {"style": "longform_16x9"}, "longform_16x9"),
        ("none", "a short of my best moment in my Square short style", {"style": "longform_16x9"}, "shorts_1x1"),
    ],
)
def test_which_style_wins(chat: Chat, setup: str, text: str, send: dict[str, Any], style: str | None) -> None:
    chat.vod("a.mp4")
    chat.settings.patch({"default_preset": setup})
    names = {p["slug"]: p["name"] for p in chat.call("presets.list")["presets"]}
    t = chat.send(text.replace("Square short", names["shorts_1x1"]), **send)
    assert chat.jobs()[0].params["style"] == style
    assert (f"in your {names[style]} style" if style else "just the way you described it") in chat.says(t)[0]


def test_a_video_to_copy_is_learned_inside_the_same_job(chat: Chat) -> None:
    chat.vod("a.mp4")
    ref = chat.tmp / "Kai_best-of [1080p].mp4"
    ref.write_bytes(b"ref")
    t = chat.send("make a short of my best moment like this", refs=[str(ref)], style="shorts_1x1")
    p = chat.jobs()[0].params
    assert p["refs"] == [str(ref.resolve())] and p["style_name"] == "Kai best of"
    assert chat.says(t)[0].startswith("I'll learn the style of that video first, then make a vertical short")


def test_a_learned_style_is_named_and_can_be_renamed(chat: Chat) -> None:
    chat.vod("a.mp4")
    ref = chat.tmp / "kai.mp4"
    ref.write_bytes(b"ref")
    chat.call("presets.create", name="Vertical short 2")  # stands in for the style the job learned
    chat.result = lambda ctx: {**chat.finished(ctx), "style": "vertical_short_2", "style_name": "Vertical short 2"}
    t = chat.send("make a short like this", refs=[str(ref)])
    chat.work()
    m = chat.call("chat.get", id=t)["messages"][-1]
    assert m["parts"][-1]["text"] == "I saved that style as Vertical short 2."
    chat.call("chat.act", message=m["id"], action="rename_style", args={"name": "Kai"})
    m = chat.call("chat.get", id=t)["messages"][-1]
    assert m["parts"][-1]["text"] == "I saved that style as Kai."
    chat.call("chat.act", message=m["id"], action="rename_style", args={"name": "Square short"})
    assert chat.says(t)[-1] == "I couldn't rename it: there's already a style called “Square short”."
    with pytest.raises(ValueError, match="no button"):
        chat.call("chat.act", message=m["id"], action="format_the_disk")


def test_footage_added_then_named_day_then_the_chats_own(chat: Chat) -> None:
    fri = chat.vod("2026-12-18 20-00-00.mp4")
    chat.vod("2026-12-19 20-00-00.mp4")
    sun = chat.vod("2026-12-21 01-10-00.mp4")  # after midnight: still last night's
    mine = chat.tmp / "mine.mp4"
    mine.write_bytes(b"mine")
    t = chat.send("a short of my best moment", footage=[str(mine)])
    assert chat.jobs()[0].params["footage"] == [str(mine.resolve())]
    assert "the video you added" in chat.says(t)[0]
    chat.work()
    chat.send("now make a short of the raid", t)
    assert chat.jobs()[1].params["footage"] == [str(mine.resolve())]
    chat.work()
    chat.send("now make a short from friday's stream", t)
    assert chat.jobs()[2].params["footage"] == [str(fri.resolve())]
    u = chat.send("a short of my best moment from last night")
    assert chat.jobs()[3].params["footage"] == [str(sun.resolve())] and "last night's stream" in chat.says(u)[0]
    v = chat.send("a short of my best moment")
    assert len(chat.jobs()[4].params["footage"]) == 3 and "your last 3 streams" in chat.says(v)[0]


def test_a_day_with_no_stream_asks_and_takes_the_answer(chat: Chat) -> None:
    newest = chat.vod("2026-12-18 20-00-00.mp4")
    t = chat.send("a short of my best moment from last night")
    assert not chat.jobs()
    [q] = chat.parts(t)
    assert q["options"] == ["Use the newest one", "No, leave it"]
    chat.send("use the newest one", t)
    assert chat.jobs()[0].params["footage"] == [str(newest.resolve())]


def test_no_recordings_says_where_it_looked(chat: Chat) -> None:
    t = chat.send(ASK)
    assert "I don't see any videos in your recordings folder" in chat.says(t)[0] and not chat.jobs()


def test_a_correction_cancels_and_starts_again_with_both_messages(chat: Chat) -> None:
    chat.vod("a.mp4")
    t = chat.send(ASK)
    chat.send("no, the part where I beat the bot", t)
    first, second = chat.jobs()
    assert first.state == "cancelled"
    assert second.params["guidance"] == "a short, 60 seconds, where i beat the bot, captions bigger"
    chat.work()
    assert len(chat.parts(t, "result")) == 1
    assert chat.parts(t, "work")[0]["view"]["summary"] == "Stopped. Nothing was changed."


def test_a_second_long_request_waits_its_turn(chat: Chat) -> None:
    chat.vod("a.mp4")
    t = chat.send(ASK)
    chat.send("also make a short of the raid", t)
    assert len(chat.jobs()) == 1
    assert "as soon as the edit I'm on is done" in chat.says(t)[1]
    assert chat.parts(t, "work")[1]["view"]["steps"][0]["label"] == "Waiting for another edit to finish"
    chat.work()
    assert len(chat.jobs()) == 2 and len(chat.parts(t, "result")) == 2
    assert chat.call("chat.get", id=t)["working"] is False


@pytest.mark.parametrize("how", ["button", "words"])
def test_stop_ends_the_running_job_and_the_waiting_one(chat: Chat, how: str) -> None:
    chat.vod("a.mp4")
    t = chat.send(ASK)
    chat.send("also make a short of the raid", t)
    if how == "button":
        assert chat.call("chat.stop", thread=t) == {"stopped": 2}
    else:
        chat.send("stop", t)
    chat.work()
    assert [j.state for j in chat.jobs()] == ["cancelled"]
    assert {w["view"]["summary"] for w in chat.parts(t, "work")} == {"Stopped. Nothing was changed."}
    assert chat.call("chat.get", id=t)["working"] is False


def test_a_failure_is_plain_and_can_be_tried_again(chat: Chat) -> None:
    chat.vod("a.mp4")
    chat.error = "[Errno 28] No space left on device: '/Users/x/y.mp4'"
    t = chat.send(ASK)
    chat.work()
    last = chat.parts(t)[-1]
    assert (
        last["text"] == "I couldn't finish that. This Mac is out of disk space. Your videos and earlier edits are safe."
    )
    assert last["actions"] == [{"id": "retry", "label": "Try again"}]
    chat.error = None
    mid = chat.call("chat.get", id=t)["messages"][-1]["id"]
    chat.call("chat.act", message=mid, action="retry")
    assert chat.jobs()[1].params == chat.jobs()[0].params
    chat.work()
    assert len(chat.parts(t, "result")) == 1


def test_use_another_moment(chat: Chat) -> None:
    chat.vod("a.mp4")
    t = chat.send(ASK)
    chat.work()
    assert chat.parts(t)[-1]["suggest"] == ["Use 48:12 instead"]
    chat.send("Use 48:12 instead", t)
    assert chat.jobs()[1].params["window"] == [2892.0, 2950.0]


def test_another_moment_in_another_stream_says_which(chat: Chat) -> None:
    here, there = chat.vod("2026-12-20 20-00-00.mp4"), chat.vod("2026-12-18 20-00-00.mp4")
    alts = [{"start": 111.0, "end": 150.0, "footage": str(here)}, {"start": 113.0, "end": 160.0, "footage": str(there)}]
    chat.result = lambda ctx: {**chat.finished(ctx), "alternatives": alts, "took_s": 213.0}
    t = chat.send("make a short of my last 2 streams")
    chat.work()
    last = chat.parts(t)[-1]
    assert last["text"] == "Not the right one? There are also moments at 1:51 and 1:53 in the Dec 18 stream."
    assert last["suggest"] == ["Use 1:51 instead", "Use 1:53 from Dec 18 instead"]
    assert chat.parts(t, "work")[0]["view"]["summary"] == "Edited in 4 min"  # not since it was asked for
    chat.send(last["suggest"][1], t)
    p = chat.jobs()[1].params
    assert (p["window"], p["footage"]) == ([113.0, 160.0], [str(there)])


def test_a_restart_mid_edit_picks_the_job_up(chat: Chat) -> None:
    chat.vod("a.mp4")
    t = chat.send(ASK)
    chat.boot()  # the daemon died and came back; the job is still queued
    chat.svc.resume()
    assert chat.call("chat.get", id=t)["working"] is True
    chat.work()
    assert len(chat.parts(t, "result")) == 1


def test_a_job_that_ended_while_nothing_listened_is_written_up_once(chat: Chat) -> None:
    chat.vod("a.mp4")
    t = chat.send(ASK)
    chat.engine.worker(name="t").run_once()  # finished, and the daemon died before telling anyone
    missed = chat.seq
    chat.boot()
    chat.svc.resume()
    chat.svc.resume()
    chat.seq = missed
    chat.deliver()  # and the events arrive after all
    assert len(chat.parts(t, "result")) == 1


def test_a_message_the_restart_cut_off_gets_an_answer(chat: Chat) -> None:
    th = chat.svc.store.create_thread("x")
    chat.svc.store.add_message(th.id, "user", [{"type": "text", "text": "hello"}])
    chat.boot()
    chat.svc.resume()
    assert chat.says(th.id) == ["I was restarted before I could answer that. Ask me again."]


def test_edits_from_before_the_chat_get_one_each_and_only_once(chat: Chat) -> None:
    v = chat.vod("a.mp4")
    chat.call("edit.start", footage=[str(v)], guidance="the raid, big captions", style="shorts_9x16")
    chat.work()
    chat.svc.resume()
    chat.svc.resume()
    [row] = chat.call("chat.list")["threads"]
    assert row["title"] == "The bot beats me" and not row["working"]
    assert chat.parts(row["id"], role="user")[0]["text"] == "the raid, big captions"
    assert len(chat.parts(row["id"], "result")) == 1


@pytest.mark.parametrize(
    ("usual", "text", "style"),
    [
        ("shorts_1x1", "make it vertical with captions", None),
        ("shorts_1x1", "a 9:16 short of my best moment", None),
        ("shorts_9x16", "a square clip of my best moment, big captions", None),
        ("shorts_9x16", "make it square", None),
        ("shorts_1x1", "a short of my best moment", "shorts_1x1"),  # a short is what that style makes
        ("shorts_1x1", "a square short of my best moment", "shorts_1x1"),
        (
            "shorts_1x1",
            "a vertical short in my Square short style",
            "shorts_1x1",
        ),  # named: the style wins, and it's said
        ("shorts_9x16", "a short of the fight in the town square", "shorts_9x16"),
        ("shorts_9x16", "a short of the part about the landscape", "shorts_9x16"),
    ],
)
def test_the_shape_you_ask_for_beats_your_usual_style(chat: Chat, usual: str, text: str, style: str | None) -> None:
    chat.settings.patch({"default_preset": usual})
    v = chat.vod("a.mp4")
    t = chat.send(text, footage=[str(v)])
    [job] = chat.jobs()
    assert job.params["style"] == style
    said = " ".join(chat.says(t))
    assert ("style is for another shape, so I won't use it for this." in said) == (style is None)
    if style is None:
        assert understand(job.params["guidance"]).format == ("short" if usual == "shorts_1x1" else "square")
        assert ("vertical short" if usual == "shorts_1x1" else "square short") in said


def test_a_shape_you_asked_for_stays_when_you_add_to_it() -> None:
    assert merge("make it vertical with captions", "make it 30 seconds").startswith("a vertical short, 30 seconds")
    assert merge("a vertical short", "now a square one").startswith("a square short")
    assert merge("a short of the raid", "make it 30 seconds").startswith("a short, 30 seconds")


def test_a_clip_built_before_the_chat_gets_one_too(chat: Chat) -> None:
    v = chat.vod("a.mp4")
    ir = f"{chat.tmp}/data/edits/job_1/c01_the_raid/v1.ir.json"
    made = {"deliverables": [{"name": "c01_the_raid", "ir": ir, "video": None, "title": "The raid"}]}
    chat.engine.register("build", lambda ctx: made)
    chat.engine.queue.submit("build", {"vod": str(v), "candidate": 1})
    chat.work()
    chat.svc.resume()
    [row] = chat.call("chat.list")["threads"]
    [part] = chat.parts(row["id"], "result")
    assert (row["title"], part["job"], part["deliverable"]) == ("The raid", "job_1", "c01_the_raid")


@pytest.mark.parametrize("kind", ["edit", "build"])
def test_one_still_being_made_at_the_update_is_followed(chat: Chat, kind: str) -> None:
    v = chat.vod("a.mp4")
    ir = f"{chat.tmp}/data/edits/job_1/c01_the_raid/v1.ir.json"
    chat.engine.queue.submit(kind, {"footage": [str(v)], "vod": str(v), "guidance": "the raid"})
    chat.boot()
    made = {"deliverables": [{"name": "c01_the_raid", "ir": ir, "video": None, "title": "The raid"}]}
    chat.engine.register("build", lambda ctx: made)
    chat.svc.resume()
    [row] = chat.call("chat.list")["threads"]
    assert row["working"] and len(chat.parts(row["id"], "work")) == 1
    chat.work()
    assert len(chat.parts(row["id"], "result")) == 1 and not chat.call("chat.list")["threads"][0]["working"]


def test_rename_sticks_and_delete_keeps_the_edit(chat: Chat) -> None:
    chat.vod("a.mp4")
    t = chat.send(ASK)
    chat.call("chat.rename", id=t, title="Bot rematch")
    chat.work()
    assert chat.call("chat.get", id=t)["title"] == "Bot rematch"
    part = chat.parts(t, "result")[0]
    chat.call("chat.delete", id=t)
    assert chat.call("chat.list")["threads"] == []
    assert chat.svc.facts.store.versions(part["job"], part["deliverable"]) == [1]
    with pytest.raises(KeyError):
        chat.call("chat.get", id=t)


def test_reading_help_status_and_off_topic(chat: Chat) -> None:
    chat.vod("2026-12-20 21-04-11.mp4")
    t = chat.send("read last night's stream https://www.twitch.tv/videos/2345678901")
    [job] = chat.jobs("index")
    assert job.params["twitch_vod"] == "2345678901"
    chat.work()
    assert chat.says(t)[-1] == "I've read last night's stream. Ask me what happened, or tell me what to make from it."
    u = chat.send("what can you do?")
    chat.send("write me an essay about frogs", u)
    chat.send("how long left?", t)
    assert (
        chat.says(u)[0].startswith("Tell me what you want")
        and chat.says(u)[1] == "I can only help with your streams and edits."
    )


def test_an_unclear_message_asks_and_never_starts_a_job(chat: Chat) -> None:
    chat.vod("a.mp4")
    t = chat.send("purple monkey dishwasher")
    [q] = chat.parts(t)
    assert q["text"].endswith("?") and 2 <= len(q["options"]) <= 3 and not chat.jobs()


def test_limits_and_private_text(chat: Chat, caplog: pytest.LogCaptureFixture) -> None:
    with pytest.raises(ValueError, match="500"):
        chat.send("x" * 501)
    with pytest.raises(ValueError, match="write a message"):
        chat.send("  ")
    chat.vod("a.mp4")
    with caplog.at_level("DEBUG"):
        chat.send("a short of my xylophone solo")
    assert "xylophone" not in " ".join(f"{r.getMessage()} {r.__dict__}" for r in caplog.records)


# ------------------------------------------------------------------ races, and being stopped halfway


def test_stop_in_one_chat_leaves_the_edit_another_chat_waits_for(chat: Chat) -> None:
    chat.vod("a.mp4")
    a, b = chat.send(ASK), chat.send(ASK)
    assert len(chat.jobs()) == 1
    assert chat.call("chat.stop", thread=a) == {"stopped": 1}
    assert chat.call("chat.get", id=a)["working"] is False
    chat.work()
    assert not chat.parts(a, "result") and len(chat.parts(b, "result")) == 1


def test_stop_leaves_a_job_that_was_started_from_jobs(chat: Chat) -> None:
    chat.vod("a.mp4")
    t = chat.send(ASK)
    params = chat.jobs()[0].params
    chat.call("chat.stop", thread=t)
    theirs = chat.call("edit.start", **params)["id"]
    chat.send(ASK, t)
    chat.call("chat.stop", thread=t)
    assert chat.engine.queue.get(theirs).state == "queued"


def test_a_job_that_ends_before_its_message_exists_is_written_up(chat: Chat) -> None:
    chat.vod("a.mp4")
    real = chat.daemon.methods["edit.start"]

    def fast(p: dict[str, Any]) -> Any:
        job = real(p)
        chat.work()  # done, and its event delivered, before the chat knows the job's id
        return job

    chat.daemon.methods["edit.start"] = fast
    t = chat.send(ASK)
    assert len(chat.parts(t, "result")) == 1 and chat.call("chat.get", id=t)["working"] is False


def test_stop_after_the_edit_finished_still_shows_it(chat: Chat) -> None:
    chat.vod("a.mp4")
    t = chat.send(ASK)
    chat.engine.worker(name="t").run_once()  # finished; its event is on the way
    chat.send("stop", t)
    chat.deliver()
    assert len(chat.parts(t, "result")) == 1
    assert "Nothing is running right now." not in chat.says(t)


def test_a_correction_keeps_its_own_footage_and_what_is_waiting(chat: Chat) -> None:
    a, b = chat.vod("2026-12-20 20-00-00.mp4"), chat.vod("2026-12-18 20-00-00.mp4")
    t = chat.send(ASK, footage=[str(a)])
    chat.send("also make a 30 second short of the raid", t, footage=[str(b)])
    chat.send("no, the part where I beat the bot", t)
    first, second = chat.jobs()
    assert first.state == "cancelled" and second.params["footage"] == [str(a.resolve())]
    assert second.params["guidance"] == "a short, 60 seconds, where i beat the bot, captions bigger"
    chat.work()
    assert [j.params["footage"] for j in chat.jobs()[1:]] == [[str(a.resolve())], [str(b.resolve())]]
    assert len(chat.parts(t, "result")) == 2


def test_a_video_added_to_the_answer_is_the_one_used(chat: Chat) -> None:
    chat.vod("2026-12-18 20-00-00.mp4")
    mine = chat.tmp / "mine.mp4"
    mine.write_bytes(b"mine")
    t = chat.send("a short of my best moment from last night")
    chat.send("the raid", t, footage=[str(mine)])
    assert chat.jobs()[0].params["footage"] == [str(mine.resolve())]


@pytest.mark.parametrize(("reply", "jobs"), [("yes", 1), ("yes please", 1), ("no", 0)])
def test_yes_and_no_answer_use_that(chat: Chat, reply: str, jobs: int) -> None:
    chat.vod("2026-12-18 20-00-00.mp4")
    t = chat.send("a short of my best moment from last night")
    chat.send(reply, t)
    assert len(chat.jobs()) == jobs
    assert len(chat.parts(t)) == 2  # it didn't ask again


class Killed(BaseException):
    """The engine being force-quit: nothing in the service catches it."""


@pytest.mark.parametrize("nth", range(1, 12))
def test_being_killed_at_any_write_loses_and_repeats_nothing(
    chat: Chat, monkeypatch: pytest.MonkeyPatch, nth: int
) -> None:
    """One edit ends while another waits, and the engine dies at the nth write to the chat's store."""
    chat.vod("a.mp4")
    t = chat.send(ASK)
    chat.send("also make a short of the raid", t)
    chat.engine.worker(name="t").run_once()
    left = [nth]

    def dying(real: Callable[..., Any]) -> Callable[..., Any]:
        def write(*a: Any, **k: Any) -> Any:
            left[0] -= 1
            if left[0] == 0:
                raise Killed
            return real(*a, **k)

        return write

    for name in ("add_message", "update_part", "update_thread"):
        monkeypatch.setattr(chat.svc.store, name, dying(getattr(chat.svc.store, name)))
    try:
        chat.deliver()
    except Killed:
        pass
    chat.boot()
    chat.svc.resume()
    chat.work()
    assert len(chat.parts(t, "result")) == 2 and len(chat.jobs()) == 2
    assert chat.call("chat.get", id=t)["working"] is False


def test_the_same_send_twice_is_one_message(chat: Chat) -> None:
    chat.vod("a.mp4")
    t = chat.send(ASK, key="k1")
    assert chat.send(ASK, key="k1") == t
    chat.boot()  # also when the connection was lost because the engine restarted
    assert chat.send(ASK, key="k1") == t
    assert len(chat.call("chat.list")["threads"]) == 1 and len(chat.parts(t, role="user")) == 1
    assert chat.send(ASK, key="k2") != t


def test_a_message_sent_while_starting_up_gets_one_answer(chat: Chat) -> None:
    later: list[Callable[[], None]] = []
    chat.svc._run = later.append  # pyright: ignore[reportPrivateUsage]
    t = chat.send("what can you do?")
    chat.svc.resume()
    assert chat.says(t) == []
    later.pop()()
    assert len(chat.says(t)) == 1


def test_nothing_else_running_does_not_say_waiting(chat: Chat) -> None:
    chat.vod("a.mp4")
    t = chat.send(ASK)
    assert chat.parts(t, "work")[0]["view"]["steps"][0]["label"] == "Reading your last stream"
    seen: list[str] = []

    def busy(ctx: JobContext) -> dict[str, Any]:
        u = chat.send("a short of the raid")
        seen.append(chat.parts(u, "work")[0]["view"]["steps"][0]["label"])
        return chat.finished(ctx)

    chat.result = busy
    chat.engine.worker(name="t").run_once()
    assert seen == ["Waiting for another edit to finish"]


def test_a_busy_chat_does_not_hold_up_the_engine(chat: Chat) -> None:
    import threading

    chat.vod("a.mp4")
    t = chat.send(ASK)
    chat.engine.worker(name="t").run_once()
    runs: list[threading.Thread] = []

    def in_thread(fn: Callable[[], None]) -> None:
        runs.append(threading.Thread(target=fn))
        runs[-1].start()

    chat.svc._run = in_thread  # pyright: ignore[reportPrivateUsage]
    with chat.svc._locks[t]:  # pyright: ignore[reportPrivateUsage]
        for ev in chat.engine.queue.events(after=chat.seq):
            chat.svc.hear(ev)  # returns although the chat is taken
        assert not chat.parts(t, "result")
    for r in runs:
        r.join(5)
    assert len(chat.parts(t, "result")) == 1
