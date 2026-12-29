"""Changing an edit by talking (docs/CHAT_UI_SPEC.md §5, milestone 3): over the real planner, versions and job queue.
Only the video render is faked."""

from __future__ import annotations

import importlib
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

from chat import answer
from edit_ir import Caption, EditIR, Zoom
from eval.polish_fixture import f
from tests.test_chat_service import ASK, Chat


class Edit(Chat):
    """A chat with a finished 20-second edit open, and Resolve closed."""

    def __init__(self, tmp: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        super().__init__(tmp, monkeypatch)
        self.fail_render = False

        def render(ir: EditIR, video: Path, *, work_dir: Path) -> Any:
            del work_dir
            if self.fail_render:
                raise RuntimeError("no space left on device")
            video.parent.mkdir(parents=True, exist_ok=True)
            video.write_bytes(ir.timeline.name.encode())
            return SimpleNamespace(out=video, render_s=0.1)

        monkeypatch.setattr(importlib.import_module("compile.ffmpeg"), "compile_ffmpeg", render)
        monkeypatch.setattr(importlib.import_module("resolve_api.connect"), "running", lambda: False)
        self.vod("2026-12-20 21-04-11.mp4")
        self.t = self.send(ASK)
        self.work()
        self.start = len(self.says(self.t))

    def new(self) -> list[str]:
        """What the editor said since the edit was done."""
        return self.says(self.t)[self.start :]

    def plan(self) -> dict[str, Any]:
        return self.parts(self.t, "plan")[-1]

    def message_of(self, kind: str) -> str:
        got = self.call("chat.get", id=self.t)["messages"]
        return str(next(m["id"] for m in reversed(got) if any(p["type"] == kind for p in m["parts"])))

    def press(self, action: str, message: str | None = None) -> None:
        self.call("chat.act", message=message or self.message_of("plan"), action=action)

    def current(self) -> dict[str, Any]:
        return self.call("chat.get", id=self.t)["current"]

    def ir(self) -> EditIR:
        c = self.current()
        return self.svc.facts.store.load(c["job"], c["deliverable"], c["version"])


@pytest.fixture
def edit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Edit:
    return Edit(tmp_path, monkeypatch)


def test_a_change_is_shown_first_and_made_when_applied(edit: Edit) -> None:
    edit.send("bigger captions and no zoom at 0:15", edit.t)
    p = edit.plan()
    assert [o["label"] for o in p["ops"]] == ["Bigger captions", "Remove the zoom"] and p["status"] == "open"
    assert edit.new() == ["Here are two changes."] and edit.current()["version"] == 1
    edit.send("yes do it", edit.t)
    assert edit.plan()["status"] == "applying"
    edit.work()
    assert edit.plan()["status"] == "applied" and edit.new()[-1] == "Done: bigger captions and remove the zoom."
    [_, result] = edit.parts(edit.t, "result")
    assert result["view"]["version"] == 2 and result["view"]["video"] and result["view"]["current"]
    [left] = [z for z in edit.ir().items if isinstance(z, Zoom)]  # all of the other one is gone, not the part near 0:15
    assert left.id == "zoom_0001"
    assert not edit.parts(edit.t, "work")[-1]["view"].get("failed")


def test_discard_changes_nothing(edit: Edit) -> None:
    edit.send("bigger captions", edit.t)
    edit.send("nah leave it", edit.t)
    assert edit.plan()["status"] == "discarded" and edit.new()[-1] == "Okay, I left it as it is."
    edit.press("apply")
    edit.work()
    assert edit.current()["version"] == 1 and len(edit.jobs("polish.apply")) == 0
    edit.send("bigger captions", edit.t)
    edit.press("discard")
    assert edit.plan()["status"] == "discarded"


def test_a_new_request_adds_to_the_open_plan_or_replaces_that_part_of_it(edit: Edit) -> None:
    edit.send("bigger captions", edit.t)
    edit.send("and quieter music", edit.t)
    old, new = edit.parts(edit.t, "plan")
    assert old["status"] == "discarded" and [o["label"] for o in new["ops"]] == ["Bigger captions", "Quieter music"]
    edit.send("actually make the captions smaller", edit.t)
    assert [o["label"] for o in edit.plan()["ops"]] == ["Quieter music", "Smaller captions"]


def test_undo_and_back_to_a_version(edit: Edit) -> None:
    edit.send("undo that", edit.t)
    assert edit.new() == ["This is the first version, so there's nothing to undo."]
    for ask in ("bigger captions", "no zoom at 0:15"):
        edit.send(ask, edit.t)
        edit.press("apply")
        edit.work()
    assert edit.current()["version"] == 3
    edit.send("undo that", edit.t)
    assert edit.new()[-1] == "Back to version 2." and edit.current()["version"] == 2
    first, second = edit.parts(edit.t, "plan")
    assert (first["status"], second["status"]) == ("applied", "undone")
    edit.press("apply")  # the same plan again: it's there already, so it takes no work
    assert edit.current()["version"] == 3 and len(edit.jobs("polish.apply")) == 2
    edit.send("go back to the first version", edit.t)
    assert edit.new()[-1] == "Back to version 1." and edit.current()["version"] == 1
    edit.send("go back to version 9", edit.t)
    assert edit.new()[-1] == "There's no version 9. The newest is 3."


def test_the_undo_button_only_takes_back_the_last_change(edit: Edit) -> None:
    for ask in ("bigger captions", "no zoom at 0:15"):
        edit.send(ask, edit.t)
        edit.press("apply")
        edit.work()
    every = edit.call("chat.get", id=edit.t)["messages"]
    messages = [m["id"] for m in every if any(p["type"] == "plan" for p in m["parts"])]
    edit.press("undo", messages[0])
    assert edit.current()["version"] == 3
    edit.press("undo", messages[1])
    assert edit.current()["version"] == 2


def test_the_version_list(edit: Edit) -> None:
    edit.send("bigger captions", edit.t)
    edit.press("apply")
    edit.work()
    rows = edit.call("chat.versions", thread=edit.t)["versions"]
    assert [(r["n"], r["note"], r["current"]) for r in rows] == [
        (2, "bigger captions", True),
        (1, "The first edit", False),
    ]
    rows = edit.call("chat.use_version", thread=edit.t, version=rows[1]["version"])["versions"]
    assert rows[1]["current"] and edit.new()[-1] == "Back to version 1."
    with pytest.raises(ValueError, match="no version"):
        edit.call("chat.use_version", thread=edit.t, version=7)


def test_style_words_in_the_first_message_are_not_versions(edit: Edit) -> None:
    """The edit was saved twice before anyone saw it: what they saw is version 1, and undo stops there."""
    store = edit.svc.facts.store
    c = edit.current()
    v2 = edit.ir().model_copy(update={"version": 2})
    store.save(v2, {"request": "big captions", "base": 1})
    edit.svc.store.update_thread(edit.t, current={**c, "version": 2, "first": 2})
    edit.send("undo that", edit.t)
    assert edit.new() == ["This is the first version, so there's nothing to undo."]
    assert [r["n"] for r in edit.call("chat.versions", thread=edit.t)["versions"]] == [1]


def messages(edit: Edit) -> list[dict[str, Any]]:
    return edit.call("chat.get", id=edit.t)["messages"]


def buttons(m: dict[str, Any]) -> list[dict[str, Any]]:
    parts: list[dict[str, Any]] = m["parts"]
    return [b for p in parts for b in cast("list[dict[str, Any]]", p.get("actions") or [])]


def offered(edit: Edit) -> list[dict[str, Any]]:
    return buttons(messages(edit)[-1])


def pressed(edit: Edit, label: str) -> None:
    m = messages(edit)[-1]
    button = next(b for b in buttons(m) if b["label"] == label)
    edit.call("chat.act", message=m["id"], action=button["id"], args=button["args"])


UNCLEAR = "make the words chonky"  # no rule reads it, and the model isn't sure enough to plan it


def test_words_it_cannot_read_come_with_what_they_may_mean(edit: Edit) -> None:
    edit.send(f"no music at the end, and {UNCLEAR}", edit.t)
    said = edit.new()[-1]
    assert said.endswith("so I left it out. Did you mean one of these?"), said
    assert "Bigger captions" in [b["label"] for b in offered(edit)]
    before = len(edit.parts(edit.t, "plan"))
    pressed(edit, "Bigger captions")
    plans = edit.parts(edit.t, "plan")
    assert len(plans) == before + 1  # one plan with both, in place of the first
    assert [p["status"] for p in plans[-2:]] == ["discarded", "open"]
    assert len(plans[-1]["ops"]) > len(plans[-2]["ops"])
    edit.press("apply")
    edit.work()

    edit.send(UNCLEAR, edit.t)  # from now on it knows
    assert "Did you mean" not in edit.new()[-1] and edit.parts(edit.t, "plan")[-1]["status"] == "open"
    edit.press("discard")  # that was wrong after all: it asks again
    edit.send(UNCLEAR, edit.t)
    assert "Did you mean" in edit.new()[-1]


def test_turning_a_plan_down_in_words_forgets_it_too(edit: Edit) -> None:
    edit.send(UNCLEAR, edit.t)
    pressed(edit, "Bigger captions")
    assert edit.svc.store.wording()
    edit.send("discard the plan", edit.t)
    assert edit.new()[-1] == answer.LEFT_AS_IS and not edit.svc.store.wording()


def test_nothing_readable_is_a_question_with_buttons(edit: Edit) -> None:
    edit.send(UNCLEAR, edit.t)
    assert edit.new()[-1] == f"I didn't get “{UNCLEAR}”. Did you mean one of these?"
    assert 1 <= len(offered(edit)) <= 3
    m = messages(edit)[-1]["id"]
    n = len(messages(edit))
    edit.call("chat.act", message=m, action="meant", args={"ask": 0, "means": "cut the footage, all of it"})
    assert len(messages(edit)) == n  # only what was offered can be pressed
    version = edit.current()["version"]
    edit.send("bigger captions", edit.t)
    edit.press("apply")
    edit.work()
    assert edit.current()["version"] != version
    button = next(buttons(x)[0] for x in messages(edit) if x["id"] == m)
    edit.call("chat.act", message=m, action="meant", args=button["args"])
    assert edit.new()[-1].startswith("This edit is on another version")


def test_what_it_learned_goes_with_the_chat(edit: Edit) -> None:
    edit.send(UNCLEAR, edit.t)
    pressed(edit, "Bigger captions")
    assert edit.svc.store.wording() == {UNCLEAR: "bigger captions"}
    edit.call("chat.delete", id=edit.t)
    assert edit.svc.store.wording() == {}


def test_what_it_did_not_get_is_named(edit: Edit) -> None:
    edit.send("bigger captions, and make it bussin", edit.t)
    assert edit.new() == ["Here's the change. I didn't get “make it bussin”, so I left it out."]
    edit.send("no zoom at 0:06", edit.t)
    assert "no zoom in that part" in edit.new()[-1]
    edit.send("no zoom at 4:10", edit.t)
    assert edit.new()[-1] == "This edit is only 0:20 long, so there's nothing at 4:10. Which part do you mean?"


def test_a_question_with_choices_and_one_without(edit: Edit) -> None:
    edit.send("make it bigger at 0:15", edit.t)
    assert edit.parts(edit.t)[-1]["options"] == ["Captions", "Zoom"]
    edit.send("captions", edit.t)
    assert [o["label"] for o in edit.plan()["ops"]] == ["Bigger captions"]
    edit.send("no, leave it", edit.t)
    edit.send("add a picture at 0:10", edit.t)
    assert edit.new()[-1] == "What should the picture show?"


def test_a_picked_part_is_the_only_thing_that_changes(edit: Edit) -> None:
    edit.send("bigger captions", edit.t, ranges=[{"in_s": 0, "out_s": 5}])
    edit.press("apply")
    edit.work()
    caps = [(c.record.start, c.style.size_px) for c in edit.ir().items if isinstance(c, Caption)]
    assert {start < f(5) for start, size in caps if size > min(s for _, s in caps)} == {True}


def test_a_part_picked_in_another_version_is_refused(edit: Edit) -> None:
    old = {**edit.current(), "in_s": 0, "out_s": 5}
    part = {k: old[k] for k in ("job", "deliverable", "version", "in_s", "out_s")}
    edit.send("bigger captions", edit.t, ranges=[part])
    edit.press("apply")
    edit.work()
    shown = edit.parts(edit.t, "plan")
    assert (shown[-1]["status"], shown[-1]["n"], shown[-1]["undo"]) == ("applied", 2, True)
    assert [p["view"]["current"] for p in edit.parts(edit.t, "result")] == [False, True]
    edit.send("no zooms", edit.t, ranges=[part])
    assert "from version 1" in edit.new()[-1] and "on version 2 now" in edit.new()[-1]
    assert len(edit.parts(edit.t, "plan")) == len(shown)
    edit.press("undo")
    assert (edit.plan()["status"], edit.plan()["undo"]) == ("undone", False)


def test_several_parts_with_notes_make_one_plan(edit: Edit) -> None:
    ranges = [{"in_s": 0, "out_s": 5, "note": "bigger captions"}, {"in_s": 14, "out_s": 17, "note": "no zoom"}]
    edit.send("", edit.t, ranges=ranges)
    assert [o["label"] for o in edit.plan()["ops"]] == ["Bigger captions", "Remove the zoom"]
    edit.send("do these", edit.t, ranges=ranges)
    assert [o["label"] for o in edit.plan()["ops"]] == ["Bigger captions", "Remove the zoom"]
    with pytest.raises(ValueError, match="what to change"):
        edit.call("chat.send", text="", thread=edit.t, ranges=[{"in_s": 0, "out_s": 5}])


def test_notes_from_the_timeline(edit: Edit) -> None:
    edit.daemon.methods["polish.selection"] = lambda _p: {"state": "offline"}
    edit.send("do my notes", edit.t)
    assert edit.new()[-1].startswith("Resolve isn't open")
    c = edit.current()
    edit.daemon.methods["polish.selection"] = lambda _p: {
        "state": "ok", "job": c["job"], "deliverable": c["deliverable"], "version": 1, "fps": 60.0,
        "reviews": [{"in": f(0), "out": f(5), "note": "captions bigger here"},
                    {"in": f(14), "out": f(17), "note": "no zoom"}],
    }  # fmt: skip
    edit.send("do my notes", edit.t)
    assert [o["label"] for o in edit.plan()["ops"]] == ["Bigger captions", "Remove the zoom"]


def test_a_change_that_fails_can_be_applied_again(edit: Edit) -> None:
    """The render failed: nothing was changed, and trying again makes one version."""
    edit.fail_render = True
    edit.send("bigger captions", edit.t)
    edit.press("apply")
    edit.work()
    assert "out of disk space" in edit.new()[-1]
    assert edit.current()["version"] == 1 and edit.plan()["status"] == "open"
    edit.fail_render = False
    failed = edit.call("chat.get", id=edit.t)["messages"][-1]["id"]
    edit.press("retry", failed)
    edit.work()
    c = edit.current()
    assert edit.svc.facts.store.versions(c["job"], c["deliverable"]) == [1, 2] and c["version"] == 2
    assert edit.plan()["status"] == "applied"


def test_a_plan_survives_a_restart(edit: Edit) -> None:
    edit.send("bigger captions", edit.t)
    edit.boot()
    edit.svc.resume()
    assert edit.plan()["status"] == "open"
    edit.send("yes", edit.t)
    edit.work()
    assert edit.current()["version"] == 2


def test_a_request_during_a_change_waits_and_builds_on_it(edit: Edit) -> None:
    edit.send("bigger captions", edit.t)
    edit.press("apply")
    edit.send("no zoom at 0:15", edit.t)
    assert edit.new()[-1] == "I'm still making the last change. I'll plan this one as soon as it's in."
    edit.work()
    p = edit.plan()
    assert p["version"] == 2 and [o["label"] for o in p["ops"]] == ["Remove the zoom"] and p["status"] == "open"


def test_stopping_a_change_keeps_the_plan(edit: Edit) -> None:
    edit.send("bigger captions", edit.t)
    edit.press("apply")
    edit.call("chat.stop", thread=edit.t)
    assert edit.plan()["status"] == "open" and edit.current()["version"] == 1
    edit.press("apply")
    edit.work()
    assert edit.current()["version"] == 2


def test_the_same_moment_in_another_shape_or_length(edit: Edit) -> None:
    edit.send("now a square one", edit.t)
    job = edit.jobs()[-1]
    assert job.params["window"] == [4360, 4418] and job.params["fit"] and "square" in job.params["guidance"]
    edit.work()
    edit.send("make it 30 seconds", edit.t)
    job = edit.jobs()[-1]
    assert job.params["window"] == [4360, 4418] and "30 seconds" in job.params["guidance"]


@pytest.mark.parametrize(
    ("question", "want"),
    [
        ("how long is it?", "It's 20 seconds long."),
        ("is this vertical?", "It's vertical, 1080 by 1920."),
        ("why this part?", "It's the closest match I found to where you lose to the bot. It's 1:12:40"),
        ("which style is this?", "I made it without a saved style."),
        ("how many zooms does it have?", "It has two zooms."),
        ("what did you change?", "Nothing yet. This is the first version."),
    ],
)
def test_questions_about_the_edit(edit: Edit, question: str, want: str) -> None:
    edit.send(question, edit.t)
    assert edit.new()[-1].startswith(want)


def test_what_happened_to_hand_edits_is_said() -> None:
    from chat.answer import changed

    ops = [{"label": "Bigger captions"}]
    kept = changed({"reconciled": 2, "timeline": "short_v3", "resolve": {}}, ops)
    fresh = changed({"warning": "x", "timeline": "short_v2", "resolve": {}}, ops)
    assert "I kept what you changed by hand" in kept and "Yours is still there" in fresh
    assert "as you left it" in changed({"resolve_error": "x", "clash": True}, ops)


# ------------------------------------------------------------------ found by the review of milestone 3


def test_undo_during_the_render_changes_nothing(edit: Edit, monkeypatch: pytest.MonkeyPatch) -> None:
    module = importlib.import_module("compile.ffmpeg")
    render = module.compile_ffmpeg

    def stopped(*a: Any, **k: Any) -> Any:
        edit.send("undo that", edit.t)
        return render(*a, **k)

    monkeypatch.setattr(module, "compile_ffmpeg", stopped)
    edit.send("bigger captions", edit.t)
    edit.press("apply")
    edit.work()
    assert edit.new()[-1] == "Stopped. Nothing was changed."
    c = edit.current()
    assert edit.svc.facts.store.versions(c["job"], c["deliverable"]) == [1] and edit.plan()["status"] == "open"


def test_a_stop_after_the_version_was_saved_takes_it_back(edit: Edit, monkeypatch: pytest.MonkeyPatch) -> None:
    """In Resolve the version is saved before the timeline is patched."""
    api = importlib.import_module("engine.polish_api")

    def in_resolve(svc: Any, pending: Any, work: Path) -> dict[str, Any]:
        del work
        new = svc.save(pending)[1]
        edit.send("undo that", edit.t)
        return {"version": new.version, "timeline": new.timeline.name}

    def not_there(*_a: object) -> None:
        return None

    monkeypatch.setattr(importlib.import_module("resolve_api.connect"), "running", lambda: True)
    monkeypatch.setattr(api, "apply_in_resolve", in_resolve)
    monkeypatch.setattr(api, "finish_in_resolve", not_there)
    edit.send("bigger captions", edit.t)
    edit.press("apply")
    edit.work()
    c = edit.current()
    assert edit.svc.facts.store.current(c["job"], c["deliverable"]) == 1 and edit.plan()["status"] == "undone"


def test_a_change_made_elsewhere_while_it_waited_is_not_left_out(edit: Edit) -> None:
    edit.send("bigger captions", edit.t)
    c = edit.current()
    other = edit.call("polish.request", job=c["job"], deliverable=c["deliverable"],
                      parts=[{"in_s": 14, "out_s": 17, "text": "no zoom"}], ai=False)  # fmt: skip
    edit.press("apply")
    engine = importlib.import_module("engine.polish")
    service = engine.PolishService(edit.svc.facts.store.root)
    service.save(service.take(other["plan_id"]))
    edit.work()
    assert "changed while that was waiting" in edit.new()[-1]
    store = edit.svc.facts.store
    assert store.versions(c["job"], c["deliverable"]) == [1, 2] and store.current(c["job"], c["deliverable"]) == 2
    assert edit.plan()["status"] == "expired"


@pytest.mark.parametrize("text", ["no zoom at 40 seconds", "no zoom at 0:40", "no zoom after 40 sec"])
def test_a_time_past_the_end_changes_nothing(edit: Edit, text: str) -> None:
    edit.send(text, edit.t)
    assert "0:20" in edit.new()[-1] and not edit.parts(edit.t, "plan")
    edit.send("", edit.t, ranges=[{"in_s": 0, "out_s": 5, "note": text}])
    assert not edit.parts(edit.t, "plan")


def test_a_time_it_cannot_place_is_not_the_whole_edit(edit: Edit) -> None:
    edit.send("no zoom after half a minute", edit.t)
    assert not edit.parts(edit.t, "plan")


def test_an_answer_after_the_version_changed_is_not_used(edit: Edit) -> None:
    edit.send("bigger captions", edit.t)
    edit.press("apply")
    edit.work()
    edit.send("make it bigger", edit.t, ranges=[{"in_s": 0, "out_s": 5}])
    plans = len(edit.parts(edit.t, "plan"))
    edit.call("chat.use_version", thread=edit.t, version=1)
    edit.send("captions", edit.t)
    assert len(edit.parts(edit.t, "plan")) == plans


def test_revising_one_change_keeps_the_others(edit: Edit) -> None:
    edit.send("bigger captions and quieter music", edit.t)
    before = [o["kind"] for o in edit.plan()["ops"]]
    edit.send("actually smaller captions", edit.t)
    assert sorted(o["kind"] for o in edit.plan()["ops"]) == sorted(before) == ["caption", "music"]
    assert "Smaller captions" in [o["label"] for o in edit.plan()["ops"]]


def test_a_plan_left_applying_can_be_applied_after_a_restart(edit: Edit) -> None:
    edit.send("bigger captions", edit.t)
    edit.svc.store.update_part(edit.message_of("plan"), 1, applying=True)
    edit.svc.state(edit.t, plan=None)
    assert edit.plan()["status"] == "applying"
    edit.boot()
    edit.svc.resume()
    assert edit.plan()["status"] == "open"
    edit.send("yes", edit.t)
    edit.work()
    assert edit.current()["version"] == 2


@pytest.mark.parametrize(
    ("said", "want"),
    [("widescreen", "long"), ("16x9", "long"), ("16:9", "long"), ("landscape", "long"), ("horizontal", "long"),
     ("long-form", "long"), ("square", "square"), ("1x1", "square"), ("portrait", "short"), ("9x16", "short"),
     ("vertical", "short")],
)  # fmt: skip
def test_every_shape_the_chat_hears_is_one_the_editor_makes(said: str, want: str) -> None:
    from chat.route import _SHAPE_WORD  # pyright: ignore[reportPrivateUsage]
    from engine.edit import understand

    assert _SHAPE_WORD.search(said) and understand(f"now a {said} one").format == want


def test_an_answer_is_only_for_the_change_that_asked(edit: Edit) -> None:
    edit.send("add a picture and add a sound", edit.t)
    assert edit.new()[-1] == "What should the picture show?"
    edit.send("a trophy", edit.t)
    assert edit.new()[-1] == "Which sound?"
    option = edit.svc.store.thread(edit.t).state["ask"]["options"][0]
    assert [a["answers"]["value"] for a in option["args"]["asks"]] == ["a trophy", "pop"]


def test_an_open_plan_stays_with_its_own_edit(edit: Edit) -> None:
    from polish.edit import rebuild

    edit.svc.facts.store.save(rebuild(edit.ir(), job="another"), {"request": "build"})
    edit.send("quieter music", edit.t)
    part = {"in_s": 0, "out_s": 5, "job": "another", "deliverable": edit.current()["deliverable"], "version": 1}
    edit.send("bigger captions", edit.t, ranges=[part])
    assert edit.plan()["job"] == "another"
    assert [o["label"] for o in edit.plan()["ops"]] == ["Bigger captions"]


def test_one_line_of_a_plan_can_be_left_out(edit: Edit) -> None:
    edit.send("bigger captions, no zoom at 0:15, and turn me down a touch", edit.t)
    p, m = edit.plan(), edit.message_of("plan")
    assert [o["ask"] for o in p["ops"]] == [0, 1, 2]
    assert [o.get("said") for o in p["ops"]] == [None, None, "turn me down a touch"]  # only what was a guess
    out = {"ask": 2, "plan_id": p["plan_id"]}
    edit.call("chat.act", message=m, action="leave_out", args=out)
    after = edit.plan()
    assert [o["label"] for o in after["ops"]] == ["Bigger captions", "Remove the zoom"]
    assert edit.message_of("plan") == m and len(edit.parts(edit.t, "plan")) == 1 and after["status"] == "open"
    assert edit.new() == ["Here are two changes."]
    edit.call("chat.act", message=m, action="leave_out", args={**out, "ask": 0})  # pressed on the card as it was
    assert len(edit.plan()["ops"]) == 2
    edit.press("apply")
    edit.work()
    assert edit.new()[-1] == "Done: bigger captions and remove the zoom."


def test_leaving_out_the_last_line_drops_the_plan_and_learned_words(edit: Edit) -> None:
    edit.send(UNCLEAR, edit.t)
    pressed(edit, "Bigger captions")
    p = edit.plan()
    assert p["ops"][0]["said"] == UNCLEAR and edit.svc.store.wording()
    edit.call("chat.act", message=edit.message_of("plan"), action="leave_out", args={"ask": 0, "plan_id": p["plan_id"]})
    assert edit.plan()["status"] == "discarded" and not edit.svc.store.wording()


def test_a_plan_never_outlives_a_line_it_needs(edit: Edit) -> None:
    edit.send("add a zoom at 0:08 and make the zoom bigger at 0:08", edit.t)
    p, m = edit.plan(), edit.message_of("plan")
    assert len(p["ops"]) == 2
    edit.call("chat.act", message=m, action="leave_out", args={"ask": 0, "plan_id": p["plan_id"]})
    assert edit.plan()["status"] == "discarded"
    edit.press("apply")
    assert not edit.jobs("polish.apply")


def test_leaving_out_a_line_keeps_what_was_not_read(edit: Edit) -> None:
    edit.send(f"no zoom at 0:15, bigger captions, and {UNCLEAR}", edit.t)
    p = edit.plan()
    edit.call("chat.act", message=edit.message_of("plan"), action="leave_out", args={"ask": 0, "plan_id": p["plan_id"]})
    assert UNCLEAR in edit.new()[-1] and offered(edit)
    assert [o["label"] for o in edit.plan()["ops"]] == ["Bigger captions"]
