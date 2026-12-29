"""The replies: facts to sentences, in the app's voice (spec §6)."""

# ruff: noqa: E501  (whole sentences, as the user reads them)
from __future__ import annotations

import inspect
import re
from typing import Any

import pytest

from chat import answer, steps
from chat.answer import Style
from engine.edit import understand

JARGON = re.compile(r"\b(index\w*|segments?|IR|polish|tier|candidates?|presets?)\b", re.IGNORECASE)


@pytest.mark.parametrize("module", [answer, steps])
def test_no_reply_uses_the_apps_own_jargon_or_shouts(module: Any) -> None:
    """Every sentence written in the source: a capital letter, a space, and no code."""
    src = re.sub(r'"""(.|\n)*?"""', "", inspect.getsource(module))
    said = [
        s
        for s in re.findall(r'"((?:[^"\\\n]|\\.)*)"', src)
        if re.match(r"[A-Z][a-z']* ?[a-z{].* ", s) or s.startswith("I ")
    ]
    assert len(said) > 10
    for s in said:
        assert not JARGON.search(s) and "!" not in s, s


FUNNY = Style("f", "Funny short")


@pytest.mark.parametrize(
    ("asked", "style", "said"),
    [
        ("make a short of my best moment", None,
         "A vertical short of your best moment, edited just the way you described it. I'll look through your last 3 streams."),
        ("a 60 second short of where I lose to the bot", FUNNY,
         "A 60-second vertical short of where you lose to the bot, in your Funny short style. I'll look through your last 3 streams."),
        ("a video about Riot internships", Style("l", "Long-form", "16:9"),
         "A long-form video of the part about Riot internships, in your Long-form style. I'll look through your last 3 streams."),
        ("3 shorts of when we get raided", None,
         "Three vertical shorts of when you get raided, edited just the way you described it. I'll look through your last 3 streams."),
        ("a short of the raid", Style("", "Kai", learning=True),
         "I'll learn the style of that video first, then make a vertical short of the raid. I'll look through your last 3 streams."),
    ],
)  # fmt: skip
def test_what_it_understood(asked: str, style: Style | None, said: str) -> None:
    u = understand(asked.lower(), style_aspect=style.aspect if style else None)
    assert answer.before_edit(u, style, "your last 3 streams", asked) == said


def test_what_it_didnt_get_is_said() -> None:
    assert answer.left_out(understand("make it bussin")) == ["I didn't get “bussin”, so I left that out."]
    assert answer.left_out(understand("3 shorts, 30 seconds each")) == []


def test_waits_and_time_left() -> None:
    assert answer.slow(2.5, light=False).startswith(
        "This is the first time I've seen this stream, so it'll take about 25 minutes"
    )
    assert answer.slow(0.1, light=False) == ""
    assert "these streams" in answer.slow(9, light=True, videos=3)
    assert [answer.time_left(s) for s in (None, 20, 70, 340, 7300)] == [
        "",
        "Under a minute left",
        "1 min left",
        "6 min left",
        "2 hours left",
    ]


def test_done_says_what_it_skipped_and_couldnt_read() -> None:
    d = {"skipped": [{"ask": "no music", "why": "There's no music in this range."}]}
    out = answer.done(
        {"deliverables": [d], "alternatives": [{}, {}], "searched": 2, "unreadable": [{"path": "/v/a b.mp4"}]}
    )
    assert out == ("Done. Three moments fit, and I used the best one. I couldn't do “no music”: there's no music in this "
                   "range. I couldn't read a b.mp4, so I used the other two.")  # fmt: skip


def test_errors_never_show_code() -> None:
    assert answer.failed("KeyError: 'x'") == (
        "I couldn't finish that. Something went wrong while I was working on it. Your videos and earlier edits are safe."
    )
    assert "/Users" not in answer.refused("no such file /Users/a/b.mp4") and "video" in answer.refused("")
    assert answer.refused("a style learns from at most 50 references") == (
        "I couldn't start that: a style learns from at most 50 references."
    )


def _job(**k: Any) -> dict[str, Any]:
    return {"kind": "edit", "state": "running", "stage": "edit:build:prepare", "eta_s": 100.0, **k}


def test_steps_follow_the_stage() -> None:
    say = {"source": "your last stream", "find": "the raid", "style": "Funny short"}
    v = steps.view(_job(), say)
    assert [s["status"] for s in v["steps"]] == ["done", "done", "active", "pending"] and v["eta"] == "2 min left"
    v = steps.view(_job(stage="edit:build:check"), say)
    assert v["steps"][3] == {"label": "Checking it matches the style", "status": "active"}
    v = steps.view(_job(state="failed"), say)
    assert v["over"] and v["steps"][2]["status"] == "failed"
    assert steps.view(_job(), say, running_s=3)["eta"] == ""  # not steady yet
    assert steps.view(_job(cancel_requested=True), say)["summary"] == "Stopped. Nothing was changed."
    assert [s["label"] for s in steps.view(_job(), {"learn": "that video", "window": True})["steps"]][0] == (
        "Learning the style of that video"
    )
