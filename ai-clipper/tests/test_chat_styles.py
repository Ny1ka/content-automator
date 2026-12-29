"""Styles by chat (docs/CHAT_UI_SPEC.md milestone 6), over the real style store, settings and job queue. Only the
learning itself is faked."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from chat.route import Context, route
from chat.style_words import patch, read
from engine.worker import JobContext
from eval.style_eval import STYLES, load, right
from styles import load_pack
from styles.include import asked_for, in_edit, only_asks, with_include
from tests.test_chat_changes import Edit
from tests.test_chat_service import Chat


@pytest.fixture
def chat(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Chat:
    return Chat(tmp_path, monkeypatch)


@pytest.fixture
def edit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Edit:
    return Edit(tmp_path, monkeypatch)


def own(chat: Chat, name: str = "Funny short", *, usual: bool = True) -> str:
    slug = str(chat.call("presets.create", name=name)["slug"])
    if usual:
        chat.call("settings.set", default_preset=slug)
    return slug


def style(chat: Chat, slug: str) -> dict[str, Any]:
    return chat.call("presets.get", slug=slug)["style"]


def usual(chat: Chat) -> str:
    return str(chat.call("settings.get")["default_preset"])


def press(chat: Chat, t: str, action: str, **args: Any) -> None:
    got = chat.call("chat.get", id=t)["messages"]
    m = next(m for m in reversed(got) if action in str([p.get("actions") for p in m["parts"]]))
    chat.call("chat.act", message=m["id"], action=action, args=args)


# ------------------------------------------------------------------ reading


def test_the_practice_messages_are_read() -> None:
    cases = load(heldout=False)
    assert sum(right(c, read(str(c["text"]), STYLES)) for c in cases) >= 58


@pytest.mark.parametrize(
    ("text", "changes"),
    [
        ("ranked recap should have quieter music with louder sound effects", ["quieter music", "louder sounds"]),
        ("no captions no zooms no music in long form", ["no captions", "no zooms", "no music"]),
        ("captions in my usual style are way too small", ["bigger captions"]),
        ("snap zooms instead of slow ones for kitchen", ["snappy zooms"]),
        ("form now on mroe zooms", ["more zooms"]),
        ("the subtitles in kitchen should be green not yellow", ["green captions"]),
    ],
)
def test_changes_to_a_style(text: str, changes: list[str]) -> None:
    assert sorted(c.label for c in read(text, STYLES).changes) == sorted(changes)


@pytest.mark.parametrize(
    "text",
    ["any highlights from saturday's vod I can look through", "make a short of the kitchen part", "bigger captions",
     "which style is this?", "find the clips where I cook in the kitchen"],
)  # fmt: skip
def test_what_isnt_about_a_style(text: str) -> None:
    assert route(text, Context(edit_open=True, styles=STYLES)).intent != "style"


def test_steps_stay_inside_what_a_style_allows() -> None:
    from chat.style_words import Change
    from styles import StylePack

    data = load_pack("shorts_9x16")[0].model_dump()
    named: list[list[str]] = [case["changes"] for case in load(heldout=False) if case["do"] == "change"]
    labels = {label for one in named for label in one}
    for label in sorted(labels | {"black and white"}):
        d = data
        for _ in range(12):  # said again and again
            new = patch(d, Change(label, "much"))
            d = {**d, **{k: {**d[k], **v} for k, v in new.items()}}
            StylePack.model_validate(d)


# ------------------------------------------------------------------ changing one


def test_a_change_to_the_usual_style_and_undo(chat: Chat) -> None:
    slug = own(chat)
    before = style(chat, slug)
    t = chat.send("bigger yellow captions in my usual style from now on")
    assert chat.says(t) == [
        "Funny short has yellow captions and bigger captions now. That's your usual style, so new edits get it."
    ]
    now = style(chat, slug)["captions"]
    assert now["fill"] == "#FFD400" and now["size_px"] > before["captions"]["size_px"]
    chat.send("undo that", t)
    assert chat.says(t)[-1] == "Okay, it's back to how it was." and style(chat, slug) == before
    chat.send("undo that", t)  # nothing about a style is left to undo
    assert style(chat, slug) == before


def test_undo_leaves_a_style_alone_that_changed_again(chat: Chat) -> None:
    slug = own(chat)
    t = chat.send("smaller captions in my usual style")
    chat.call("presets.update", slug=slug, patch={"captions": {"size_px": 60}})
    press(chat, t, "undo_style")
    assert chat.says(t)[-1].startswith("That's been changed again since")
    assert style(chat, slug)["captions"]["size_px"] == 60


def test_undo_never_throws_away_a_style_that_was_worked_on(chat: Chat) -> None:
    for n, new in enumerate(({"zoom": {"scale": 1.4}}, None)):
        t = chat.send("always use yellow captions")
        slug = usual(chat)
        if new:  # something else in it, not what the chat changed
            chat.call("presets.update", slug=slug, patch=new)
        else:
            chat.call("presets.rename", slug=slug, name="Raids")
        press(chat, t, "undo_style")
        assert chat.says(t)[-1].startswith("That's been changed again since"), n
        assert usual(chat) == slug and style(chat, slug)["captions"]["fill"] == "#FFD400"
        chat.call("settings.set", default_preset="none")


def test_undoing_two_changes_one_at_a_time(chat: Chat) -> None:
    t = chat.send("always use yellow captions")
    slug = usual(chat)
    chat.send("always use bigger captions", t)
    press(chat, t, "undo_style")
    press(chat, t, "undo_style")  # the first one, which is exactly as it was made again
    assert usual(chat) == "none" and slug not in [p["slug"] for p in chat.call("presets.list")["presets"]]


def test_undo_gives_the_chat_its_own_style_back(chat: Chat) -> None:
    kitchen, funny = own(chat, "Kitchen", usual=False), own(chat, usual=False)
    t = chat.send("what styles do I have")
    chat.svc.store.update_thread(t, style=kitchen)
    chat.send("make funny short my usual style", t)
    assert usual(chat) == funny and chat.svc.store.thread(t).style is None
    press(chat, t, "undo_style")
    assert usual(chat) == "none" and chat.svc.store.thread(t).style == kitchen


def test_a_new_style_keeps_what_settings_said(chat: Chat) -> None:
    chat.call("settings.set", include={"zooms": "off"})
    chat.send("always use yellow captions")
    made = style(chat, usual(chat))
    assert made["captions"]["fill"] == "#FFD400" and not made["zoom"]["enabled"]


@pytest.mark.parametrize(
    "text",
    [
        "never use zooms when I laugh",
        "always add zooms when I laugh",
        "from now on every time I laugh, zoom in",
        "never use music while I'm singing",
    ],
)
def test_what_only_counts_sometimes_isnt_half_done(chat: Chat, text: str) -> None:
    before = chat.call("settings.get")
    t = chat.send(text)
    assert "didn't get" in chat.says(t)[-1] or "I can" in chat.says(t)[-1], chat.says(t)
    assert chat.call("settings.get") == before and not read("never use zooms when you edit my videos", STYLES).unread


def test_no_zooms_from_now_on_without_a_style_is_a_setting(chat: Chat) -> None:
    t = chat.send("no zooms from now on")
    assert chat.says(t) == ["New edits won't have zooms unless you ask for them."]
    assert chat.call("settings.get")["include"]["zooms"] == "off" and usual(chat) == "none"
    press(chat, t, "undo_style")
    assert chat.call("settings.get")["include"]["zooms"] == "auto"


def test_a_look_without_a_style_makes_one(chat: Chat) -> None:
    t = chat.send("always use yellow captions")
    [said] = chat.says(t)
    assert said.startswith("I saved a style for that, called My style, with yellow captions.")
    slug = usual(chat)
    assert style(chat, slug)["captions"]["fill"] == "#FFD400"
    press(chat, t, "undo_style")
    assert usual(chat) == "none" and slug not in [p["slug"] for p in chat.call("presets.list")["presets"]]


def test_a_built_in_style_becomes_your_own_copy(chat: Chat) -> None:
    t = chat.send("make the captions red in the square short style")
    assert chat.says(t) == [
        "Square short is built in, so I made your own copy, called My square short, with red captions."
    ]
    assert usual(chat) == "none"


def test_what_it_didnt_get_is_said(chat: Chat) -> None:
    own(chat)
    t = chat.send("in my usual style make captions bigger and add a lens flare to it")
    assert "bigger captions" in chat.says(t)[0] and "didn't get" in chat.says(t)[0]


# ------------------------------------------------------------------ the style itself


def test_which_styles_there_are(chat: Chat) -> None:
    own(chat)
    t = chat.send("what styles do I have")
    assert chat.says(t) == [
        "You have one of your own: Funny short (your usual one). "
        "Long-form, Square short and Vertical short are built in."
    ]
    chat.send("what's my usual style like?", t)
    assert chat.says(t)[-1].startswith("Funny short makes vertical shorts with white captions in capitals")


def test_make_usual_rename_copy_and_delete(chat: Chat) -> None:
    slug = own(chat, "Kitchen", usual=False)
    t = chat.send("make kitchen my usual style")
    assert chat.says(t)[-1] == "Kitchen is your usual style now." and usual(chat) == slug
    chat.send("rename kitchen to Cook Time", t)
    assert chat.says(t)[-1] == "Kitchen is called Cook Time now."
    chat.send("duplicate cook time", t)
    assert chat.says(t)[-1] == "I made a copy of Cook Time, called Cook Time copy."
    chat.send("delete the cook time style", t)
    assert chat.parts(t)[-1]["options"] == ["Delete it", "Keep it"] and usual(chat) == slug
    chat.send("yes", t)
    assert chat.says(t)[-1] == "I deleted Cook Time. It was your usual style, so new edits won't use one."
    assert usual(chat) == "none"


def test_keeping_it_deletes_nothing_and_built_in_ones_stay(chat: Chat) -> None:
    slug = own(chat, "Kitchen")
    t = chat.send("delete the kitchen style")
    chat.send("no", t)
    assert slug in [p["slug"] for p in chat.call("presets.list")["presets"]]
    chat.send("delete the square short style", t)
    assert chat.says(t)[-1].startswith("Square short is built in, so it can't be deleted.")


def test_a_rename_without_a_name_asks_for_it(chat: Chat) -> None:
    own(chat, "Kitchen")
    t = chat.send("rename the kitchen style")
    assert chat.says(t)[-1] == "What should Kitchen be called?"
    chat.send("Late Nights", t)
    assert chat.says(t)[-1] == "Kitchen is called Late Nights now."


# ------------------------------------------------------------------ learning


def test_learning_a_style_from_a_link(chat: Chat) -> None:
    def learned(ctx: JobContext) -> dict[str, Any]:
        return {"slug": ctx.job.params["slug"], "measured": 1, "of": 1, "signature": []}

    chat.engine.register("learn", learned)
    t = chat.send("copy the style of this", refs=["https://www.tiktok.com/@cook/video/1"])
    assert chat.says(t) == ["I'll learn the style of that video and save it."]
    chat.work()
    said = chat.says(t)[-1]
    assert said.startswith("I saved that style as cook style. It makes vertical shorts with")
    press(chat, t, "usual_style", slug=chat.parts(t)[-1]["actions"][1]["args"]["slug"])
    assert chat.says(t)[-1] == "cook style is your usual style now."


# ------------------------------------------------------------------ offered


def corrections(edit: Edit, n: int) -> None:
    folder = Path(edit.call("settings.get")["folders"]["styles"]) / "shorts_9x16"
    folder.mkdir(parents=True, exist_ok=True)
    line = '{"kind": "zoom", "key": "scale", "op": "set_param", "old": 1.3, "new": 1.15, "deliverable": "d%d"}\n'
    with (folder / "feedback.jsonl").open("a") as f:
        f.writelines(line % i for i in range(n))


def test_the_third_same_change_is_offered_once(edit: Edit) -> None:
    corrections(edit, 3)
    edit.send("bigger captions", edit.t)
    edit.send("yes", edit.t)
    edit.work()
    assert edit.new()[-1] == "You've made zooms smaller three times. Want that every time?"
    edit.send("yes", edit.t)
    assert edit.new()[-1].startswith("I saved a style for that, called My style, with gentler zooms.")
    edit.send("smaller captions", edit.t)
    edit.send("yes", edit.t)
    edit.work()
    assert "Want that" not in edit.new()[-1]  # dealt with


def test_an_offer_that_was_passed_over_waits_for_new_corrections(edit: Edit) -> None:
    corrections(edit, 3)
    offers: list[bool] = []
    for text, more in (("bigger captions", 0), ("smaller captions", 0), ("bigger captions", 3)):
        corrections(edit, more)
        edit.send(text, edit.t)
        edit.send("yes", edit.t)
        edit.work()
        offers.append("Want that" in edit.new()[-1])
    assert offers == [True, False, True]


def test_yes_settles_only_whats_behind_it(tmp_path: Path) -> None:
    from polish.feedback import settle, suggestions

    pack = load_pack("shorts_9x16")[0]
    size = [{"kind": "caption", "key": "size_px", "old": 80, "new": 100, "deliverable": f"d{i}"} for i in range(3)]
    fill = [
        {"kind": "caption", "key": "fill", "old": "#FFFFFF", "new": "#FF0000", "deliverable": f"d{i}"} for i in range(3)
    ]
    (tmp_path / "feedback.jsonl").write_text("".join(json.dumps(r) + "\n" for r in size + fill))
    assert {s.id for s in suggestions(tmp_path, pack)} == {"captions.bigger", "captions.fill.#FF0000"}
    settle(tmp_path, "captions.bigger")
    assert {s.id for s in suggestions(tmp_path, pack)} == {"captions.fill.#FF0000"}


def test_an_offer_doesnt_get_in_the_way(edit: Edit) -> None:
    corrections(edit, 3)
    edit.send("bigger captions", edit.t)
    edit.send("yes", edit.t)
    edit.work()
    edit.send("no music", edit.t)
    assert not edit.new()[-1].startswith("Okay") and "ask" not in edit.svc.store.thread(edit.t).state


def test_an_empty_spot_is_asked_about_and_filled(edit: Edit, monkeypatch: pytest.MonkeyPatch) -> None:
    from chat.edits import ask_slot

    t = edit.svc.store.thread(edit.t)
    ask_slot(edit.svc, t, edit.current(), [{"id": "m1", "query": "Lisbon", "line": "this is Lisbon", "start_s": 4.0}])
    assert edit.new()[-1] == (
        "I left one spot empty at 0:04. I looked for Lisbon and found nothing good. What should go there?"
    )
    asked: list[dict[str, Any]] = []
    real = edit.svc.call

    def spy(method: str, p: dict[str, Any]) -> Any:
        if method == "polish.request":
            asked.append(p)
        return real(method, p)

    monkeypatch.setattr(edit.svc, "call", spy)
    edit.send("a yellow tram", edit.t)
    assert asked[0]["parts"][0]["text"] == "fill this slot with a yellow tram"


@pytest.mark.parametrize(
    ("text", "intent"),
    [
        ("show my styles", "style"),
        ("use the second one", "pick_other"),
        ("show my notes", "notes"),
        ("a crying cat", "answer"),
        ("a clip of a cat falling", "answer"),
        ("notes app screenshot", "answer"),
    ],
)
def test_an_empty_spot_only_takes_what_could_go_there(text: str, intent: str) -> None:
    assert route(text, Context(edit_open=True, fill_open=True, aside=True)).intent == intent


# ------------------------------------------------------------------ what edits include


def test_asking_for_a_kind_turns_it_on_in_any_style() -> None:
    off = load_pack("shorts_9x16")[0].model_copy(update={"slug": "mine"})
    off = with_include(off, {"music": "off", "pictures": "off"})
    got = with_include(off, {}, "a short of my raid with music and lots of memes")
    assert got.music.enabled and got.inserts.enabled and got.inserts.per_min > 0
    assert with_include(off, {}, "a short of the part where the music stops") == off
    assert with_include(off, {}, "the bit with the memes") == off


def test_what_to_put_in_isnt_what_to_look_for() -> None:
    from engine.edit import understand

    assert understand("a short of my raid with some memes on it").which == "raid"
    assert understand("the part with the music").which == "the music"


def test_a_kind_is_only_said_to_be_in_when_it_is() -> None:
    from eval.polish_fixture import ir

    built = ir()
    assert only_asks("put memes in it") == {"pictures"} and not only_asks("big captions")
    assert "music" in in_edit(built)
    assert "music" not in in_edit(built.model_copy(update={"items": [i for i in built.items if i.kind != "music"]}))


def test_include_switches_what_a_built_in_style_has() -> None:
    pack = load_pack("shorts_9x16")[0]
    out = with_include(pack, {"captions": "off", "pictures": "on", "zooms": "auto"})
    assert not out.captions.enabled and out.inserts.enabled and out.inserts.per_min > 0 and out.zoom == pack.zoom


def test_words_win_over_the_switches() -> None:
    pack = load_pack("shorts_9x16")[0]
    assert with_include(pack, {"captions": "off"}, "a short with big captions").captions.enabled
    assert not with_include(pack, {"captions": "off"}, "a short with no captions").captions.enabled
    assert asked_for("no zooms, add memes and music") == {"pictures", "music"}
