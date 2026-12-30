"""The edits people ask for most, from the message to the finished version, over the real planner (ADR 0049)."""

from __future__ import annotations

from pathlib import Path

import pytest

from chat.answer import plain_error
from chat.changes import open_plan
from edit_ir import EditIR
from engine.edit import LONG_S, understand
from engine.polish import Selection
from tests.test_chat_changes import Edit
from tests.test_chat_changes import edit as edit  # the fixture


def said(ir: EditIR) -> str:
    return " ".join(w.text for c in ir.items if c.kind == "caption" for w in c.words)


def seconds(ir: EditIR) -> float:
    return ir.duration / float(ir.timeline.fps)


def labels(edit: Edit) -> list[str]:
    return [str(o["label"]) for o in edit.plan()["ops"]]


def test_the_part_that_was_named_is_cut_and_nothing_else(edit: Edit) -> None:
    edit.send("cut out the part about the wall", edit.t)
    [line] = edit.plan()["ops"]
    assert line["label"].startswith("Cut ") and "wall" in line["detail"] and "0:0" in line["detail"]
    edit.press("apply")
    edit.work()
    after = said(edit.ir())
    assert "wall" not in after and "ranking every map" in after and "neymar" in after
    assert 0 < 20 - seconds(edit.ir()) < 6


def test_several_at_once_with_what_the_other_readers_know(edit: Edit) -> None:
    edit.send("trim the first 2 seconds, remove the silence and make the captions bigger", edit.t)
    assert labels(edit) == ["Cut 2 seconds", "Cut 5 pauses", "Bigger captions"]


def test_every_time_a_word_is_said_is_one_line(edit: Edit) -> None:
    edit.send("cut every time I say map, and bigger captions", edit.t)
    assert labels(edit) == ["Cut “map”, 2 times", "Bigger captions"]
    line = edit.plan()["ops"][0]
    message = edit.message_of("plan")
    edit.call("chat.act", message=message, action="leave_out",
              args={"ask": line["ask"], "plan_id": edit.plan()["plan_id"]})  # fmt: skip
    assert labels(edit) == ["Bigger captions"]  # both times, not one of them
    edit.send("cut every time I say map", edit.t)
    edit.press("apply")
    edit.work()
    assert " map" not in said(edit.ir())


def test_keeping_one_part_cuts_the_rest(edit: Edit) -> None:
    edit.send("keep only the part about neymar", edit.t)
    assert labels(edit) == ["Keep only one part"]
    edit.press("apply")
    edit.work()
    assert "neymar" in said(edit.ir()) and "wall" not in said(edit.ir()) and seconds(edit.ir()) < 8


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        ("cut the part about giraffes", "I couldn't find the part about giraffes."),
        ("cut the boring parts", "I need to know which part you mean by “cut the boring parts”."),
        ("remove every um", "I didn't hear any filler words."),
        ("cut the first 19.5 seconds", "That would cut nearly all of it, so I left it alone."),
        ("don't cut the part about neymar", "Okay, that stays in."),
    ],
)
def test_what_cant_be_placed_is_said_and_nothing_is_cut(edit: Edit, text: str, answer: str) -> None:
    edit.send(text, edit.t)
    assert edit.new()[-1].startswith(answer) and not edit.parts(edit.t, "plan")


def test_the_rest_is_planned_when_one_part_isnt_there(edit: Edit) -> None:
    edit.send("cut the part about giraffes and trim the first 2 seconds", edit.t)
    assert labels(edit) == ["Cut 2 seconds"] and "I couldn't find the part about giraffes." in edit.new()[-1]


def test_a_second_cut_joins_the_open_plan(edit: Edit) -> None:
    edit.send("remove the silence", edit.t)
    edit.send("and cut the first 2 seconds", edit.t)
    assert sorted(labels(edit)) == ["Cut 2 seconds", "Cut 5 pauses"]


def test_cuts_in_a_new_edit_are_made_before_anyone_sees_it(edit: Edit) -> None:
    svc = edit.engine
    del svc
    cur = edit.current()
    from engine.polish import PolishService

    service = PolishService(edit.svc.facts.store.root)
    ir = edit.ir()
    sel = Selection(str(cur["job"]), str(cur["deliverable"]), ir.version, ir_span(ir))
    u = understand("a short, cut out the part about the wall, remove the silence, cut the part about giraffes")
    done, skipped = service.make_cuts(sel, u.cuts, u.kept)
    after = service.store.load(sel.job, sel.deliverable, service.store.current(sel.job, sel.deliverable) or 0)
    assert done == ["cut out the part about the wall", "remove the silence"] and "wall" not in said(after)
    assert skipped == [{"ask": "cut the part about giraffes", "why": "It isn't in what's said."}]


def ir_span(ir: EditIR):  # noqa: ANN201
    from edit_ir import Span

    return Span(0, ir.duration)


def test_what_to_look_for_and_what_to_cut_stay_apart(tmp_path: Path) -> None:
    u = understand("a short of my raid, cut out the part where I talk about food", long=True)
    assert u.which == "raid" and [e.about for e in u.cuts] == ["food"]
    u = understand("cut out the first 5 seconds")
    assert u.length_s is None and u.cuts and not u.which
    # hours of footage: that's what to find. A clip: that's what to cut.
    for text in ("keep only the part where I win", "cut the part where I win"):
        assert understand(text, long=True).which == "i win" and not understand(text, long=True).cuts
        assert understand(text).which is None and len(understand(text).cuts) == 1
    assert LONG_S > 90
    assert "music" not in understand("cut the part about the music").asked


def test_a_fault_in_the_build_is_not_called_a_download() -> None:
    fault = "1 validation error for EditIR ... see https://errors.pydantic.dev/2.14/v/value_error"
    assert "download" not in plain_error(fault)
    assert "couldn't download" in plain_error("yt-dlp: HTTP Error 403: Forbidden")


def test_what_should_stay_leaves_the_open_plan(edit: Edit) -> None:
    edit.send("cut out the part about the wall and make the captions bigger", edit.t)
    edit.send("don't cut the part about the wall", edit.t)
    assert labels(edit) == ["Bigger captions"] and "Okay, that stays in." in edit.new()[-1]


def test_nothing_is_left_of_a_plan_when_its_only_cut_should_stay(edit: Edit) -> None:
    edit.send("cut out the part about the wall", edit.t)
    assert open_plan(edit.svc, edit.svc.store.thread(edit.t))
    edit.send("don't cut the part about the wall", edit.t)
    assert edit.new()[-1] == "Okay, that stays in."
    assert open_plan(edit.svc, edit.svc.store.thread(edit.t)) is None


def test_a_cut_is_still_a_plan_when_music_is_asked_for_too(edit: Edit) -> None:
    edit.send("remove the music", edit.t)
    edit.press("apply")
    edit.work()
    made = len(edit.jobs())
    edit.send("trim the first 2 seconds and add music", edit.t)
    assert labels(edit) == ["Cut 2 seconds"] and len(edit.jobs()) == made
    assert "This edit was made without music." in edit.new()[-1]
