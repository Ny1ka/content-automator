"""Which parts of the edit a message is about, and what it asks for in each."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from chat.split import past_end, split
from chat.wording import plainly
from polish.grammar import parse

EVAL = Path(__file__).parent.parent / "eval"
S = 40.0


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("bigger captions", [("bigger captions", None)]),
        ("bigger captions from 0:04 to 0:19, and no zoom at 0:08", [("bigger captions", (4, 19)), ("no zoom", (7, 9))]),
        ("bigger captions and no zoom at 0:08", [("bigger captions", None), ("no zoom", (7, 9))]),
        ("at 0:08 no zoom and quieter music", [("no zoom", (7, 9)), ("quieter music", (7, 9))]),
        ("captions bigger and yellow at 0:08", [("captions bigger", (7, 9)), ("captions yellow", (7, 9))]),
        ("no zoom at 0:08 and 0:14", [("no zoom", (7, 9)), ("no zoom", (13, 15))]),
        ("at 0:08 and 0:14, no zoom", [("no zoom", (7, 9)), ("no zoom", (13, 15))]),
        ("between 0:04 and 0:10 mute the music", [("mute the music", (4, 10))]),
        ("cut the first three seconds", [("cut", (0, 3))]),
        ("quieter music in the last couple of seconds", [("quieter music", (38, 40))]),
        ("at the start, bigger captions", [("bigger captions", (0, 3))]),
        ("no zoom at the end", [("no zoom", (37, 40))]),
        ("mute the music after 0:30", [("mute the music", (30, 40))]),
        ("at 0:08 no zoom, and yellow captions everywhere", [("no zoom", (7, 9)), ("yellow captions", None)]),
        ("make it black and white", [("make it bw", None)]),
        ("no zoom from 5 to 10 seconds", [("no zoom", (5, 10))]),
        ("no zoom ten seconds in", [("no zoom", (9, 11))]),
        ("no zoom from 0:05 to 0:05", [("no zoom", (4, 6))]),
        ("no zoom after half a minute", [("", None)]),
        ("tighten the gaps between words", [("tighten the gaps between words", None)]),
    ],
)
def test_parts(text: str, want: list[tuple[str, Any]]) -> None:
    assert [(a.text, a.span) for a in split(text, S)] == want


def test_the_noun_and_the_verb_carry_over() -> None:
    assert [a.text for a in split("bigger captions, yellow", S)] == ["bigger captions", "captions yellow"]
    assert [a.text for a in split("remove the music and the sounds", S)] == ["remove the music", "remove the sounds"]


def test_said_twice_is_done_once() -> None:
    got = split("the captions are too small, make them bigger", S)
    assert len(got) == 1 and len(parse(got[0].text) or []) == 1


def test_what_cannot_be_read_stands_alone() -> None:
    got = split("bigger captions and make it feel like a movie", S)
    assert [a.said for a in got] == ["bigger captions", "make it feel like a movie"]


def test_a_time_the_edit_does_not_have() -> None:
    assert past_end("no zoom at 2:10", S) == 130 and past_end("no zoom at 0:08", S) is None


def test_everyday_words_never_change_a_request_that_already_reads() -> None:
    """Every request of the change grammar's own dev cases means the same after the wording step."""
    cases: list[dict[str, Any]] = yaml.safe_load((EVAL / "polish_cases.yaml").read_text())
    moved = [c["request"] for c in cases if (was := parse(c["request"])) and parse(plainly(c["request"])) != was]
    assert not moved


def test_the_dev_cases_stay_read() -> None:
    from eval.change_eval import FILES, _missing, read, wanted  # pyright: ignore[reportPrivateUsage]

    cases: list[dict[str, Any]] = yaml.safe_load(FILES["dev"].read_text())
    right = 0
    for c in cases:
        want, (got, _) = wanted(c), read(c["text"])
        right += not _missing(want, got) and not _missing(got, want)
    assert right / len(cases) >= 0.8


def told(text: str) -> list[tuple[str, tuple[float, float] | None]]:
    """(the change the grammar reads, where) for each ask."""
    out: list[tuple[str, tuple[float, float] | None]] = []
    for a in split(text, 40.0):
        out += [(f"{i.action} {i.target}", a.span) for i in parse(a.text) or []]
    return out


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("my mic is good, music is too loud", [("quieter music", None)]),
        ("love the music drop. bigger captions", [("bigger captions", None)]),
        ("the captions are good but make them bigger", [("bigger captions", None)]),
        ("0:16 is where i open the chest, no zoom at 0:20", [("remove zoom", (19.0, 21.0))]),
        ("from fifteen to twenty five seconds no captions", [("remove captions", (15.0, 25.0))]),
        ("no zoom at :32", [("remove zoom", (31.0, 33.0))]),
        ("delay the chime at 0:24 and turn it down", [("later sfx", (23.0, 25.0)), ("quieter sfx", (23.0, 25.0))]),
        ("zoom: start sooner, tighter", [("earlier zoom", None), ("more zoom", None)]),
        ("drop the subs lower", [("lower captions", None)]),
    ],
)
def test_loose_wording(text: str, want: list[tuple[str, tuple[float, float] | None]]) -> None:
    assert told(text) == want


def test_several_looks_at_once_are_several_asks() -> None:
    assert [a.text for a in split("bigger yellow captions higher up", 40.0)] == [
        "captions bigger",
        "captions yellow",
        "captions higher up",
    ]
