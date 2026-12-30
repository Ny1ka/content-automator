"""Clips to pick from, and making the picked ones (docs/CHAT_UI_SPEC.md §5 and §8)."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from engine.edit import understand

from . import answer
from .edits import chat_style, chat_unread, hours_to_read, its_chat, other_shape, pick_footage, pick_style, shape_words
from .refer import NUM, for_edit, norm, picks
from .store import Message, Part, Thread
from .stream import topic

if TYPE_CHECKING:
    from .service import ChatService, Turn

ROUND = 4  # cards shown at a time
PICKED = 2  # and how many of the first ones start picked

# "find my funniest clips": the kind of moment, when it's all they said about it
_KINDS = {
    "funny": r"fun(?:ny|niest)|hilarious|jokes?|laughs?",
    "crazy": r"craz(?:y|iest)|insane|wild(?:est)?|hype|clutch",
    "wholesome": r"wholesome|cute|sweet(?:est)?",
    "informational": r"informative|educational|useful|tips",
}


def key(clip: dict[str, Any]) -> str:
    return f"{clip['vod']}:{clip['id']}"


def do_clips(svc: ChatService, turn: Turn) -> None:
    if turn.args.get("more"):
        show_more(svc, turn.thread)
        return
    got = pick_footage(svc, turn)
    if got is None:
        return
    words = for_edit(turn.text)
    u = understand(words)
    what = " ".join(topic(u.which)) if u.which else ""
    kind = next((k for k, rx in _KINDS.items() if re.search(rf"\b(?:{rx})\b", norm(turn.text))), None)
    params: dict[str, Any] = {"footage": got.paths, "what": what}
    params |= its_chat(turn, len(got.videos))
    light = len(got.videos) > 1
    hours, new = hours_to_read(svc, got.videos, light=light)
    about = answer.yours(answer.part(u, turn.text)) if what else ""
    says = [answer.before_clips(got.label, about), answer.slow(hours, light=light, videos=new)]
    svc.store.update_thread(turn.thread.id, footage=got.paths)
    svc.state(turn.thread.id, source=got.label, ask=None, offered=None)
    say = {"source": got.label, "what": about, "kind": kind}
    svc.start(turn.thread.id, " ".join(x for x in says if x), "clips.find", params, say)


def end_clips(svc: ChatService, t: Thread, m: Message, part: Part, job: dict[str, Any]) -> None:
    del m
    result: dict[str, Any] = job.get("result") or {}
    found: list[dict[str, Any]] = result.get("clips") or []
    say = part["say"]
    if not found:
        svc.state(t.id, clips=None)
        text = " ".join([answer.no_clips(str(say.get("what") or ""), str(say["source"])), *answer.unreadable(result)])
        suggest = {"suggest": ["Show me the best clips instead"]} if say.get("what") else {}
        svc.say(t.id, text, **suggest)
        return
    kind = say.get("kind")
    of_kind = [c for c in found if kind and c.get("type") == kind]
    found = [*of_kind, *(c for c in found if c not in of_kind)]
    odd = answer.none_of_kind(str(kind)) if kind and not of_kind else ""
    says = [answer.clips_found(len(found), min(ROUND, len(found)), str(say.get("what") or "")), odd]
    says += [*answer.unreadable(result), chat_unread(svc, part)]
    _show(svc, t, " ".join(x for x in says if x), found, picked=PICKED, several=len(part["params"]["footage"]) > 1)


def _show(
    svc: ChatService, t: Thread, text: str, clips: list[dict[str, Any]], *, picked: int = 0, several: bool = False
) -> None:
    """`several`: more than one stream was looked through, so each card says which it's from."""
    keep = ("vod", "id", "footage", "start", "end", "title")
    rows = [{k: c[k] for k in keep} for c in clips]
    shown, rest = rows[:ROUND], rows[ROUND:]
    ticked = [key(c) for c in shown[:picked]]
    part: Part = {"type": "clips", "clips": shown, "picked": ticked, "made": [], "several": several,
                  "more": bool(rest)}  # fmt: skip
    _no_more(svc, t)
    m = svc.say(t.id, text, part)
    svc.state(
        t.id, clips={"message": m.id, "shown": shown, "rest": rest, "several": several}, listed=None, offered=None
    )


def _no_more(svc: ChatService, t: Thread) -> None:
    """The cards before these lose their "Show more": it would show what comes after the new ones."""
    before: dict[str, Any] = t.state.get("clips") or {}
    try:
        m = svc.store.message(str(before.get("message")))
        i, p = _part(m)
    except (KeyError, StopIteration):
        return
    if p.get("more"):
        svc.store.update_part(m.id, i, more=False)
        svc.redraw(m.id)


def more(svc: ChatService, t: Thread, m: Message, args: dict[str, Any]) -> None:
    """The button next to it."""
    del args
    state: dict[str, Any] = t.state.get("clips") or {}
    if state.get("message") == m.id:
        show_more(svc, t)


def show_more(svc: ChatService, t: Thread) -> None:
    state: dict[str, Any] = t.state.get("clips") or {}
    rest: list[dict[str, Any]] = state.get("rest") or []
    if not rest:
        svc.say(t.id, answer.NO_MORE_CLIPS)
        return
    _show(svc, t, answer.more_clips(min(ROUND, len(rest)), len(rest) - ROUND), rest, several=bool(state.get("several")))


def view(svc: ChatService, p: Part) -> dict[str, Any]:
    """The cards, with what's on disk about each clip now."""
    picked: list[str] = p.get("picked") or []
    made: list[str] = p.get("made") or []
    out: list[dict[str, Any]] = []
    for c in p["clips"]:
        got = svc.facts.clip(c["vod"], c["id"]) or {}
        day = svc.facts.day(c["footage"]) if p.get("several") else ""
        why = answer.why_clip(got.get("signals") or [])
        at = f"{day}, {answer.clock(c['start'])}" if day else answer.clock(c["start"])
        k = key(c)
        out.append({
            "key": k, "vod": c["vod"], "id": c["id"], "title": got.get("title") or c["title"],
            "why": f"{at} · {why}", "duration": answer.clock(c["end"] - c["start"]),
            "thumbnail": got.get("thumb"), "picked": k in picked, "made": k in made, "gone": not got,
        })  # fmt: skip
    return {"type": "clips", "clips": out, "more": bool(p.get("more"))}


# ------------------------------------------------------------------ picking and making


def _part(m: Message) -> tuple[int, Part]:
    return next((i, p) for i, p in enumerate(m.parts) if p["type"] == "clips")


def pick(svc: ChatService, t: Thread, m: Message, args: dict[str, Any]) -> None:
    """A card's tick. It's also kept with the stream's own list of clips."""
    del t
    i, p = _part(m)
    k, on = str(args["key"]), bool(args.get("on"))
    clip = next((c for c in p["clips"] if key(c) == k), None)
    if clip is None:
        return
    before: list[str] = p.get("picked") or []
    now = {*before, k} if on else {x for x in before if x != k}
    svc.store.update_part(m.id, i, picked=[key(c) for c in p["clips"] if key(c) in now])
    _review(svc, clip, "approved" if on else None)
    svc.redraw(m.id)


def _review(svc: ChatService, clip: dict[str, Any], status: str | None) -> None:
    try:
        svc.call("clips.review", {"vod": clip["vod"], "id": clip["id"], "status": status})
    except (KeyError, OSError, ValueError):  # the stream was cleared from storage: the pick still counts here
        return


def build_picked(svc: ChatService, t: Thread, m: Message, args: dict[str, Any]) -> None:
    """The button under the cards."""
    if (style := args.get("style")) is not None and style != t.style:  # the one in the strip, as with a message
        t = svc.store.update_thread(t.id, style=str(style))
    _i, p = _part(m)
    picked: list[str] = p.get("picked") or []
    if chosen := [c for c in p["clips"] if key(c) in picked]:
        _make(svc, t, m, chosen, "a short", chat_style(svc, t))


def do_build(svc: ChatService, turn: Turn) -> None:
    state: dict[str, Any] = turn.thread.state.get("clips") or {}
    try:
        m = svc.store.message(str(state.get("message")))
        _i, p = _part(m)
    except (KeyError, StopIteration):
        svc.say(turn.thread.id, answer.NO_CLIPS_YET)
        return
    chosen = which(turn.text, p["clips"], p.get("picked") or [], turn.args.get("picks"))
    if not chosen:
        svc.say(turn.thread.id, answer.WHICH_CLIPS)
        return
    u = understand(_how(turn.text))
    shape = shape_words(u, turn.text)
    wants = ", ".join([f"a {shape}", *([f"{u.length_s:g} seconds"] if u.length_s else []), *u.style])
    style, by_name = pick_style(svc, turn)
    _make(svc, turn.thread, m, chosen, wants, style, by_name=by_name, refs=turn.refs)


_WHICH_WORDS = re.compile(
    "|".join((
        rf"\b(?:the )?(?:first|second|third|fourth|last|top)(?: (?:{NUM}))?(?: (?:ones?|clips?|cards?))?\b",
        r"\b(?:all|both)(?: (?:of|the|four|three|two|them|these|those))*\b",
        r"\b(?:them|these|those|ones?|cards?|as|into|to|and|for)\b",
        r"\b(?:the )?(?:\w+ )?i(?:'ve)? (?:ticked|picked|checked|selected|starred)\b",
        r"^(?:(?:ok|okay|can|could|you|please|pls|now|just) )*"
        r"(?:build|make|turn|render|ship|export|do|cut|give me|i want)\b",
    ))
)  # fmt: skip


def _how(text: str) -> str:
    """How to make them, without the words that say which: "square, big captions"."""
    t = re.sub(r"\s+", " ", _WHICH_WORDS.sub(" ", for_edit(text))).strip(" ,.")
    return re.sub(r"\s*\bwith\b\s*", ", ", t).strip(" ,")


_WITHOUT = re.compile(r"\b(?:leave|leaving|keep|cut|drop|skip|minus|without|except|but not|not|apart from)\b")
_REST = re.compile(r"\b(?:rest|others?|all|every\w*|except|apart from)\b")
_DULL = frozenset(
    "the and one ones two first last that this with from for into out all rest render make build ship card cards clip "
    "clips short shorts video videos both picked ticked please can you post turn them those these have about".split()
)


def which(
    text: str, clips: list[dict[str, Any]], picked: list[str], at: list[int] | None = None
) -> list[dict[str, Any]]:
    """The clips a message means: by position, by what's in their titles ("the mid rush and the pistol round"),
    or the ones that are ticked. "Leave the first out and make the rest" is everything else."""
    t = norm(text)
    named = [i for i in at or picks(t, len(clips)) or [] if i < len(clips)]
    if re.search(r"\bopener\b", t):
        named.append(0)
    if re.search(r"\bcloser\b", t):
        named.append(len(clips) - 1)
    by_title = _by_title(t, clips)
    without = _WITHOUT.search(t) and _REST.search(t)
    if without and (by_title or named and len(named) < len(clips)):
        gone = by_title or named
        return [c for i, c in enumerate(clips) if i not in gone]
    if named:
        return [clips[i] for i in sorted(set(named))]
    if by_title and not re.search(r"\b(?:ticked|selected|picked|checked|starred)\b", t):
        return [clips[i] for i in by_title]
    return [c for c in clips if key(c) in picked]


def _by_title(t: str, clips: list[dict[str, Any]]) -> list[int]:
    said = {w for w in re.findall(r"[a-z0-9']{3,}", t) if w not in _DULL}
    titles = [set(re.findall(r"[a-z0-9']{3,}", norm(str(c["title"])))) for c in clips]
    own = [{w for w in x if sum(w in y for y in titles) == 1} for x in titles]  # words only this one has
    return [i for i, w in enumerate(own) if w & said]


def _make(
    svc: ChatService, t: Thread, m: Message, chosen: list[dict[str, Any]], wants: str, style: Any,
    *, by_name: bool = False, refs: list[str] | None = None,
) -> None:  # fmt: skip
    """One job for all of them, so they come back together, each with its own card."""
    params: dict[str, Any] = {
        "footage": list(dict.fromkeys(c["footage"] for c in chosen)),
        "guidance": wants,
        "style": None,
        "windows": [{k: c[k] for k in ("footage", "start", "end", "title")} for c in chosen],
    }
    u = understand(wants, style_aspect=style.aspect if style and not style.learning else None)
    without: list[str] = []
    if other_shape(style, u, wants, by_name=by_name):
        without = [answer.without_style(style.name)]
        style, u = None, understand(wants)
    if style is not None and style.learning:
        params |= {"refs": refs or [], "style_name": style.name}
    elif style is not None:
        params["style"] = style.slug
    text = " ".join([answer.before_build(u, style, len(chosen)), *u.notes, *without])
    keys = [key(c) for c in chosen]
    say: dict[str, Any] = {
        "clips": len(chosen),
        "from": m.id,
        "style": style.name if style and not style.learning else None,
        "learn": answer.those_videos(len(refs or [])) if style and style.learning else None,
        "window": True,
    }
    i, p = _part(m)
    was: list[str] = p.get("picked") or []
    svc.store.update_part(m.id, i, picked=[k for k in was if k not in keys])
    if not svc.start(t.id, text, "edit.start", params, say):
        svc.store.update_part(m.id, i, picked=was)
    else:
        for c in chosen:
            _review(svc, c, "approved")
        svc.state(t.id, asked=wants, part=None, ask=None, offered=None)
    svc.redraw(m.id)


def made(svc: ChatService, part: Part, result: dict[str, Any]) -> None:
    """Mark the cards whose video is done."""
    try:
        m = svc.store.message(str(part["say"]["from"]))
        i, p = _part(m)
    except (KeyError, StopIteration):
        return
    videos: list[dict[str, Any]] = result.get("deliverables") or []
    at = [(d.get("footage"), d["moment"]) for d in videos]  # `picked`: where the card's clip starts, whatever was made
    windows = {(f, round(float(m.get("picked", m["start"])), 1)) for f, m in at}
    done = [key(c) for c in p["clips"] if (c["footage"], round(float(c["start"]), 1)) in windows]
    svc.store.update_part(m.id, i, made=list(dict.fromkeys([*(p.get("made") or []), *done])))
    svc.redraw(m.id)
