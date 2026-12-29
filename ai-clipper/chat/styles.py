"""Styles from the chat (docs/CHAT_UI_SPEC.md §5, milestone 6): learn one from videos, change what's in one, say which
is the usual one, and list, describe, rename, copy or delete them. Also what the editor offers by itself: a change made
three times over as a change to the style.

A style is changed right away, without a plan card: it changes no video, and Undo puts back exactly what was there.
A built-in style can't be changed, so a change to one makes the user their own copy, and says so.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Callable, Mapping, Sequence
from typing import TYPE_CHECKING, Any

from polish.feedback import REPEATS
from styles.include import AUTO, KINDS, ON, switch

from . import answer
from .edits import NO_STYLE, chat_style, style_name
from .refer import norm
from .store import Message, Part, Thread
from .style_words import NONE, Change, Want, differs, patch, read, says

if TYPE_CHECKING:
    from .service import ChatService, Turn

log = logging.getLogger("chat.styles")

BASE = "shorts_9x16"
MINE = "My style"
_SETTING = {"captions": "captions", "zooms": "zooms", "sounds": "sounds", "pictures": "pictures", "music": "music"}


def rows(svc: ChatService) -> list[dict[str, Any]]:
    return list(svc.call("presets.list", {})["presets"])


def usual(svc: ChatService) -> str:
    return str(svc.call("settings.get", {})["default_preset"])


def do_style(svc: ChatService, turn: Turn) -> None:
    a = turn.args
    if a.get("learn"):
        learn(svc, turn)
    elif a.get("undo"):
        undo_last(svc, turn)
    elif a.get("patch"):  # yes to "Want that in Funny short?"
        change_style(svc, turn.thread, str(a["slug"]), dict(a["patch"]), str(a["said"]), dismiss=a.get("dismiss"))
    elif a.get("dismiss"):
        svc.call("polish.dismiss", dict(a["dismiss"]))
        svc.say(turn.thread.id, answer.WONT_ASK_AGAIN)
    elif a.get("delete"):
        delete(svc, turn.thread, str(a["delete"]))
    elif a.get("rename"):
        rename(svc, turn.thread, str(a["rename"]), str(a.get("name") or ""))
    else:
        want = read(turn.text, [(str(r["slug"]), str(r["name"])) for r in rows(svc)])
        _DOES[want.do](svc, turn, want)


def _which(svc: ChatService, turn: Turn, want: Want) -> str:
    """The style meant: the one named, this chat's for "this style", else the usual one."""
    if want.style:
        return want.style
    here = chat_style(svc, turn.thread)
    pointed = any(f"{x} style" in norm(turn.text) for x in ("this", "that"))
    return here.slug if here and pointed else usual(svc)


# ------------------------------------------------------------------ learning one


def learn(svc: ChatService, turn: Turn) -> None:
    from .refer import named_style

    refs = turn.refs
    if not refs:
        svc.say(turn.thread.id, answer.WHICH_VIDEOS)
        return
    every = rows(svc)
    mine = [(str(r["slug"]), str(r["name"])) for r in every if not r["builtin"]]
    into = named_style(turn.text, mine)
    if into is None:
        name = style_name(refs, [str(r["name"]) for r in every])
        slug = str(svc.call("presets.create", {"name": name, "base": BASE})["slug"])
    else:
        slug, name = into, dict(mine)[into]
    unusable: list[str] = []
    have = {str(r.get("value")) for r in svc.call("presets.get", {"slug": slug})["references"]}
    for ref in refs:
        if ref in have:
            continue
        try:
            svc.call("presets.addRef", {"slug": slug, "value": ref})
        except ValueError as err:
            unusable.append(str(err))
    if len(unusable) == len(refs):
        if into is None:
            svc.call("presets.delete", {"slug": slug})
        svc.say(turn.thread.id, answer.refused(unusable[0]))
        return
    say = {"learn": answer.those_videos(len(refs)), "slug": slug, "new": into is None}
    svc.start(turn.thread.id, answer.before_learning(len(refs), None if into is None else name),
              "presets.learn", {"slug": slug}, say)  # fmt: skip


def end_learn(svc: ChatService, t: Thread, m: Message, part: Part, job: dict[str, Any]) -> None:
    del m
    slug = str(part["params"]["slug"])
    result: dict[str, Any] = job.get("result") or {}
    try:
        got: dict[str, Any] = svc.call("presets.get", {"slug": slug})
    except ValueError:  # deleted while it was learning
        svc.say(t.id, answer.STYLE_GONE)
        return
    name = str(got["name"])
    actions = [{"id": "rename_style", "label": "Rename", "args": {"slug": slug, "name": name}}]
    if usual(svc) != slug:
        actions.append({"id": "usual_style", "label": "Use it every time", "args": {"slug": slug}})
    text = answer.learned_style(name, got["style"], new=bool(part["say"].get("new")))
    if missed := int(result.get("of") or 0) - int(result.get("measured") or 0):
        text = f"{text} {answer.not_measured(missed)}"
    svc.store.update_thread(t.id, style=slug)  # what's asked for next in this chat is in it
    svc.say(t.id, text, actions=actions)


# ------------------------------------------------------------------ changing one


def change(svc: ChatService, turn: Turn, want: Want) -> None:
    if not want.changes:
        svc.say(turn.thread.id, answer.didnt_get_style_change(want.unread))
        return
    slug = _which(svc, turn, want)
    builtin = {str(r["slug"]) for r in rows(svc) if r["builtin"]}
    switches = [c for c in want.changes if c.label.split()[0] in ("no", "add")]
    # with no style of their own in use, "no zooms from now on" is what Settings calls what edits include
    if len(switches) == len(want.changes) and (slug == NO_STYLE or slug in builtin and slug == usual(svc)):
        include(svc, turn.thread, switches, want.unread)
        return
    base = _base(svc, turn.thread) if slug == NO_STYLE else slug
    style: dict[str, Any] = _full(svc, base)
    if base in builtin:
        _merge(style, _included(svc, style))
    whole: dict[str, Any] = {}
    did: list[Change] = []
    already: list[Change] = []
    for c in want.changes:
        p = patch(style, c)
        if not p or not differs(style, p):
            already.append(c)
            continue
        did.append(c)
        _merge(whole, p)
        _merge(style, p)
    if not did:
        svc.say(turn.thread.id, answer.style_already(_name(svc, base), [says(c) for c in already], want.unread))
        return
    tail = answer.style_leftovers([says(c) for c in already], want.unread)
    change_style(svc, turn.thread, slug, whole, answer.join([says(c) for c in did]), tail=tail)


def change_style(
    svc: ChatService, t: Thread, slug: str, new: dict[str, Any], said: str, *, tail: str = "",
    dismiss: Mapping[str, Any] | None = None,
) -> None:  # fmt: skip
    """Make the change and say so, with Undo. A built-in style, or none, becomes a style of the user's own first."""
    before = usual(svc)
    every = {str(r["slug"]): r for r in rows(svc)}
    if slug != NO_STYLE and slug not in every:
        svc.say(t.id, answer.STYLE_GONE)
        return
    args: dict[str, Any] = {}
    if slug == NO_STYLE or every[slug]["builtin"]:
        base = _base(svc, t) if slug == NO_STYLE else slug
        name = _free(MINE if slug == NO_STYLE else f"My {str(every[slug]['name']).lower()}", every)
        own = str(svc.call("presets.create", {"name": name, "base": base})["slug"])
        args |= {"made": True, "chat_was": t.style}
        if seed := _included(svc, _full(svc, own)):  # a style of their own no longer follows Settings
            svc.call("presets.update", {"slug": own, "patch": seed})
        if before == slug:
            svc.call("settings.set", {"default_preset": own})
            args["usual"] = before
        text = answer.own_copy(name, said, None if slug == NO_STYLE else str(every[slug]["name"]),
                               str(every[base]["aspect"]), usual=before == slug)  # fmt: skip
        if t.style == slug:
            svc.store.update_thread(t.id, style=own)
        slug = own
    else:
        text = answer.style_changed(str(every[slug]["name"]), said, usual=before == slug)
    args |= {"slug": slug, "was": svc.call("presets.values", {"slug": slug, "patch": new}), "now": new}
    svc.call("presets.update", {"slug": slug, "patch": new})
    if args.get("made"):
        args["as_made"] = _mark(svc, slug)
    if dismiss:  # it's in the style now, so the corrections before it have been dealt with
        svc.call("polish.dismiss", {**dismiss, "accepted": True})
    _done(svc, t, f"{text} {tail}".strip(), args)


def include(svc: ChatService, t: Thread, changes: Sequence[Change], unread: Sequence[str]) -> None:
    was: dict[str, str] = dict(svc.call("settings.get", {})["include"])
    now = {_SETTING[c.label.split(" ", 1)[1]]: "off" if c.label.startswith("no ") else "on" for c in changes}
    if all(was.get(k) == v for k, v in now.items()):
        svc.say(t.id, answer.include_already(now))
        return
    svc.call("settings.set", {"include": now})
    text = f"{answer.edits_include(now)} {answer.style_leftovers([], unread)}".strip()
    _done(svc, t, text, {"include": {k: was[k] for k in now}, "included": now})


def _done(svc: ChatService, t: Thread, text: str, args: dict[str, Any]) -> None:
    svc.say(t.id, text, actions=[{"id": "undo_style", "label": "Undo", "args": args}], undoes="style")
    svc.tell(t.id)


def _included(svc: ChatService, style: Mapping[str, Any]) -> dict[str, Any]:
    """What Settings says edits include, where a built-in style does something else."""
    said: dict[str, str] = svc.call("settings.get", {})["include"]
    out: dict[str, Any] = {}
    for kind, (part, _) in KINDS.items():
        if said[kind] == AUTO:
            continue
        p = switch(part, said[kind] == ON, style)
        if differs(style, p):
            out |= p
    return out


def _mark(svc: ChatService, slug: str) -> str:
    """Changes with anything about a style: its name, its values, or the videos it learns from."""
    got: dict[str, Any] = svc.call("presets.get", {"slug": slug})
    what = [got["name"], got["style"], [r["value"] for r in got["references"]]]
    return hashlib.sha256(json.dumps(what, sort_keys=True, default=str).encode()).hexdigest()


def _full(svc: ChatService, slug: str) -> dict[str, Any]:
    """Every value of a style, also the ones its file leaves to the default."""
    from styles import StylePack

    return StylePack.model_validate(svc.call("presets.get", {"slug": slug})["style"]).model_dump()


def _base(svc: ChatService, t: Thread) -> str:
    """The built-in style a first one of their own starts from: the shape of the edit that's open."""
    if t.current:
        slug = svc.facts.built_with(t.current)
        if slug and any(r["slug"] == slug and r["builtin"] for r in rows(svc)):
            return slug
    return BASE


def _name(svc: ChatService, slug: str) -> str:
    return next((str(r["name"]) for r in rows(svc) if r["slug"] == slug), "that style")


def _free(name: str, every: Mapping[str, dict[str, Any]]) -> str:
    used = {str(r["name"]).casefold() for r in every.values()}
    out, n = name, 2
    while out.casefold() in used:
        out, n = f"{name} {n}", n + 1
    return out


def _merge(into: dict[str, Any], new: Mapping[str, Any]) -> None:
    for part, values in new.items():
        into[part] = {**into.get(part, {}), **values}


# ------------------------------------------------------------------ taking it back


def undo_style(svc: ChatService, t: Thread, m: Message, args: dict[str, Any]) -> None:
    """The Undo button under a change to a style. Only what that change set is put back."""
    i = next((i for i, p in enumerate(m.parts) if p.get("undoes") == "style"), None)
    if i is None:
        return
    args = dict(m.parts[i]["actions"][0]["args"])  # what was stored, not what was sent
    try:
        text = _put_back(svc, t, args)
    except (ValueError, KeyError):
        text = answer.STYLE_MOVED_ON
    svc.store.update_part(m.id, i, actions=[], undoes=None)
    svc.redraw(m.id)
    svc.say(t.id, text)
    svc.tell(t.id)


def _put_back(svc: ChatService, t: Thread, a: dict[str, Any]) -> str:
    if "include" in a:
        now: dict[str, str] = svc.call("settings.get", {})["include"]
        if any(now.get(k) != v for k, v in a["included"].items()):
            return answer.STYLE_MOVED_ON
        svc.call("settings.set", {"include": a["include"]})
        return answer.PUT_BACK
    if "usual_was" in a:
        if usual(svc) != a["slug"]:
            return answer.STYLE_MOVED_ON
        svc.call("settings.set", {"default_preset": a["usual_was"]})
        if a.get("chat_was") and svc.store.thread(t.id).style is None:
            svc.store.update_thread(t.id, style=a["chat_was"])
        return answer.usual_again(None if a["usual_was"] == NO_STYLE else _name(svc, a["usual_was"]))
    slug = str(a["slug"])
    if a.get("made") and a.get("as_made") != _mark(svc, slug):  # it's become a style worth keeping
        return answer.STYLE_MOVED_ON
    svc.call("presets.putBack", {"slug": slug, "was": a["was"], "now": a["now"]})
    if not a.get("made"):
        return answer.PUT_BACK
    name = _name(svc, slug)
    if usual(svc) == slug:
        svc.call("settings.set", {"default_preset": a.get("usual", NO_STYLE)})
    if svc.store.thread(t.id).style == slug:
        svc.store.update_thread(t.id, style=a.get("chat_was"))
    svc.call("presets.delete", {"slug": slug})
    return answer.copy_removed(name)


def undo_last(svc: ChatService, turn: Turn) -> None:
    """ "undo that", right after a style was changed."""
    m = last_change(svc, turn.thread)
    if m is None:
        svc.say(turn.thread.id, answer.NOTHING_TO_UNDO)
        return
    undo_style(svc, turn.thread, m, {})


def last_change(svc: ChatService, t: Thread) -> Message | None:
    """The change to a style that's the last thing the editor said."""
    m = next((m for m in reversed(svc.store.messages(t.id, limit=4)) if m.role == "editor"), None)
    return m if m is not None and any(p.get("undoes") == "style" for p in m.parts) else None


# ------------------------------------------------------------------ the style itself


def make_usual(svc: ChatService, turn: Turn, want: Want) -> None:
    set_usual(svc, turn.thread, NO_STYLE if want.style in (None, NONE) else str(want.style))


def set_usual(svc: ChatService, t: Thread, slug: str) -> None:
    was = usual(svc)
    name = None if slug == NO_STYLE else _name(svc, slug)
    if was == slug:
        svc.say(t.id, answer.usual_already(name))
        return
    svc.call("settings.set", {"default_preset": slug})
    svc.store.update_thread(t.id, style=None)  # "from now on" counts here too, over what the strip had
    _done(svc, t, answer.usual_now(name), {"slug": slug, "usual_was": was, "chat_was": t.style})


def usual_button(svc: ChatService, t: Thread, m: Message, args: dict[str, Any]) -> None:
    del m
    slug = str(args.get("slug") or "")
    if any(r["slug"] == slug for r in rows(svc)):
        set_usual(svc, t, slug)
    else:
        svc.say(t.id, answer.STYLE_GONE)


def ask_rename(svc: ChatService, turn: Turn, want: Want) -> None:
    slug = _which(svc, turn, want)
    if slug == NO_STYLE:
        svc.say(turn.thread.id, answer.NO_USUAL)
    elif _builtin(svc, slug):
        svc.say(turn.thread.id, answer.built_in(_name(svc, slug), "renamed"))
    elif not want.name:
        svc.ask(turn, f"What should {_name(svc, slug)} be called?", [],
                fill={"intent": "style", "args": {"rename": slug}, "key": "name"})  # fmt: skip
    else:
        rename(svc, turn.thread, slug, want.name)


def rename(svc: ChatService, t: Thread, slug: str, name: str) -> None:
    was = _name(svc, slug)
    try:
        now = str(svc.call("presets.rename", {"slug": slug, "name": name})["name"])
    except ValueError as err:
        svc.say(t.id, answer.not_renamed(str(err)))
        return
    svc.say(t.id, f"{was} is called {now} now.")
    svc.tell(t.id)


def ask_delete(svc: ChatService, turn: Turn, want: Want) -> None:
    slug = _which(svc, turn, want)
    if slug == NO_STYLE:
        svc.say(turn.thread.id, answer.NO_USUAL)
        return
    name = _name(svc, slug)
    if _builtin(svc, slug):
        svc.say(turn.thread.id, answer.built_in(name, "deleted"))
        return
    svc.ask(turn, answer.delete_style(name), [
        {"label": "Delete it", "intent": "style", "args": {"delete": slug}, "yes": True},
        {"label": "Keep it", "intent": "discard", "yes": False},
    ])  # fmt: skip


def delete(svc: ChatService, t: Thread, slug: str) -> None:
    name, was_usual = _name(svc, slug), usual(svc) == slug
    if was_usual:
        svc.call("settings.set", {"default_preset": NO_STYLE})
    try:
        svc.call("presets.delete", {"slug": slug})
    except ValueError:
        svc.say(t.id, answer.STYLE_GONE)
        return
    if svc.store.thread(t.id).style == slug:
        svc.store.update_thread(t.id, style=None)
    svc.say(t.id, answer.style_deleted(name, usual=was_usual))
    svc.tell(t.id)


def copy(svc: ChatService, turn: Turn, want: Want) -> None:
    slug = _which(svc, turn, want)
    if slug == NO_STYLE:
        svc.say(turn.thread.id, answer.NO_USUAL)
        return
    made = svc.call("presets.duplicate", {"slug": slug})
    svc.say(turn.thread.id, f"I made a copy of {_name(svc, slug)}, called {made['name']}.",
            actions=[{"id": "rename_style", "label": "Rename",
                      "args": {"slug": made["slug"], "name": made["name"]}}])  # fmt: skip


def list_them(svc: ChatService, turn: Turn, want: Want) -> None:
    del want
    now = usual(svc)
    every = rows(svc)
    mine = [str(r["name"]) for r in every if not r["builtin"]]
    others = [str(r["name"]) for r in every if r["builtin"]]
    name = next((str(r["name"]) for r in every if r["slug"] == now), None)
    svc.say(turn.thread.id, answer.styles_are(mine, others, name))


def describe(svc: ChatService, turn: Turn, want: Want) -> None:
    slug = _which(svc, turn, want)
    if slug == NO_STYLE:
        svc.say(turn.thread.id, answer.NO_USUAL)
        return
    got: dict[str, Any] = svc.call("presets.get", {"slug": slug})
    svc.say(turn.thread.id, answer.style_is(str(got["name"]), _full(svc, slug), refs=len(got["references"]),
                                            builtin=bool(got["builtin"]), usual=usual(svc) == slug))  # fmt: skip


def _builtin(svc: ChatService, slug: str) -> bool:
    return any(r["slug"] == slug and r["builtin"] for r in rows(svc))


_DOES: dict[str, Callable[[ChatService, Turn, Want], None]] = {
    "change": change, "usual": make_usual, "rename": ask_rename, "delete": ask_delete, "copy": copy,
    "list": list_them, "describe": describe,
}  # fmt: skip


# ------------------------------------------------------------------ offered by the editor


def suggest(svc: ChatService, t: Thread, cur: Mapping[str, Any]) -> bool:
    """After a change: the same correction made three times over could be in the style. One line, asked once."""
    built = svc.facts.built_with(cur)
    if not built:
        return False
    every: list[dict[str, Any]] = svc.call("polish.suggestions", {"preset": built})["suggestions"]
    # one that was offered and not answered comes back only after as many corrections again
    found = [s for s in every if not s["offered"] or int(s["evidence"]) >= int(s["offered"]) + REPEATS]
    if not found:
        return False
    s = found[0]
    # an edit made without a style was built from a built-in one: the change belongs to what's used every time
    target = str(cur.get("style") or "") or usual(svc)
    if target != NO_STYLE and all(r["slug"] != target for r in rows(svc)):
        return False
    did, wants = answer.made_often(str(s["id"]))
    name = None if target == NO_STYLE else _name(svc, target)
    dismiss = {"preset": built, "id": s["id"]}
    yes = {"slug": target, "patch": s["patch"], "said": wants, "dismiss": dismiss}
    svc.call("polish.offered", {**dismiss, "evidence": s["evidence"]})
    svc.offer(t.id, answer.offer_style(did, int(s["evidence"]), name), [
        {"label": "Yes, change it", "intent": "style", "args": yes, "yes": True},
        {"label": "No", "intent": "style", "args": {"dismiss": dismiss}, "yes": False},
    ])  # fmt: skip
    return True


assert set(_SETTING.values()) == set(KINDS)
