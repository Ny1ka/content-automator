"""chat/guess.py: what words that no rule reads most likely mean."""

from __future__ import annotations

import numpy as np
import pytest

from chat import guess, split
from chat.route import Context, route
from eval import train_guess


def test_every_change_it_knows_is_one_the_grammar_reads_the_same_way() -> None:
    for label, says in guess.SAYS.items():
        clause = "yellow, a bit" if "{color}" in says else "just a bit"
        words = guess.words_for(label, clause)
        assert words is not None and guess.label_of(words) == label, (label, words)
    assert guess.words_for("color captions", "a nicer color") is None  # which one?


def test_the_weights_were_made_from_this_code_and_these_phrases() -> None:
    """If this fails: `uv run python -m eval.train_guess`, then the numbers in eval/results/chat_changes.md."""
    with np.load(guess.MODEL) as f:
        assert str(f["made_from"]) == guess.made_from()
        assert set(f["labels"]) == {*guess.SAYS, guess.NOTHING}


def test_the_phrases_are_whole_and_told_apart() -> None:
    a, b = train_guess.bank("a"), train_guess.bank("b")
    assert set(a) == set(b) == {*guess.SAYS, guess.NOTHING}
    assert min(len(p) for x in (a, b) for p in x.values()) >= 45


def test_learning_gives_the_same_weights_every_time_and_gets_simple_things_right() -> None:
    few = {k: train_guess.bank("a")[k][:20] for k in ("quieter music", "remove zoom", guess.NOTHING)}
    (w, b, labels), (again, _, _) = train_guess.train([few]), train_guess.train([few])
    assert float(np.abs(w - again).max()) == 0.0
    got = guess.ranked("the music is drowning me out, softer please", w, b, labels, None)
    assert got[0].label == "quieter music" and sum(g.p for g in got) == pytest.approx(1.0)


def test_it_is_only_about_the_thing_it_points_at() -> None:
    kinds = {g.label.split()[1] for g in guess.guesses("dial it way back", "zoom") if g.p > 0}
    assert kinds == {"zoom", "none"}


def test_an_instruction_is_never_passed_over() -> None:
    got = split.split("bigger captions and make it feel like a movie", 40)
    assert [a.said for a in got] == ["bigger captions", "make it feel like a movie"]


@pytest.mark.parametrize("said", ["dont touch the captions", "leave the captions alone", "keep the zooms as they are"])
def test_told_to_leave_something_alone_it_does(said: str) -> None:
    assert [a.text for a in split.split(f"{said} but make the music quieter", 40)] == ["make the music quieter"]
    assert [(a.text, a.maybe) for a in split.split(said, 40)] == [("", ())]


ASKS = ["cut the", "remove the", "no", "bigger", "smaller", "louder", "quieter", "more", "less", "add a", "redo the"]
PLAIN = [
    f"{ask} {thing}"
    for ask in ASKS
    for thing in ("clip", "section", "captions", "zoom", "music", "sound", "picture", "voice")
]


def test_a_plain_command_means_what_it_says() -> None:
    """ "cut the clip from 0:05 to 0:07" was once taken for "end later"."""
    for said in PLAIN:
        if (meant := guess.label_of(said)) is not None:
            for text in (said, f"{said} from 0:05 to 0:07", f"at 0:05 {said}"):
                assert [guess.label_of(a.text) for a in split.split(text, 40)] == [meant], text


def test_words_the_user_explained_come_first() -> None:
    known = {"make the words chonky": "bigger captions"}
    assert split.split("make the words chonky", 40)[0].maybe
    a = split.split("at 0:08 make the words chonky", 40, known)[0]
    assert (a.text, a.span, a.maybe) == ("bigger captions", (7.0, 9.0), ())
    assert split.own_words("make it nicer") is None  # that's about whatever "it" was


@pytest.mark.parametrize(
    "text",
    [
        "make the zoom kick in sooner at 0:16 it's missing the face i make",  # "make the…" isn't "make them"
        "scrap the words on screen after 0:33 chat needs to see the loot",
        "at 0:35 bring the normal colours back on the gameplay",
    ],
)
def test_a_change_with_a_time_never_answers_the_open_plan(text: str) -> None:
    got = route(text, Context(edit_open=True, plan_open=True))
    assert (got.intent, got.args) == ("change", {"replan": True})


@pytest.mark.parametrize(
    ("text", "intent"),
    [
        ("apply", "apply"),
        ("make those changes", "apply"),
        ("yes", "apply"),
        ("scrap it", "discard"),
        ("can you apply the bigger captions", "apply"),
        ("apply the zoom at 0:12", "apply"),
    ],
)
def test_answers_to_the_plan_stay_answers(text: str, intent: str) -> None:
    assert route(text, Context(edit_open=True, plan_open=True)).intent == intent
