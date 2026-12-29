"""Understanding a message: routing, what words point at, and the one gated model call (spec §5)."""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace
from typing import Any

import pytest

from chat.intent import settle
from chat.refer import choose, edit_span, for_edit, match_option, moment, named_style, picks, when
from chat.route import Context, Route, route
from eval.chat_eval import load, run
from index.recorded import recording

EDIT = Context(edit_open=True)


@pytest.mark.parametrize(("name", "floor"), [("main", 0.95), ("dev2", 0.95), ("dev3", 0.92)])
def test_the_rules_keep_their_score_on_the_development_cases(name: str, floor: float) -> None:
    out = run(load(name))
    assert out["right"] >= floor, out["misses"]


# docs/CHAT_UI_SPEC.md §5, the "Sounds like" column
@pytest.mark.parametrize(
    ("text", "ctx", "intent"),
    [
        ("a 60 second short of where I lose to the bot, big captions", Context(), "edit"),
        ("find my best clips from last night", Context(), "clips"),
        ("build the first two", Context(clips=4), "build"),
        ("bigger captions", EDIT, "change"),
        ("make it shorter", EDIT, "change"),
        ("no zoom at 0:08", EDIT, "change"),
        ("use the other one", EDIT, "pick_other"),
        ("the one at 48 minutes", EDIT, "pick_other"),
        ("undo that", EDIT, "undo"),
        ("go back to the first version", EDIT, "undo"),
        ("what happened last night?", Context(), "ask_stream"),
        ("when did I talk about Riot?", Context(), "ask_stream"),
        ("how long is it?", EDIT, "ask_edit"),
        ("why this part?", EDIT, "ask_edit"),
        ("which style is this?", EDIT, "ask_edit"),
        ("copy the style of this", Context(refs_added=True), "style"),
        ("make a short like this", Context(refs_added=True), "edit"),  # one job: learn it, then edit
        ("copy the style of a video I like", Context(refs_added=True), "style"),
        ("make my usual style more zoomy", Context(), "style"),
        ("open it in Resolve", EDIT, "open"),
        ("show me the file", EDIT, "open"),
        ("how long left?", Context(working=True), "status"),
        ("what are you doing?", Context(working=True), "status"),
        ("what can you do?", Context(), "help"),
        ("write me an essay", Context(), "other"),
        ("bigger captions", Context(), "edit"),  # nothing open: guidance for a new one
        ("3 shorts of my best moments", Context(), "edit"),
        ("can you make a short of that?", Context(), "edit"),
        ("no, the other bot game", Context(working=True), "edit"),
        ("stop", Context(working=True), "stop"),
        ("never use zooms", Context(), "style"),
        ("don't ever add music", EDIT, "style"),
        ("no more music ever", EDIT, "style"),
        ("no zooms", EDIT, "change"),
        ("a short where I always use the awp", Context(), "edit"),
        ("the part where I never use my knife", Context(), "edit"),
        # the same words, with cards or an edit on show
        ("make a short of the first game from yesterday", Context(clips=4), "edit"),
        ("make a short of the second round", Context(clips=4), "edit"),
        ("make a short of where I talk about it yesterday", Context(clips=4), "edit"),
        ("build the first one from last night", Context(clips=4), "build"),
        ("make the first and third", Context(clips=4), "build"),
        ("Clips where I talk about Riot", Context(), "clips"),
        ("moments when chat went off", Context(), "clips"),
    ],
)  # fmt: skip
def test_the_specs_own_examples(text: str, ctx: Context, intent: str) -> None:
    r = route(text, ctx)
    assert (r.intent, r.sure) == (intent, True)


def test_typos_are_fixed_but_real_words_are_left_alone() -> None:
    assert route("cancle that pls", Context(working=True)).intent == "stop"
    assert route("any chance it'll be ready soon", Context(working=True)).intent == "status"  # not "cancel"


def _model(intent: str, *, fallback: bool = False) -> Any:
    calls: list[Any] = []

    def go(task: Any, inputs: Any, budget: Any) -> Any:
        calls.append((inputs, budget.max_calls))
        return SimpleNamespace(value=SimpleNamespace(intent=intent), is_fallback=fallback)

    return SimpleNamespace(run=go, calls=calls)


def test_the_model_settles_cheap_intents_but_never_starts_long_work_on_its_own() -> None:
    unsure = Route("other", sure=False)
    m = _model("ask_stream")
    got = settle("hmm", Context(), unsure, m)
    assert (got.intent, got.sure, got.source) == ("ask_stream", True, "model")
    assert len(m.calls) == 1 and m.calls[0][1] == 1  # one call, no repair round
    assert not settle("hmm", Context(), unsure, _model("edit")).sure  # the rules lean elsewhere: ask
    assert settle("hmm", Context(), Route("edit", sure=False), _model("edit")).sure
    assert not settle("hmm", Context(), unsure, _model("undo")).sure  # not possible in this chat
    assert not settle("hmm", Context(), unsure, _model("ask_stream", fallback=True)).sure
    assert settle("hmm", Context(), unsure, None) is unsure


# ------------------------------------------------------------------ what words point at


@pytest.mark.parametrize(
    ("text", "n", "got"),
    [
        ("build the first two", 4, [0, 1]),
        ("the second one", 3, [1]),
        ("number three please", 4, [2]),
        ("1 and 3", 4, [0, 2]),
        ("all of them", 3, [0, 1, 2]),
        ("the last one", 4, [3]),
        ("both", 2, [0, 1]),
        ("the first three seconds", 4, None),
        ("the fifth one", 3, None),
        ("bigger captions", 4, None),
    ],
)
def test_picks(text: str, n: int, got: list[int] | None) -> None:
    assert picks(text, n) == got


def test_options_match_by_their_own_words_position_or_yes() -> None:
    games = ["The bot game", "The ranked game"]
    assert match_option("ranked", games) == 1 and match_option("the second one", games) == 1
    assert match_option("the game", games) is None  # both have it
    assert match_option("yeah", ["Yes", "No"]) == 0 and match_option("nah", ["Yes", "No"]) == 1


@pytest.mark.parametrize(
    ("text", "s"),
    [
        ("48:12", 2892),
        ("the one at 48 minutes", 2880),
        ("1h20m", 4800),
        ("an hour and a half in", 5400),
        ("bigger", None),
    ],
)
def test_moments(text: str, s: float | None) -> None:
    assert moment(text) == s


@pytest.mark.parametrize(
    ("text", "span"),
    [
        ("no zoom at 0:08", (7, 9)),
        ("from 0:04 to 0:19", (4, 19)),
        ("the first three seconds", (0, 3)),
        ("drop the zoom at the start", (0, 3)),
        ("louder at the end", (55, 58)),
        ("bigger captions", None),
        ("at 9:59", None),  # past the end
    ],
)
def test_parts_of_an_edit(text: str, span: tuple[float, float] | None) -> None:
    assert edit_span(text, 58.0) == span


def _at(name: str, end: str = "2026-12-28 12:00") -> Any:
    return recording(name, datetime.fromisoformat(end).timestamp())


def test_dates_pick_recordings_and_last_night_runs_past_midnight() -> None:
    now = datetime(2026, 12, 22, 14, 0)  # a Tuesday
    recs = [_at(f"/v/{n}.mp4") for n in ("2026-12-18 20-00-00", "2026-12-20 21-00-00", "2026-12-21 21-00-00",
                                         "2026-12-22 01-30-00", "2026-12-21 10-00-00")]  # fmt: skip

    def pick(text: str) -> list[str]:
        w = when(text, now)
        assert w is not None
        return [r.path[8:-4] for r in choose(recs, w)]

    assert pick("last night") == ["12-22 01-30-00", "12-21 21-00-00"]
    assert pick("friday's stream") == ["12-18 20-00-00"]
    assert pick("my last 2 streams") == ["12-22 01-30-00", "12-21 21-00-00"]
    assert pick("the dec 20 stream") == ["12-20 21-00-00"]
    assert when("dec 30", now).day.year == 2025  # type: ignore[union-attr]  # pyright: ignore[reportOptionalMemberAccess]
    assert when("bigger captions", now) is None and when("feb 31", now) is None


def test_a_file_with_no_date_in_its_name_goes_by_when_it_ended() -> None:
    end = datetime(2026, 12, 21, 1, 0).timestamp()
    r = recording("/v/stream.mp4", end, 3 * 3600)
    assert r.start == datetime(2026, 12, 20, 22, 0)


def test_naming_a_style_and_what_is_left_for_the_edit() -> None:
    styles = [("funny", "Funny short"), ("sq", "Square short")]
    assert named_style("a short in my funny style", styles) == "funny"
    assert named_style("use Square short", styles) == "sq"
    assert named_style("in the same style", styles) is None and named_style("a funny short", styles) is None
    assert for_edit("ok make a short of the raid from last night in my Funny short style") == "make a short of the raid"
    assert for_edit("the best moment of tuesday's stream") == "the best moment"


@pytest.mark.parametrize(
    ("text", "intent"),
    [
        ("bigger captions in the second one", "change"),
        ("make the second one shorter", "change"),
        ("make the second short louder", "change"),
        ("open the second one in resolve", "open"),
        ("build the third one too", "build"),
        ("make the third one too", "build"),
        ("make the last two as well", "build"),
        ("ship the ones I ticked", "build"),
        ("show me more", "clips"),
        ("send it to resolve", "open"),
        ("make it shorter", "change"),
        ("how long is the second one", "ask_edit"),
    ],
)
def test_cards_still_on_show_next_to_a_finished_edit(text: str, intent: str) -> None:
    assert route(text, Context(edit_open=True, clips=4, made=2)).intent == intent
