"""New edits, reading a stream, and everything about the job itself: stop, status, help, answering a question."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from engine.edit import LONG_S, understand, whole
from engine.settings import NO_STYLE

from . import answer
from .answer import Style
from .facts import Video, source_label
from .refer import choose, for_edit, moment, named_style, when, yes_no
from .route import Route
from .store import Message, Part, Thread

if TYPE_CHECKING:
    from .service import ChatService, Turn

NEWEST = 3  # with nothing named, look through this many of the newest recordings
SAVED_LISTED = 5

log = logging.getLogger("chat.edits")


# ------------------------------------------------------------------ which footage


@dataclass(frozen=True)
class Footage:
    videos: list[Video]
    label: str  # "your last 3 streams"
    icon: str = "folder"

    @property
    def paths(self) -> list[str]:
        return [v.path for v in self.videos]

    def to_json(self) -> dict[str, Any]:
        return {"label": answer.upper(self.label), "icon": self.icon, "count": len(self.videos)}


NO_FOOTAGE = Footage([], "no recordings yet")


def _videos(svc: ChatService, paths: Sequence[str]) -> list[Video]:
    out: list[Video] = []
    for p in paths:
        try:
            out.append(svc.facts.video(p))
        except OSError:  # moved or deleted since
            continue
    return out


def usual_footage(svc: ChatService, t: Thread | None) -> Footage:
    """What the next message uses when it names nothing: what this chat uses, else the newest recordings."""
    if t is not None and (used := _videos(svc, t.footage)):
        label = str(t.state.get("source") or "") or source_label(used, now=svc.now())
        return Footage(used, label, "film" if len(used) == 1 else "folder")
    found = svc.facts.recordings()[:NEWEST]
    if not found:
        return NO_FOOTAGE
    return Footage(found, source_label(found, now=svc.now()), "film" if len(found) == 1 else "folder")


_ITS_PAGE = re.compile(
    r"\b(?:its|it'?s from|this is the|that'?s the|here'?s the|"
    r"the (?:link|chat|markers|vod) (?:for|of|to)|chat|markers)\b"
)


def added_footage(svc: ChatService, turn: Turn) -> Footage | None:
    paths: list[str] = []
    for p in turn.footage:
        if Path(p).is_dir():
            listed: list[dict[str, Any]] = svc.call("edit.footage", {"path": p})["videos"]
            paths += [str(v["path"]) for v in listed]
        else:
            paths.append(p)
    videos = _videos(svc, list(dict.fromkeys(paths)))
    return Footage(videos, source_label(videos, added=True), "film") if videos else None


def pick_footage(svc: ChatService, turn: Turn) -> Footage | None:
    """What was added, then a date in the words, then what the chat uses, then the newest recordings. None:
    it said why instead. (A named day beats the chat's own footage: "now Tuesday's stream" means Tuesday.)"""
    if turn.footage:
        if (got := added_footage(svc, turn)) is not None:
            return got
        svc.say(turn.thread.id, "I couldn't find a video in what you added. Add a video file, or a folder with some.")
        return None
    if use := turn.args.get("use"):
        videos = _videos(svc, [str(use)])
        if videos:
            return Footage(videos, source_label(videos, now=svc.now()), "film")
    w = when(turn.text, svc.now())
    # its page has the chat and markers, not the video: only for footage that's known to be that stream
    if turn.twitch and w is None and not (turn.thread.footage and _ITS_PAGE.search(turn.text.lower() or "its")):
        svc.say(turn.thread.id, answer.NO_WHOLE_STREAMS)
        return None
    if w is not None:
        recorded = svc.facts.recordings(200)
        by_path = {v.path: v for v in recorded}
        hits = [by_path[r.path] for r in choose([v.when for v in recorded], w)]
        if hits:
            return Footage(hits, source_label(hits, day=w.label), "film" if len(hits) == 1 else "folder")
        if recorded:
            newest = recorded[0]
            use_it = {**turn.args, "use": newest.path}
            svc.ask(
                turn,
                f"I don't see a stream from {w.label} in your recordings. The newest one is {newest.name}. Use that?",
                [{"label": "Use the newest one", "intent": turn.route.intent, "args": use_it, "yes": True},
                 {"label": "No, leave it", "intent": "discard", "yes": False}],
            )  # fmt: skip
            return None
    usual = usual_footage(svc, turn.thread)
    if not usual.videos:
        svc.say(
            turn.thread.id,
            f"I don't see any videos in your recordings folder, {_home(svc.facts.folder('vods'))}. Add one with the "
            "plus button, or pick another folder in Settings.",
        )
        return None
    return usual


def _home(p: Path) -> str:
    return str(p).replace(str(Path.home()), "~", 1)


def hours_to_read(svc: ChatService, videos: Sequence[Video], *, light: bool) -> tuple[float, int]:
    """(hours of footage not read yet, in how many videos)."""
    new = [v for v in videos if not (v.read or light and v.skimmed)]
    lengths = [svc.facts.video(v.path, measure=True).duration_s or 0.0 for v in new]
    return sum(lengths) / 3600, len(new)


# ------------------------------------------------------------------ which style


def saved_styles(svc: ChatService) -> dict[str, Style]:
    rows: list[dict[str, Any]] = svc.call("presets.list", {})["presets"]
    return {str(r["slug"]): Style(str(r["slug"]), str(r["name"]), str(r["aspect"])) for r in rows}


def pick_style(svc: ChatService, turn: Turn) -> tuple[Style | None, bool]:
    """(the style, whether it's named in this message). A style named in the message, then a video added to
    copy, then the strip or this chat's own, then the usual one."""
    known = saved_styles(svc)
    named = named_style(turn.text, [(s.slug, s.name) for s in known.values()])
    if named:
        return known[named], True
    if turn.refs:
        name = style_name(turn.refs, [s.name for s in known.values()])
        return Style("", name, learning=True), True
    return chat_style(svc, turn.thread, known), False


def chat_style(svc: ChatService, t: Thread, known: dict[str, Style] | None = None) -> Style | None:
    """The style in the strip, or the usual one."""
    slug = t.style or str(svc.call("settings.get", {})["default_preset"])
    return None if slug == NO_STYLE else (known or saved_styles(svc)).get(slug)


def style_name(refs: Sequence[str], taken: Sequence[str]) -> str:
    """A name for a style about to be learned: the video's own, or where it came from."""
    first = refs[0]
    if first.startswith("http"):
        host = re.sub(r"^(?:www|m|vm|vt)\.", "", first.split("://", 1)[1].split("/", 1)[0]).split(".")[0]
        base = {"tiktok": "TikTok", "youtube": "YouTube", "youtu": "YouTube", "instagram": "Instagram",
                "twitch": "Twitch", "x": "X"}.get(host, host.capitalize()) + " style"  # fmt: skip
        if at := re.search(r"/@([\w.]+)", first):
            base = f"{at.group(1)} style"
    else:
        base = re.sub(r"[-_.]+", " ", Path(first).stem)
        base = re.sub(r"\s*[\[(].*?[\])]\s*|\b\d{6,}\b", " ", base)
        base = answer.upper(re.sub(r"\s+", " ", base).strip()[:40].strip()) or "New style"
    name, n = base, 2
    used = {t.casefold() for t in taken}
    while name.casefold() in used:
        name, n = f"{base} {n}", n + 1
    return name


# ------------------------------------------------------------------ edit


def do_edit(svc: ChatService, turn: Turn) -> None:
    """A new edit. While one is being made, a correction ("no, the other bot game") replaces it."""
    before = turn.thread.state
    wants = for_edit(turn.text)
    if turn.args.get("correction") and before.get("job"):
        # what's being made right now, not a request that's waiting behind it: that one stays in line
        doing: dict[str, Any] = {}
        for m in svc.store.messages_for_job(str(before["job"])):
            if m.thread_id == turn.thread.id:
                doing = next((dict(x["params"]) for x in m.parts if x.get("job_id") == before["job"]), doing)
        svc.halt(turn.thread.id, waiting_too=False)
        wants = merge(str(doing.get("guidance") or before.get("asked") or ""), wants)
        used: list[str] = list(doing.get("footage") or turn.thread.footage)
        turn = replace(turn, thread=svc.store.update_thread(turn.thread.id, footage=used))
        turn = replace(turn, thread=svc.state(turn.thread.id, source=None))
        start_edit(svc, turn, wants)
        svc.go_on(turn.thread.id)  # if that ended in a question, what was waiting needn't
        return
    start_edit(svc, turn, wants)


def its_chat(turn: Turn, videos: int) -> dict[str, Any]:
    """The stream's page and its saved chat, for the job that reads the video. They belong to one stream."""
    got = {"twitch_vod": turn.twitch, "chat_path": turn.replay}
    return {k: v for k, v in got.items() if v} if videos == 1 else {}


def start_edit(svc: ChatService, turn: Turn, wants: str, window: dict[str, Any] | None = None) -> None:
    """`window`: {start, end, footage}: a moment already picked, so there's nothing to look for."""
    if window is not None:
        videos = _videos(svc, [str(window["footage"])])
        if not videos:
            svc.say(turn.thread.id, "That video has moved or was deleted, so I can't use that moment.")
            return
        got: Footage | None = Footage(videos, source_label(videos, now=svc.now()), "film")
    else:
        got = pick_footage(svc, turn)
    if got is None:
        return
    style, by_name = pick_style(svc, turn)
    lengths = [v.duration_s or svc.facts.video(v.path, measure=True).duration_s or 0.0 for v in got.videos]
    long = window is None and max(lengths) > LONG_S
    u = understand(wants, style_aspect=style.aspect if style and not style.learning else None, long=long)
    clips = len(lengths) if window is None and min(lengths) > 0 and whole(u, lengths) else 0
    without = ""
    if other_shape(style, u, wants, by_name=by_name) or turn.args.get("same") and style and u.notes:
        assert style is not None
        without = answer.without_style(style.name)
        style, u = None, understand(wants, long=long)
    params: dict[str, Any] = {"footage": got.paths, "guidance": wants, "style": None}
    if style is not None and style.learning:
        params |= {"refs": turn.refs, "style_name": style.name}
    elif style is not None:
        params["style"] = style.slug
    params |= its_chat(turn, len(got.videos))
    if window is not None:
        params["window"] = [float(window["start"]), float(window["end"])]
        params["fit"] = bool(window.get("fit"))
        look = "in the style of that video" if style and style.learning else answer.in_style(style)
        says = [f"I'll make {answer.makes(u, style)} of the moment at {answer.clock(float(window['start']))}, "
                f"{look}.", without]  # fmt: skip
    else:
        says = [answer.before_edit(u, style, got.label, turn.text, refs=len(turn.refs), clips=clips), without]
    says.append(answer.also_cut(u))
    says += answer.left_out(u)
    light = len(got.videos) > 1
    hours, new = hours_to_read(svc, got.videos, light=light)
    says.append(answer.slow(hours, light=light, videos=new))
    svc.store.update_thread(turn.thread.id, footage=got.paths)
    svc.state(turn.thread.id, asked=wants, source=got.label, ask=None, offered=None, plan=None)
    if window is None:  # what "why this part?" is answered with
        svc.state(turn.thread.id, part=answer.yours(answer.part(u, turn.text)) if u.which else None)
    words = {
        "source": got.label,
        "find": got.label if clips else answer.yours(answer.part(u, turn.text)),
        "style": style.name if style and not style.learning else None,
        "learn": answer.those_videos(len(turn.refs)) if style and style.learning else None,
        "window": window is not None,
    }
    svc.start(turn.thread.id, " ".join(x for x in says if x), "edit.start", params, words)


SHAPE_WORDS = {"short": "short", "square": "square short", "long": "long-form video"}
_MADE = r"(?:shorts?|clips?|videos?|edits?|ones?|versions?|cuts?|reels?|tik ?toks?|posts?|montages?|format|shape|mode)"
_SHAPE_SAID = re.compile(
    r"\b(?:(?:vertical|horizontal)(?! (?:zoom|text|caption|bar|line))|widescreen|long[- ]?form"
    r"|9 ?[:x] ?16|16 ?[:x] ?9|1 ?[:x] ?1)\b"
    # words for a place or a picture too: "the fight in the town square" says nothing about the video
    rf"|\b(?:square|portrait|landscape) {_MADE}\b"
    r"|(?:^|[,.] ?|\b(?:it|them|this|these|be|make|as|and) )(?:square|portrait|landscape)"
    r"(?=$|[,.!?]| (?:with|and|please|pls|from|of|for)\b)"
)
_VERTICAL = re.compile(r"\b(?:vertical|portrait|9 ?[:x] ?16)\b")


def other_shape(style: Style | None, u: Any, said: str, *, by_name: bool) -> bool:
    """They said a shape that the style doesn't make. What they wrote comes first, unless they named that style too.
    A plain "short" is no shape: it's what the style makes."""
    return bool(style and not style.learning and not by_name and u.notes and _SHAPE_SAID.search(said.lower()))


def shape_words(u: Any, *said: str) -> str:
    """The shape for a request that's put together again. Vertical is only said if they did: see `other_shape`."""
    fmt = u if isinstance(u, str) else u.format or "short"
    vertical = fmt == "short" and any(_VERTICAL.search(x.lower()) for x in said)
    return "vertical short" if vertical else SHAPE_WORDS[fmt]


def merge(before: str, now: str) -> str:
    """Two messages as one request: what's new wins, and what it doesn't mention stays."""
    old, new = understand(before), understand(now)
    fmt = new.format or old.format or "short"
    count = new.count if new.count > 1 else old.count
    length = new.length_s or old.length_s
    shape = shape_words(fmt, now if new.format else before)
    says = [f"{count} {shape}s" if count > 1 else f"a {shape}"]
    if length:
        says.append(f"{length:g} seconds")
    src = new if new.which else old
    if src.which:
        label = next((c.label for c in src.chips if c.kind == "range" and c.icon == "search"), "")
        lead = re.match(r"(where|when|whenever|about)\b", label, re.IGNORECASE)
        says.append(f"{lead.group(1).lower() if lead else 'about'} {src.which}")
    touched = {w for c in new.style for w in _subject(c)}
    says += [c for c in old.style if not touched & set(_subject(c))] + new.style
    cuts = [e.said for e in (*new.cuts, *new.kept)]
    return ", ".join([*says, *(e.said for e in (*old.cuts, *old.kept) if e.said not in cuts), *cuts])


def _subject(clause: str) -> list[str]:
    from engine.edit import _style_chip  # pyright: ignore[reportPrivateUsage]

    return [_style_chip(clause).kind]


def from_build(job: dict[str, Any]) -> dict[str, Any]:
    """The result of a clip built the way it was done before there were chats, in the shape of an edit's."""
    result: dict[str, Any] = job.get("result") or {}
    if job["kind"] != "build":
        return result
    made: list[dict[str, Any]] = result.get("deliverables") or []
    rows = [d | {"job": Path(str(d["ir"])).parent.parent.name, "footage": job["params"].get("vod")} for d in made]
    return result | {"deliverables": rows, "style": job["params"].get("preset")}


def end_build(svc: ChatService, t: Thread, m: Message, part: Part, job: dict[str, Any]) -> None:
    end_edit(svc, t, m, part, job | {"result": from_build(job)})


def finished_parts(result: dict[str, Any]) -> tuple[list[Part], dict[str, Any] | None]:
    """(a part for each edit made, the one the chat is now on)."""
    parts: list[Part] = []
    made: list[dict[str, Any]] = result.get("deliverables") or []
    for d in made:
        parts.append({
            "type": "result",
            "job": d["job"],
            "deliverable": d["name"],
            "version": int(d.get("version") or _version(d)),
            "first": int(d.get("version") or _version(d)),
            "style": result.get("style"),
            "style_name": result.get("style_name"),
            "title": d.get("title"),
            "video": d.get("video"),
            "footage": d.get("footage"),
        })  # fmt: skip
    keep = ("job", "deliverable", "version", "first", "style", "style_name", "title", "video", "footage")
    return parts, {k: parts[0][k] for k in keep} if parts else None


def _version(d: dict[str, Any]) -> int:
    m = re.search(r"v(\d+)\.ir\.json$", str(d.get("ir") or ""))
    return int(m.group(1)) if m else 1


def _with_day(svc: ChatService, alt: dict[str, Any], used: str | None) -> dict[str, Any]:
    """A moment in another stream than the one used says which: "0:00" alone could be in any of them."""
    path = alt.get("footage")
    if not path or path == used:
        return alt
    day = svc.facts.day(str(path))
    return {**alt, "day": day} if day else alt


def end_edit(svc: ChatService, t: Thread, m: Message, part: Part, job: dict[str, Any]) -> None:
    del m
    result: dict[str, Any] = job.get("result") or {}
    from_clips = bool(part["say"].get("clips"))
    if from_clips:
        from . import clips

        clips.made(svc, part, result)
    parts, current = finished_parts(result)
    found: list[dict[str, Any]] = result.get("alternatives") or []
    others = [_with_day(svc, a, (current or {}).get("footage")) for a in found[:SAVED_LISTED]]
    svc.store.update_thread(t.id, current=current, **({"style": result["style"]} if part["params"].get("refs") else {}))
    # the cards stay, so "build the third one too" still works; several edits can be asked for by number
    keep = t.state.get("clips") if from_clips else None
    every = [{k: v for k, v in x.items() if k != "type"} for x in parts]
    svc.state(t.id, listed=others, offered=None, ask=None, clips=keep, made=every if len(every) > 1 else None)
    if current and current.get("title"):
        svc.store.set_title(t.id, str(current["title"]), by_user=False)
    tail: list[Part] = []
    if others:
        suggest = [answer.use_instead(a) for a in others]
        tail.append({"type": "text", "text": answer.other_moments(others), "suggest": suggest})
    if part["params"].get("refs") and result.get("style_name"):
        tail.append({"type": "text", "text": answer.saved_style(result["style_name"]),
                     "actions": [{"id": "rename_style", "label": "Rename", "args": {"slug": result["style"],
                                  "name": result["style_name"]}}]})  # fmt: skip
    svc.say(t.id, " ".join(x for x in (answer.done(result), chat_unread(svc, part)) if x), *parts, *tail)
    if current and len(parts) == 1:
        made: list[dict[str, Any]] = result["deliverables"]
        ask_slot(svc, t, current, list(made[0].get("slots") or []))


def ask_slot(svc: ChatService, t: Thread, cur: dict[str, Any], slots: list[dict[str, Any]]) -> None:
    """A place where a picture was needed and none was good enough: their next words say what goes there."""
    if not slots:
        return
    at = float(slots[0]["start_s"])
    ask = {"text": "fill this slot", "said": "", "in_s": at, "out_s": at + 0.5, "spoken": "point", "slot": True}
    where = {k: cur[k] for k in ("job", "deliverable", "version")}
    svc.offer(t.id, answer.slots_left(slots), [], fill={"intent": "change", "asks": [ask], "on": where})


# ------------------------------------------------------------------ only reading


def do_read(svc: ChatService, turn: Turn) -> None:
    got = pick_footage(svc, turn)
    if got is None:
        return
    svc.store.update_thread(turn.thread.id, footage=got.paths)
    svc.state(turn.thread.id, source=got.label, ask=None, offered=None)
    todo = [v for v in got.videos if not v.read or turn.twitch or turn.replay]
    if not todo:
        svc.say(turn.thread.id, f"I've already read {got.label}. {READY}")
        return
    first = True
    for v in todo:
        label = got.label if len(todo) == 1 else v.name
        params: dict[str, Any] = {"vod": v.path}
        params |= its_chat(turn, len(got.videos))
        hours, _ = hours_to_read(svc, [v], light=False)
        text = f"I'll read {got.label}. {answer.slow(hours, light=False)}".strip() if first else ""
        svc.start(turn.thread.id, text, "index.submit", params, {"source": label})
        first = False


READY = "Ask me what happened, or tell me what to make from it."


def chat_unread(svc: ChatService, part: Part) -> str:
    """What to say when the saved chat that was added couldn't be read, though the video could."""
    from index.vod import vod_hash

    params = part["params"]
    if not (file := params.get("chat_path")):
        return ""
    vod = params.get("vod") or (params.get("footage") or [""])[0]
    try:
        at = svc.facts.root / "index" / vod_hash(Path(str(vod))) / "manifest.json"
        rec: dict[str, Any] = json.loads(at.read_text())["stages"]["twitch"]
    except (OSError, ValueError, KeyError):
        return ""
    if rec.get("status") != "failed" or "ChatUnreadable" not in str(rec.get("error")):
        return ""
    return answer.chat_unread(Path(str(file)).name)


def end_index(svc: ChatService, t: Thread, m: Message, part: Part, job: dict[str, Any]) -> None:
    from . import stream

    del job
    if unread := chat_unread(svc, part):
        svc.say(t.id, unread)
    if not stream.after_reading(svc, t, m, part) and not t.state.get("waiting"):
        svc.say(t.id, f"I've read {part['say'].get('source') or 'it'}. {READY}")


# ------------------------------------------------------------------ about the work, and small talk


def do_stop(svc: ChatService, turn: Turn) -> None:
    if not svc.halt(turn.thread.id) and not turn.thread.state.get("job"):  # else it finished just now, and says so
        svc.say(turn.thread.id, answer.NOTHING_RUNNING)


def do_status(svc: ChatService, turn: Turn) -> None:
    job = turn.thread.state.get("job")
    if not job:
        svc.say(turn.thread.id, answer.NOTHING_RUNNING)
        return
    for m in reversed(svc.store.messages_for_job(str(job))):
        for p in svc.view(m)["parts"]:
            if p["type"] == "work" and p["job_id"] == job:
                svc.say(turn.thread.id, answer.status(p["view"]))
                return


def do_help(svc: ChatService, turn: Turn) -> None:
    svc.say(turn.thread.id, answer.HELP)


def do_other(svc: ChatService, turn: Turn) -> None:
    svc.say(turn.thread.id, answer.OFF_TOPIC)


def do_answer(svc: ChatService, turn: Turn) -> None:
    """A reply to what the editor just asked, or to its offer of a short."""
    s = turn.thread.state
    ask: dict[str, Any] = s.get("ask") or {}
    if ask:
        _answer_ask(svc, turn, ask)
    else:
        _answer_offer(svc, turn, s.get("listed") or [])


def _answer_ask(svc: ChatService, turn: Turn, ask: dict[str, Any]) -> None:
    svc.state(turn.thread.id, ask=None)
    options: list[dict[str, Any]] = ask.get("options") or []
    try:
        first = svc.store.message(str(ask["message"]))
    except KeyError:
        first = turn.message
    i = turn.args.get("option")
    if i is None and (yes := yes_no(turn.text)) is not None and len(turn.text.split()) <= 4:
        i = next((k for k, o in enumerate(options) if o.get("yes") == yes), None)
    if isinstance(i, int) and i < len(options):
        chosen = options[i]
        redo = Route(chosen["intent"], "answer", True, dict(chosen.get("args") or {}))
        if redo.intent == "discard":
            svc.say(turn.thread.id, "Okay, I'll leave it.")
            return
        svc.again(first, redo, turn)
        return
    if yes_no(turn.text) is False:
        svc.say(turn.thread.id, "Okay, I'll leave it.")
        return
    if fill := ask.get("fill"):
        from .changes import filled

        if fill.get("key"):  # one missing word, like a style's new name
            args = {**fill["args"], fill["key"]: turn.text}
            svc.again(first, Route(fill["intent"], "answer", True, args), turn)
            return
        svc.again(first, Route(fill["intent"], "answer", True, filled(fill, turn.text)), turn)
        return
    # none of the choices: it says more about the same request
    base = options[0]["intent"] if options else "edit"
    svc.again(first, Route(base, "answer", True), turn, more=turn.text)


def _answer_offer(svc: ChatService, turn: Turn, listed: list[dict[str, Any]]) -> None:
    if turn.args.get("yes") is False:
        svc.state(turn.thread.id, offered=None)
        svc.say(turn.thread.id, "Okay.")
        return
    at: list[int] = turn.args.get("picks") or ([0] if len(listed) == 1 else [])
    if not at and len(turn.text.split()) > 6:  # "sure, do the bit where the smoke alarm goes off"
        do_edit(svc, turn)
        return
    if not at or not listed:
        svc.ask(turn, "Which one?", [
            {"label": answer.moment_label(x),
             "intent": "edit", "args": {"window": x}} for x in listed[:4]
        ])  # fmt: skip
        return
    for k in at:
        start_edit(svc, turn, "a short", window=listed[k])


def window_or_edit(svc: ChatService, turn: Turn) -> None:
    """`edit`, with the moment already chosen when a question settled it."""
    if turn.args.get("same"):
        do_same_moment(svc, turn)
    elif isinstance(turn.args.get("window"), dict):
        start_edit(svc, turn, "a short", window=turn.args["window"])
    else:
        do_edit(svc, turn)


def do_same_moment(svc: ChatService, turn: Turn) -> None:
    """ "now a square one", "make it 30 seconds": the moment in the open edit again, in another shape or length."""
    cur = turn.thread.current or {}
    view = svc.facts.edit(cur) if cur else None
    if view is None or not view["window"] or not cur.get("footage"):
        svc.say(turn.thread.id, "I don't have the stream this one came from anymore, so I can't make it again.")
        return
    window = {"start": view["window"][0], "end": view["window"][1], "footage": cur["footage"], "fit": True}
    asked = str(turn.thread.state.get("asked") or "")
    was = answer.shape(view["width"], view["height"])
    if not understand(asked).format:  # nobody said a shape before: it's the one it has now
        asked = (
            f"a {'square short' if was == 'square' else 'long-form video' if was == 'widescreen' else 'short'}, {asked}"
        )
    start_edit(svc, turn, merge(asked, turn.text), window=window)


def do_pick_other(svc: ChatService, turn: Turn) -> None:
    """The same request on another of the moments that fit: by position, by time, or just "the other one"."""
    from .refer import norm, picks

    listed: list[dict[str, Any]] = turn.thread.state.get("listed") or []
    if not listed:
        svc.say(
            turn.thread.id, "I didn't find another moment that fits. Tell me which part you want and I'll look for it."
        )
        return
    if (w := when(turn.text, svc.now())) is not None and w.day is not None:  # "use 0:00 from Dec 26 instead"
        that_day = f"{w.day:%b} {w.day.day}"
        listed = [x for x in listed if x.get("day") == that_day] or listed
    t = moment(turn.text)
    chosen: dict[str, Any] | None = None
    if t is not None:
        near = min(listed, key=lambda a: abs(float(a["start"]) - t))
        chosen = near if abs(float(near["start"]) - t) <= 90 else None
        if chosen is None and turn.thread.current and turn.thread.current.get("footage"):
            chosen = {"start": max(0.0, t - 5), "end": t + 55, "footage": turn.thread.current["footage"]}
    elif at := picks(turn.text, len(listed) + 1):
        # "the second one" counts the moment in use as the first
        spoken = at[0]
        chosen = listed[spoken - 1] if 1 <= spoken <= len(listed) else listed[0]
    elif len(listed) == 1 or re.search(r"\b(?:next|runner|back-?up|different|not this)\b", norm(turn.text)):
        chosen = listed[0]
    if chosen is None:
        svc.ask(turn, "Which moment?", [
            {"label": answer.moment_label(x),
             "intent": "edit", "args": {"window": x}} for x in listed[:3]
        ])  # fmt: skip
        return
    start_edit(svc, turn, str(turn.thread.state.get("asked") or "a short"), window=chosen)


def rename_style(svc: ChatService, t: Thread, m: Message, args: dict[str, Any]) -> None:
    """The Rename button under a style that was just learned. The sentence above it says the new name."""
    i = next(i for i, p in enumerate(m.parts) if "rename_style" in str(p.get("actions")))
    button = m.parts[i]["actions"][0]
    try:
        name = svc.call("presets.rename", {"slug": button["args"]["slug"], "name": str(args.get("name") or "")})["name"]
    except (ValueError, KeyError) as err:
        svc.say(t.id, answer.not_renamed(str(err)))
        return
    actions = [{**button, "args": {**button["args"], "name": name}}, *m.parts[i]["actions"][1:]]
    text = str(m.parts[i]["text"]).replace(str(button["args"]["name"]), name)
    svc.store.update_part(m.id, i, text=text, actions=actions)
    svc.redraw(m.id)


def retry(svc: ChatService, t: Thread, m: Message, args: dict[str, Any]) -> None:
    """Try again: the last job of this chat that failed, exactly as it was."""
    del args
    for old in reversed(svc.store.messages(t.id)):
        if old.seq > m.seq:
            continue
        for part in reversed(old.parts):
            if part["type"] == "work" and part.get("ended"):
                svc.start(t.id, "Trying again.", part["method"], part["params"], part["say"])
                return
