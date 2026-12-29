"""Opening, showing and saving a finished edit (docs/CHAT_UI_SPEC.md §7): on a timeline in Resolve when it's open, as a
video in Finder, or as a timeline file to import."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from . import answer
from .refer import norm
from .store import Message, Part, Thread

if TYPE_CHECKING:
    from .service import ChatService, Turn

_TIMELINE_FILE = re.compile(
    r"\b(?:timeline file|otio|open ?timeline ?io|xml|aaf|premiere|final ?cut|fcp ?x?|avid|import(?:able)?)\b"
    r"|\b(?:export|save|download)\b.*\btimeline\b"
)
_RESOLVE = re.compile(r"\b(?:resolve|davinci|timeline|project|nle)\b")
_FILE = re.compile(r"\b(?:finder|folder|file|mp4|mov|where|disk|desktop|save|saved|export|render(?:ed)?|download)\b")


def do_open(svc: ChatService, turn: Turn) -> None:
    from .changes import edit_of

    t = turn.thread
    cur = edit_of(svc, turn)
    if cur is None:
        svc.say(t.id, answer.NO_EDIT)
        return
    text = norm(turn.text)
    if _TIMELINE_FILE.search(text):
        export(svc, t, cur)
    elif _RESOLVE.search(text):
        if resolve_open(svc):
            svc.start(t.id, answer.OPENING, "edit.resolve", _where(cur), {})
        else:
            svc.say(t.id, answer.RESOLVE_CLOSED, actions=[{"id": "save_timeline", "label": "Save a timeline file"}])
    elif _FILE.search(text):
        show(svc, t, cur)
    elif resolve_open(svc) and re.search(r"\bopen\b", text):
        svc.start(t.id, answer.OPENING, "edit.resolve", _where(cur), {})
    else:  # "play it", "show me the video"
        svc.say(t.id, "Here it is.", {"type": "result", **cur})


def resolve_open(svc: ChatService) -> bool:
    return svc.call("resolve.status", {}).get("state") == "connected"


def _where(x: dict[str, Any]) -> dict[str, Any]:
    return {"job": str(x["job"]), "deliverable": str(x["deliverable"]), "version": int(x["version"])}


def export(svc: ChatService, t: Thread, cur: dict[str, Any]) -> None:
    svc.start(t.id, answer.SAVING_TIMELINE, "export.timeline", _where(cur), {})


def show(svc: ChatService, t: Thread, cur: dict[str, Any]) -> None:
    view = svc.facts.edit(cur)
    if view is None:
        svc.say(t.id, answer.GONE)
    elif view["video"]:
        _reveal(svc, t, str(view["video"]))
    else:
        svc.start(t.id, answer.NO_VIDEO_YET, "edit.render", _where(cur), {"then": "reveal"})


def _reveal(svc: ChatService, t: Thread, path: str) -> None:
    try:
        svc.call("files.reveal", {"path": path})
    except (OSError, ValueError):
        svc.say(t.id, answer.GONE)
        return
    svc.say(t.id, answer.IN_FINDER)


# ------------------------------------------------------------------ buttons


def render(svc: ChatService, t: Thread, m: Message, args: dict[str, Any]) -> None:
    """Play, on a version that only has a timeline: its video is made first. The card then has it."""
    del args
    part = next((p for p in m.parts if p["type"] == "result"), None)
    on_it = any(
        p["type"] == "work" and p["method"] == "edit.render" and p["say"].get("card") == m.id and not p.get("ended")
        for x in svc.store.messages(t.id)
        for p in x.parts
    )
    if part is not None and not on_it:
        svc.start(t.id, answer.NO_VIDEO_YET, "edit.render", _where(part), {"card": m.id})


def save_timeline(svc: ChatService, t: Thread, m: Message, args: dict[str, Any]) -> None:
    del m, args
    if t.current:
        export(svc, t, t.current)


def reveal(svc: ChatService, t: Thread, m: Message, args: dict[str, Any]) -> None:
    """Show in Finder, under a file that was saved. The path is the message's own, not one the panel sends."""
    del args
    actions: list[list[dict[str, Any]]] = [p.get("actions") or [] for p in m.parts]
    for b in (a for some in actions for a in some):
        if b["id"] != "reveal":
            continue
        try:
            svc.call("files.reveal", {"path": str(b["args"]["path"])})
        except (OSError, ValueError):
            svc.say(t.id, answer.GONE)


# ------------------------------------------------------------------ when it's done


def end_resolve(svc: ChatService, t: Thread, m: Message, part: Part, job: dict[str, Any]) -> None:
    del m, part
    svc.say(t.id, answer.opened(str(job["result"]["timeline"])))


def end_render(svc: ChatService, t: Thread, m: Message, part: Part, job: dict[str, Any]) -> None:
    del m
    if part["say"].get("then") == "reveal":
        _reveal(svc, t, str(job["result"]["video"]))
    else:
        svc.say(t.id, "The video is ready.")
    for old in svc.store.messages(t.id):  # every card of that version can play now
        if any(p["type"] == "result" and _where(p) == _where(job["result"]) for p in old.parts):
            svc.redraw(old.id)


def end_export(svc: ChatService, t: Thread, m: Message, part: Part, job: dict[str, Any]) -> None:
    del m, part
    got: dict[str, Any] = job["result"]
    button = {"id": "reveal", "label": "Show in Finder", "args": {"path": got["path"]}}
    svc.say(t.id, answer.timeline_saved(len(got.get("manual") or [])), actions=[button])
