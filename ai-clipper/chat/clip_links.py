"""Links to Twitch clips: footage to edit, downloaded before the message they came with is answered."""

from __future__ import annotations

import re
from dataclasses import replace
from typing import TYPE_CHECKING, Any

from media.links import MAX_CLIP_LINKS, clip_slug

from . import answer
from .refer import norm
from .route import Route
from .store import Message, Part, Thread

if TYPE_CHECKING:
    from .service import ChatService, Turn

NEEDS = frozenset({"edit", "clips", "read", "ask_stream"})  # what uses footage
_COPY = re.compile(
    r"\b(?:like (?:this|that|these|those|the) (?:clip|video|one|link|edit)|"
    r"(?:edit(?:ed)?|look|looks|looking|feel) like (?:this|that|these|it)\b|"
    r"(?:this|that|its|their) (?:style|look|vibe)|"
    r"same (?:style|look|vibe) (?:as|like) (?:this|that|these|those|the (?:clip|video|one|link)(?! before| from))\b|"
    r"styles? (?:of|from) (?:this|that|these)|"
    r"(?:copy|learn|steal|match|mimic) (?:this|that|the|these|its|their|how|from))\b"
)


def split_links(text: str, refs: list[str]) -> tuple[list[str], list[str]]:
    """(Twitch clips to edit, links to copy the style of). A clip is one to edit unless the words say otherwise."""
    if _COPY.search(norm(text)):
        return [], refs
    clips = [u for u in refs if clip_slug(u)]
    return clips, [u for u in refs if u not in clips]


def here(svc: ChatService, turn: Turn) -> Turn:
    """The turn with the clips that are on this Mac already as its footage."""
    paths: list[str] = []
    missing: list[str] = []
    for u in turn.clips:
        path = svc.call("twitch.haveClip", {"url": u})["path"]
        (paths if path else missing).append(str(path or u))
    return replace(turn, footage=[*turn.footage, *paths], clips=missing)


def fetch_first(svc: ChatService, turn: Turn) -> bool:
    """Get the clips that aren't here yet, and answer the message after that. False: it can be answered now."""
    if turn.route.intent not in NEEDS:
        return False
    if turn.linked > MAX_CLIP_LINKS:
        svc.say(turn.thread.id, answer.TOO_MANY_CLIPS)
        return True
    if not turn.clips:
        return False
    r = turn.route
    then: dict[str, Any] = {"message": turn.message.id, "intent": r.intent, "args": r.args}
    svc.start(
        turn.thread.id, answer.getting_clips(len(turn.clips)), "twitch.clip", {"urls": turn.clips}, {"then": then}
    )
    return True


def end_fetch(svc: ChatService, t: Thread, m: Message, part: Part, job: dict[str, Any]) -> None:
    del m, job
    then: dict[str, Any] = part["say"]["then"]
    svc.state(t.id, job=None)  # it's over: what was asked for goes next, not in line behind it
    svc.answer_as(t.id, str(then["message"]), Route(then["intent"], "answer", True, dict(then["args"])))
