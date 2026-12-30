"""Facts to sentences. Templates only: nothing here guesses, and no model writes a reply (spec §6).

Voice: "I" and "you", sentence case, no exclamation marks, no emoji. Never "index", "segment", "IR", "polish",
"tier", "candidate" or "preset": `tests/test_chat_answer.py` checks every sentence for them.
"""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

OFF_TOPIC = "I can only help with your streams and edits."
HELP = (
    "Tell me what you want in your own words. For example:\n\n"
    "a 60 second short of where I lose to the bot\n"
    "find the best clips from last night\n"
    "when did I talk about Riot?\n\n"
    "Once there's an edit, ask for changes the same way, like “bigger captions” or “undo that”."
)
STOPPED = "Stopped. Nothing was changed."
EDIT_MOVED = "This edit is on another version than when I asked. Say it again and I'll plan it on this one."
OUT_OF_DATE = "This plan is out of date. Ask again and I'll redo it."
RESTARTED = "I was restarted before I could answer that. Ask me again."
BROKE = "Something went wrong on my side, and nothing was changed. Try asking again."
NOTHING_RUNNING = "Nothing is running right now."

# How long a first read takes, per hour of footage. The full read is the spec's own figure. Several videos at once
# get the light read, without the picture work that is about 80% of the full one (`INDEX_STAGE_WEIGHTS`).
READ_MIN_PER_HOUR = 10.0
LIGHT_SHARE = 0.2
SAY_SLOW_MIN = 3.0  # shorter waits need no warning

_COUNT = ("no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")


def count(n: int) -> str:
    return _COUNT[n] if 0 <= n < len(_COUNT) else str(n)


def join(words: Sequence[str], last: str = "and") -> str:
    w = list(words)
    return w[0] if len(w) == 1 else f"{', '.join(w[:-1])} {last} {w[-1]}" if w else ""


def upper(s: str) -> str:
    return s[:1].upper() + s[1:]


def clock(s: float) -> str:
    """0:08, 48:12, 1:12:40."""
    n = max(0, round(s))
    h, m, sec = n // 3600, n % 3600 // 60, n % 60
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"


def minutes(m: float) -> str:
    n = max(1, round(m)) if m < 10 else 5 * round(m / 5)
    if n >= 90:
        half = round(n / 30) / 2
        return f"{half:g} hours"
    return "a minute" if n == 1 else f"{n} minutes"


def shorten(text: str, n: int = 48) -> str:
    t = re.sub(r"\s+", " ", text).strip().rstrip(".,;")
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0].rstrip(",;:. ") + "…"


def title_from(text: str) -> str:
    return upper(shorten(re.sub(r"\bi\b", "I", text.strip()))) or "New edit"


# ------------------------------------------------------------------ before an edit


@dataclass(frozen=True)
class Style:
    slug: str
    name: str
    aspect: str = "9:16"
    learning: bool = False  # it'll be learned from the videos added to this message


_SHAPE = {"short": "vertical short", "square": "square short", "long": "long-form video"}


def _shape(u: Any, style: Style | None) -> str:
    return _SHAPE[{"16:9": "long", "1:1": "square"}.get(style.aspect, "short") if style else (u.format or "short")]


def makes(u: Any, style: Style | None) -> str:
    """ "a 60-second vertical short", "three square shorts": what comes out."""
    shape = _shape(u, style)
    if u.count > 1:
        length = f", {duration(u.length_s)} each," if u.length_s else ""
        return f"{count(u.count)} {shape}s{length}"
    length = f"{duration(u.length_s, adjective=True)} " if u.length_s else ""
    article = "an" if re.match(r"(8|11|18)\b", length) else "a"
    return f"{article} {length}{shape}"


def duration(s: float, *, adjective: bool = False) -> str:
    if s < 90 and s != 60 or (adjective and s <= 60):
        n, unit = round(s), "second"
    else:
        n, unit = round(s / 60, 1), "minute"
    text = f"{n:g}"
    return f"{text}-{unit}" if adjective else f"{text} {unit}{'' if n == 1 else 's'}"


def part(u: Any, said_as: str = "") -> str:
    """ "where I lose to the bot", "your best moment". `said_as`: the message, for its own capitals."""
    if not u.which:
        return "your best moments" if u.count > 1 else "your best moment"
    label = next((str(c.label) for c in u.chips if c.kind == "range" and c.icon == "search"), "") or str(u.which)
    said = _recase(label[:1].lower() + label[1:], said_as)
    if re.match(r"(where|when|whenever|the)\b", said):
        return said
    return f"the part {said}" if said.startswith("about ") else f"the part about {said}"


def _recase(said: str, message: str) -> str:
    """Names the way they were typed: "riot internships" → "Riot internships"."""
    at = message.lower().find(said.lower())
    out = message[at : at + len(said)] if at > 0 else said
    return re.sub(r"\bi\b", "I", out)


def yours(text: str) -> str:
    """Said back to them: "where I lose to my bot" → "where you lose to your bot"."""
    swaps = {"i'm": "you're", "i've": "you've", "i'd": "you'd", "i'll": "you'll", "i": "you", "my": "your",
             "me": "you", "mine": "yours", "myself": "yourself", "am": "are", "we": "you", "our": "your",
             "us": "you"}  # fmt: skip
    return re.sub(r"[A-Za-z']+", lambda m: swaps.get(m.group(0).lower(), m.group(0)), text)


def in_style(style: Style | None) -> str:
    if style is None:
        return "edited just the way you described it"
    return f"in your {style.name} style"


def before_edit(u: Any, style: Style | None, source: str, said_as: str = "", refs: int = 1, *, clips: int = 0) -> str:
    """What I understood, before the work starts. `clips`: how many short clips are edited whole."""
    if clips:
        each = f"each of {source}" if clips > 1 else source
        if style is not None and style.learning:
            return f"I'll learn the style of {those_videos(refs)} first, then make {makes(u, style)} of {each}."
        return f"{upper(makes(u, style))} of {each}, {in_style(style)}."
    what = f"{makes(u, style)} of {yours(part(u, said_as))}"
    if style is not None and style.learning:
        return f"I'll learn the style of {those_videos(refs)} first, then make {what}. I'll look through {source}."
    return f"{upper(what)}, {in_style(style)}. I'll look through {source}."


def those_videos(n: int) -> str:
    return "that video" if n == 1 else "those videos"


def status(view: dict[str, Any]) -> str:
    """The running job in one line: the step it's on and the time left."""
    now = next((str(s["label"]) for s in view["steps"] if s["status"] == "active"), "")
    if not now:
        return NOTHING_RUNNING
    if view["paused"]:
        return "I'm paused while you're live. I'll pick it up again when you stop streaming."
    if now.startswith("Waiting"):
        return "I'm waiting for another edit to finish, then I'll start on this one."
    left = (
        f" About {view['eta'].removesuffix(' left').replace('min', 'more minutes')}."
        if "min left" in view["eta"]
        else ""
    )
    left = " Under a minute left." if view["eta"].startswith("Under") else left
    return f"I'm {now[:1].lower()}{now[1:]}.{left}"


_FILLER = frozenset(("each", "ones", "just", "really", "some", "for", "like", "now", "long", "will", "all"))


def left_out(u: Any) -> list[str]:
    """What I didn't get, and anything the style can't do: said, never dropped."""
    out: list[str] = []
    missed = [str(x) for x in u.unread if str(x) not in _FILLER]
    if missed:
        said = join([f"“{x}”" for x in missed])
        out.append(f"I didn't get {said}, so I left {'that' if len(missed) == 1 else 'those'} out.")
    return [*out, *u.notes]


def slow(unread_h: float, *, light: bool, videos: int = 1) -> str:
    """The first read of a stream takes a while: say so before it starts."""
    m = unread_h * READ_MIN_PER_HOUR * (LIGHT_SHARE if light else 1.0)
    if m < SAY_SLOW_MIN:
        return ""
    these = "this stream" if videos == 1 else "these streams"
    return f"This is the first time I've seen {these}, so it'll take about {minutes(m)}. I'll let you know."


def waiting(ahead: str = "the edit I'm on") -> str:
    return f"I'll start on that as soon as {ahead} is done."


# ------------------------------------------------------------------ after an edit


def done(result: dict[str, Any]) -> str:
    """What was made, and what couldn't be done."""
    made: list[dict[str, Any]] = result.get("deliverables") or []
    others = len(result.get("alternatives") or [])
    n = len(made)
    if n > 1:
        text = f"Done. Here are {count(n)}."
    elif others:
        text = f"Done. {upper(count(others + 1))} moments fit, and I used the best one."
    else:
        text = "Done."
    if result.get("failed"):
        text += f" {one_failed(result['failed'])}"
    if any(d.get("resolve_closed") for d in made):
        text += " Resolve closed while I was working, so I saved it as a video."
    skipped: list[dict[str, Any]] = []
    for d in made:
        skipped += d.get("skipped") or []
    for ask in dict.fromkeys(str(s["ask"]) for s in skipped):
        why = next(str(s.get("why") or "") for s in skipped if s["ask"] == ask)
        text += f" I couldn't do “{ask}”{': ' + why[:1].lower() + why[1:] if why else '.'}"
    names = [c for d in made for c in _names(d)]
    return " ".join(x for x in (text, *unreadable(result), credit(names)) if x)


def _names(made: dict[str, Any]) -> list[str]:
    rows: list[Any] = made.get("credits") or []
    return [str(c) for c in rows]


def credit(names: Sequence[str]) -> str:
    """Pictures it found online whose makers have to be named wherever the video is posted."""
    names = list(dict.fromkeys(names))
    if not names:
        return ""
    more = f"; and {count(len(names) - NAMED)} more" if len(names) > NAMED else ""
    return f"When you post this, give credit to: {'; '.join(names[:NAMED])}{more}."


NAMED = 5  # more than this are only in the text file next to the video


def not_a_chat(name: str) -> str:
    return (f"{name} isn't a saved Twitch chat that I can read. TwitchDownloader saves one if you pick JSON as the "
            "format.")  # fmt: skip


def chat_unread(name: str) -> str:
    return f"I couldn't read the chat in {name}, so I left it out. Save it again and add it, and I'll use it."


def unreadable(result: dict[str, Any]) -> list[str]:
    rows: list[dict[str, Any]] = result.get("unreadable") or []
    bad = [str(x["path"]).rsplit("/", 1)[-1] for x in rows]
    if not bad:
        return []
    rest = int(result.get("searched") or 0)
    used = "the other one" if rest == 1 else f"the other {count(rest)}"
    return [f"I couldn't read {join(bad[:3])}{' and more' if len(bad) > 3 else ''}, so I used {used}."]


def other_moments(alts: Sequence[dict[str, Any]]) -> str:
    """The moments it didn't use, offered in words. `day` is set on one that's in another stream."""
    if not alts:
        return ""
    at = [clock(float(a["start"])) + (f" in the {a['day']} stream" if a.get("day") else "") for a in alts]
    if len(alts) == 1:
        return f"Not the right one? There's also one at {at[0]}."
    return f"Not the right one? There are also moments at {join(at)}."


def use_instead(alt: dict[str, Any]) -> str:
    """The button for one of them. Its words are sent as a message, so they have to be enough to find it."""
    return f"Use {clock(float(alt['start']))}{' from ' + alt['day'] if alt.get('day') else ''} instead"


def moment_label(alt: dict[str, Any]) -> str:
    """One of the choices of "Which moment?"."""
    day = f"{alt['day']}, " if alt.get("day") else ""
    return f"{day}{clock(float(alt['start']))}  {shorten(str(alt.get('label') or ''), 32)}".strip()


def failed(error: str | None) -> str:
    """What happened, what's safe and what to do. The engine's own messages are already in plain words; anything
    that looks like code or a path stays in the log."""
    why = plain_error(error)
    return f"I couldn't finish that. {why} Your videos and earlier edits are safe."


_PLAIN = [
    (r"open (?:DaVinci )?Resolve first", "Resolve is closed. Open it, then try again."),
    (r"open a project in", "There's no project open in Resolve. Open one, then try again."),
    (r"PlanOutOfDate", "This edit changed while that was waiting, so I left it as it is. Ask for it again."),
    (r"couldn't find a moment to edit in (that|those) videos?", "I didn't find a moment that fits."),
    (r"couldn't read any of those videos", "None of those videos could be read."),
    (r"no such file|isn't there|moved or was deleted|FileNotFoundError", "A video it needs has moved or was deleted."),
    (r"no space left", "This Mac is out of disk space."),
    (r"no audio|no video stream|probe failed|invalid data found", "That video couldn't be read."),
    (r"couldn't download that clip.*(?:deleted|not exist|no longer|404|unavail)", "That clip isn't on Twitch anymore."),
    (r"couldn't download that clip", "I couldn't get that Twitch clip. Check the link, or add the clip as a file."),
    (
        r"yt-dlp|download|HTTP Error|HTTPS?Connection|urlopen|resolve host",
        "I couldn't download that video. Add it as a file instead.",
    ),
    (r"resolve", "DaVinci Resolve stopped answering."),
]  # fmt: skip


def plain_error(error: str | None) -> str:
    text = error or ""
    for pat, said in _PLAIN:
        if re.search(pat, text, re.IGNORECASE):
            return said
    return "Something went wrong while I was working on it."


def time_left(eta_s: float | None) -> str:
    """ "6 min left"; nothing until the estimate is steady."""
    if eta_s is None:
        return ""
    if eta_s < 50:
        return "Under a minute left"
    m = math.ceil(eta_s / 60 - 0.2)
    if m >= 90:
        return f"{round(m / 30) / 2:g} hours left"
    return f"{m} min left"


# ------------------------------------------------------------------ clips to pick from

NO_MORE_CLIPS = "That's all of them. Ask me to look in another stream, or describe what you're after."
NO_CLIPS_YET = "There are no clips to pick from here yet. Ask me for the best clips from a stream first."
WHICH_CLIPS = "Which ones? Tick them, or say something like “build the first two”."
NO_WHOLE_STREAMS = (
    "I don't download whole streams from Twitch, because they're so long. Add the recording as a file. For something "
    "shorter, paste a link to a Twitch clip and I'll get it myself."
)


TOO_MANY_CLIPS = "That's a lot of clips at once. Send me up to five links, then the next ones."


def getting_clips(n: int) -> str:
    return "I'll get that clip from Twitch first." if n == 1 else f"I'll get those {count(n)} clips from Twitch first."


def before_clips(source: str, what: str) -> str:
    looking = f"for {what}" if what else "for the moments that stand out"
    return f"I'll look through {source} {looking}."


def clips_found(n: int, shown: int, what: str) -> str:
    one = "One moment" if n == 1 else f"{upper(count(n))} moments"
    lead = f"{one} {'fits' if n == 1 else 'fit'}." if what else f"{one} stood out."
    if n > shown:
        return f"{lead} Here are the best {count(shown)}. Pick the ones you want."
    return f"{lead} Pick the ones you want." if n > 1 else lead


def more_clips(n: int, left: int) -> str:
    here = "Here's one more" if n == 1 else f"Here are {count(n)} more"
    return f"{here}." if left > 0 else f"{here}. That's all of them."


def no_clips(what: str, source: str) -> str:
    if what:
        return f"I couldn't find {what} in {source}."
    return f"Nothing stood out in {source}. Tell me what to look for and I'll try again."


def none_of_kind(kind: str) -> str:
    said = {"informational": "useful"}.get(kind, kind)
    return f"I can't tell if any of them are {said}, so these are the ones that stood out most."


def why_clip(signals: Sequence[dict[str, str]]) -> str:
    """The reasons on a card, in a few words: "Chat spiked, 3 viewer clips"."""
    said: list[str] = []
    for s in signals:
        label = str(s["label"])
        if m := re.match(r"Chat ×([\d.]+)", label):
            said.append("chat spiked" if float(m.group(1)) >= 2 else "chat picked up")
        elif m := re.match(r"Cue: “(.+)”", label):
            said.append(f"you said “{m.group(1)}”")
        elif m := re.match(r"(Loud reactions?|Laughing|Screaming|Cheering|Gasp)", label):
            word = m.group(1).lower()
            said.append({"gasp": "a gasp", "loud reaction": "a loud reaction"}.get(word, word))
        elif m := re.match(r"Marker: (.+)", label):
            said.append(f"your marker “{m.group(1)}”")
        else:
            said.append(label[:1].lower() + label[1:])
    return upper(", ".join(list(dict.fromkeys(said))[:2])) or "It fits what you asked for"


def without_style(name: str) -> str:
    return f"Your {name} style is for another shape, so I won't use it for this."


def before_build(u: Any, style: Style | None, n: int) -> str:
    what = makes(u, style) if n == 1 else f"{count(n)} {_shape(u, style)}s"
    return f"{upper(what)}, {in_style(style) if not style or not style.learning else 'in the style you added'}."


def one_failed(failed: Sequence[dict[str, str]]) -> str:
    names = join([f"“{shorten(str(f['title']), 40)}”" for f in failed])
    return f"I couldn't make {names}. The rest came out fine."


# ------------------------------------------------------------------ questions about a stream

GETTING_MARKERS = "I'll get your markers from Twitch first."
NO_MARKERS = "I don't see any markers on that stream. They come from Twitch, so I need its link to read them."
CANT_TELL = "I can't tell from that recording."


def during(source: str) -> str:
    """ "last night's stream" → "last night"; otherwise "in your last 3 streams"."""
    m = re.fullmatch(r"(last night|yesterday|today|[A-Z][a-z]+day)'s streams?", source)
    if not m:
        return f"in {source}"
    return m.group(1) if m.group(1)[0].islower() else f"on {m.group(1)}"


def not_read_yet(source: str, hours: float, n: int) -> str:
    m = max(1.0, hours * READ_MIN_PER_HOUR)
    those = "it" if n == 1 else "them"
    return f"I haven't read {source} yet, so I can't say. Reading {those} takes about {minutes(m)}. Want me to?"


def some_not_read(n: int) -> str:
    return f"I haven't read {'one' if n == 1 else count(n)} of those streams yet, so that isn't in here."


def how_long(rows: Sequence[tuple[str, float]]) -> str:
    if len(rows) == 1:
        return f"It was {span(rows[0][1])} long."
    return "\n".join(f"{day}  {span(s)}" for day, s in rows)


def span(s: float) -> str:
    """ "2 hours 14 minutes", "45 minutes"."""
    m = max(1, round(s / 60))
    h, m = divmod(m, 60)
    hours = f"{h} hour{'' if h == 1 else 's'}" if h else ""
    mins = f"{m} minute{'' if m == 1 else 's'}" if m or not h else ""
    return " ".join(x for x in (hours, mins) if x)


def times_said(what: str, n: int) -> str:
    if n == 0:
        return f"I didn't hear “{what}” at all."
    return f"I heard “{what}” {'once' if n == 1 else 'twice' if n == 2 else f'{n} times'}."


def comes_up(n: int) -> str:
    return "It comes up here:" if n == 1 else f"It comes up in {count(n)} places:"


def not_in(what: str, source: str) -> str:
    return f"I couldn't find anything about “{shorten(what, 60)}” in {source}."


def after_the_end(at: float, duration: float) -> str:
    return f"That stream is {clock(duration)} long, so there's nothing at {clock(at)}."


def at_that_time(at: float, heard: str, title: str) -> str:
    where = f" That's during “{title}”." if title else ""
    if not heard:
        return f"Nobody says anything around {clock(at)}.{where}"
    return f"Around {clock(at)}: “{heard}”.{where}"


_FOR = {
    "laugh": "laughing",
    "scream": "yelling",
    "chat": "chat going off",
    "clips": "viewers making clips",
    "spike": "loud moments",
}


def stood_out(n: int, where: str, kind: str | None) -> str:
    if kind:
        return f"The most {_FOR[kind]} {where}:" if kind in ("laugh", "scream") else f"{upper(_FOR[kind])} {where}:"
    return f"{upper(count(n))} part{'' if n == 1 else 's'} stood out {where}:"


def nothing_stood_out(kind: str | None) -> str:
    return f"I didn't find any {_FOR[kind]} there." if kind else "Nothing stood out there."


def why_there(signals: dict[str, float], usual: dict[str, float], kind: str | None) -> str:
    """Why a moment stood out, from what was measured there. Two reasons at most, the most unusual ones first:
    `usual` is what the stream's other moments measure."""
    much = {s: signals.get(s, 0.0) / (usual.get(s) or 1.0) for s in ("clips", "chat", "laugh", "scream", "cheer",
                                                                    "gasp", "spike", "loud")}  # fmt: skip
    over = sorted((s for s in much if much[s] > 1.0), key=lambda s: -much[s])
    most = [max(much, key=lambda s: much[s])] if max(much.values()) > 0 else []
    has = [*([kind] if kind else []), *(over or most)]
    return f"{upper(join([_STOOD_OUT[s] for s in list(dict.fromkeys(has))[:2]]))}." if has else ""


# ------------------------------------------------------------------ opening an edit

RESOLVE_CLOSED = "Resolve is closed. Open it and ask me again, or I can save a timeline file you can import."
NO_VIDEO_YET = "This version doesn't have a video yet, so I'm making one."
IN_FINDER = "It's selected in Finder."
OPENING = "Putting it on a timeline."
OTHER_EDITOR = "I can only save a timeline file for Resolve and Premiere, not for that one. I can still save it."
SAVING_TIMELINE = "I'll save a timeline file, with its clips next to it."
GONE = "I can't find that edit's files anymore. They may have been moved or deleted."


def opened(timeline: str) -> str:
    return f"It's open in Resolve, as {timeline}."


def timeline_saved(manual: int) -> str:
    text = (
        "I saved a timeline file. In Resolve, choose File, Import, Timeline to open it. "
        "The .xml next to it is for Premiere: choose File, Import there."
    )
    if manual:
        text += " Volume, fades and some effects don't travel in that kind of file, so check those."
    return text


def took(seconds: float, verb: str = "Edited") -> str:
    if seconds < 90:
        return f"{verb} in {max(1, round(seconds))} s"
    if seconds < 5400:
        return f"{verb} in {round(seconds / 60)} min"
    return f"{verb} in {round(seconds / 1800) / 2:g} hours"


def refused(error: str) -> str:
    """The engine wouldn't start it. Its own words when they're plain, else a general line."""
    said = error.strip("'\" ").splitlines()[0] if error.strip() else ""
    if (
        not said
        or len(said) > 140
        or re.search(r"preset|index|segment|candidate|tier|[/\\{}_]|\bIR\b", said, re.IGNORECASE)
    ):
        return "I couldn't start that. Check the videos you added are still there, then ask again."
    return f"I couldn't start that: {said[:1].lower() + said[1:]}."


def saved_style(name: str) -> str:
    return f"I saved that style as {name}."


def not_renamed(error: str) -> str:
    said = error.strip("'\" ").replace("preset", "style")
    return f"I couldn't rename it: {said[:1].lower() + said[1:]}."


def which_did_you_mean(ctx: Any, guess: str) -> tuple[str, list[tuple[str, str]]]:
    """(a short question, [(choice, what it means)]) for a message that could be two things."""
    said: dict[str, str] = {
        "edit": "Make a new edit" if ctx.edit_open else "Make an edit from it",
        "change": "Change this edit",
        "clips": "Show me clips to pick from",
        "ask_stream": "Answer it from my streams",
        "ask_edit": "Tell me about this edit",
        "pick_other": "Use a different moment",
        "build": "Make the clips I picked",
        "style": "Copy the style",
        "read": "Only read the video",
        "status": "Tell me how it's going",
        "stop": "Stop",
        "apply": "Apply the changes",
        "discard": "Leave it as it is",
        "undo": "Go back a version",
    }
    likely = ["apply", "discard"] if ctx.plan_open else ["status", "stop"] if ctx.working else []
    if ctx.clips:
        likely.append("build")
    if ctx.refs_added:
        likely.append("style")
    likely += ["change", "edit"] if ctx.edit_open else ["edit", "ask_stream", "clips"]
    if guess in said:
        likely.insert(0, guess)
    order = list(dict.fromkeys(likely))[:3]
    return "I'm not sure what you'd like. Which one is it?", [(said[i], i) for i in order]


# ------------------------------------------------------------------ changing an edit

NO_EDIT = "There's no edit open here yet. Tell me what to make first, or open one from Chats."
NO_PLAN = "There are no changes waiting. Tell me what to change."
LEFT_AS_IS = "Okay, I left it as it is."
FIRST_VERSION = "This is the first version, so there's nothing to undo."
ONE_AT_A_TIME = "I'm still making the last change. I'll plan this one as soon as it's in."
STILL_CHANGING = "I'm still making the last change. Press that again once it's in."
TRY_SAYING = "Try something like “bigger captions”, “no zoom at 0:08” or “quieter music at the end”."


def past_the_end(t: float, duration: float) -> str:
    return f"This edit is only {clock(duration)} long, so there's nothing at {clock(t)}. Which part do you mean?"


def quoted(asks: Sequence[str]) -> str:
    return join([f"“{shorten(a, 60)}”" for a in asks])


def not_understood(asks: Sequence[str]) -> list[str]:
    if not asks:
        return []
    it = "it" if len(asks) == 1 else "them"
    return [f"I didn't get {quoted(asks)}, so I left {it} out."]


STAYS_IN = "Okay, that stays in."


def made_without(what: Sequence[str]) -> str:
    """Asked for along with cuts, in an edit that was made without it."""
    said = join(what)
    return f"This edit was made without {said}. To get {said}, ask for just that and I'll make it again."


HOW_TO_POINT = "Tell me a time or a few words you say there, or pick the part on the timeline."


def not_there(missing: Sequence[str], *, too_much: bool, vague: Sequence[str]) -> list[str]:
    """Cuts that couldn't be placed: said, never guessed."""
    out: list[str] = []
    heard = [m for m in missing if m.startswith(("“", "any "))]
    if heard:
        out.append(f"I didn't hear {join(heard)}.")
    if any(m == "that time" for m in missing):
        out.append("The edit isn't that long.")
    if any(m.startswith("anything ") for m in missing):
        out.append("There's nothing there to cut.")
    if about := [m for m in missing if m not in heard and m != "that time" and not m.startswith("anything ")]:
        out.append(f"I couldn't find the part about {join([yours(a) for a in about])}.")
    if too_much:
        out.append("That would cut nearly all of it, so I left it alone.")
    if vague:
        out.append(f"I need to know which part you mean by {quoted(vague)}.")
    return out


def also_cut(u: Any) -> str:
    """ "I'll also cut the pauses and the part where you talk about food.": what happens once it's made."""
    kinds = {"silence": "the pauses", "fillers": "the filler words", "swearing": "the swearing"}
    ends = {"first": "the start", "last": "the end"}
    cuts: list[str] = []
    keeps: list[str] = []
    for e in u.cuts:
        if e.kind == "keep":
            keeps.append(yours(e.whole) if e.whole else "that part")
        elif e.kind == "word":
            cuts.append(f"every “{e.about}”")
        elif e.edge is not None:
            where = f"{'what comes before' if e.edge.side == 'before' else 'what comes after'} {yours(e.edge.whole)}"
            cuts.append(ends.get(e.edge.side) or (where if e.edge.whole else "that part"))
        else:
            cuts.append(kinds.get(e.kind) or yours(e.whole))
    says = [f"cut {join(list(dict.fromkeys(cuts)))}"] if cuts else []
    says += [f"keep only {join(keeps)}"] if keeps else []
    return f"I'll {join(says)}." if says else ""


def didnt_get_change(asks: Sequence[str], *, offers: bool = False) -> str:
    if offers:
        return f"I didn't get {quoted(asks)}. {DID_YOU_MEAN}"
    return f"I didn't get what to change{f' with {quoted(asks)}' if asks else ''}. {TRY_SAYING}"


DID_YOU_MEAN = "Did you mean one of these?"


def nothing_to_do(why: str) -> str:
    """The planner's own reason, about a part of the edit instead of "this range"."""
    said = why.replace("this range", "that part").replace("Put In/Out around the cut", "Name a part with a cut in it")
    said = re.sub(r"\b(\d(?:\.\d+)?) s\b", r"\1 seconds", said)
    return re.sub(r"\b(?:zoom|media|sfx|clip|cap|music|fx)_\d+\b", "that", said)


def plain_question(q: str) -> str:
    return nothing_to_do(q)


def plan_says(
    changes: int, seconds: float, skipped: Sequence[tuple[str, str]], unread: Sequence[str], *, offers: bool = False
) -> str:
    """Above the plan: what it is, what it does to the length, and what isn't in it."""
    says = ["Here's the change." if changes == 1 else f"Here are {count(changes)} changes."]
    if abs(seconds) >= 0.1:
        n = round(abs(seconds), 1)
        says.append(f"The edit gets {n:g} second{'' if n == 1 else 's'} {'shorter' if seconds < 0 else 'longer'}.")
    for ask, why in skipped:
        reason = nothing_to_do(why)
        reason = reason if reason.startswith("I ") else reason[:1].lower() + reason[1:]
        says.append(f"I left out “{shorten(ask, 60)}”: {reason}")
    return " ".join([*says, *not_understood(unread), *([DID_YOU_MEAN] if offers else [])])


def changed(result: dict[str, Any], ops: Sequence[dict[str, str]]) -> str:
    """After a change was made: what it did, and who to name now that it's in."""
    return " ".join(x for x in (_changed(result, ops), credit(_names(result))) if x)


def _changed(result: dict[str, Any], ops: Sequence[dict[str, str]]) -> str:
    """Edits made by hand in Resolve are always mentioned."""
    did = [str(o["label"]) for o in ops]
    said = [d[:1].lower() + d[1:] for d in did]
    text = f"Done: {join(said)}." if 0 < len(said) <= 3 else "Done." if not said else f"Done, all {count(len(said))}."
    timeline = str(result.get("timeline") or "")
    if result.get("clash"):
        return (f"{text} This clashes with something you changed by hand in Resolve, so I made it as a separate video. "
                "Your timeline is as you left it.")  # fmt: skip
    if result.get("resolve_error"):
        return f"{text} Resolve wouldn't take it, so I made it as a video instead."
    if result.get("reconciled"):
        return f"{text} I kept what you changed by hand in Resolve. It's on the timeline {timeline}."
    if result.get("warning"):
        return (f"{text} You changed the last timeline by hand in ways I can't carry over, so this one is on a new "
                f"timeline, {timeline}, without them. Yours is still there.")  # fmt: skip
    if result.get("resolve"):
        return f"{text} It's on the timeline {timeline} in Resolve."
    return text


def back_to(n: int) -> str:
    return f"Back to version {n}."


def already_on(n: int) -> str:
    return f"You're already on version {n}."


def no_such_version(n: int, last: int) -> str:
    return f"There's no version {n}. " + ("There's only one version so far." if last == 1 else f"The newest is {last}.")


def other_version(n: int, now: int) -> str:
    picked = f"version {n}" if n >= 1 else "an older version"
    back = f", or ask me to go back to version {n}" if n >= 1 else ""
    return (
        f"That part is from {picked} of this edit, and it's on version {now} now, so the times don't match. "
        f"Pick it again in version {now}{back}."
    )


_NOTES = {
    "offline": "Resolve isn't open, so I can't see your notes. Open your project there, then ask again.",
    "no_timeline": "There's no timeline open in Resolve. Open the edit there, then ask again.",
    "not_ours": "The timeline open in Resolve isn't one I made, so I can't change it from here.",
    "none": "I don't see any notes on the timeline. In Resolve, add a marker, drag it over the part you mean, and "
    "write what to change in its note.",
}


def no_notes(state: str) -> str:
    return _NOTES.get(state, _NOTES["offline"])


# ------------------------------------------------------------------ questions about an edit

_STOOD_OUT = {
    "loud": "it's one of the loudest parts of the stream",
    "spike": "the sound suddenly jumps there",
    "cue": "what's said there sounds like a highlight",
    "speech": "there's a lot of talking",
    "cuts": "the picture changes a lot",
    "chat": "chat was moving fast",
    "clips": "viewers clipped it",
    "laugh": "there's a lot of laughing",
    "scream": "someone screams",
    "gasp": "someone gasps",
    "cheer": "there's cheering",
}


_COUNTED = (
    ("zoom", "zoom", "zooms"),
    ("sound|sfx", "sound", "sounds"),
    ("meme|picture|image|insert", "picture", "pictures"),
    ("caption|subtitle", "caption", "captions"),
    ("cuts?|clips", "cut", "cuts"),
)
_ASKS_SHAPE = re.compile(
    r"\b(?:vertical|square|widescreen|size|format|aspect|resolution|shape|1080|4k)\b|\b9 ?[:x] ?16\b"
)
_ASKS_PART = re.compile(r"\b(?:where|when|which (?:part|stream|bit|vod)|from|original|time)\b")


def shape(width: int, height: int) -> str:
    r = width / height
    return "square" if abs(r - 1) < 0.02 else "vertical" if r < 0.7 else "tall" if r < 1 else "widescreen"


def why_this(more: dict[str, Any], asked: str) -> str:
    """Why this part: what stood out, or what was asked for (`asked`: "where you lose to the bot")."""
    signals: dict[str, float] = more.get("signals") or {}
    best = str(more.get("strongest") or "")
    named = [_STOOD_OUT[best]] if best in _STOOD_OUT else []
    named += [_STOOD_OUT[s] for s in ("clips", "chat", "laugh", "scream", "cheer") if signals.get(s) and s != best]
    if asked:
        fits = f"It's the closest match I found to {asked}"
        return f"{fits}, and {named[0]}." if named else f"{fits}."
    if named:
        return f"I picked it because {join(named[:2])}."
    return "It's the part you picked."


def about_edit(t: str, view: dict[str, Any], more: dict[str, Any], asked: str) -> str:  # noqa: PLR0911
    """One or two sentences, only from the edit itself. `t`: the question in lower case."""
    length = f"It's {duration(float(view['duration_s']))} long."
    size = f"It's {shape(view['width'], view['height'])}, {view['width']} by {view['height']}."
    of = f" of {view['source']}" if view.get("source") else ""
    where = f"It's {view['range']}{of}." if view.get("range") else ""
    style = (
        f"It's in your {more['style_name']} style." if more.get("style_name") else "I made it without a saved style."
    )
    counts: dict[str, int] = more.get("counts") or {}
    if re.search(r"\bwhy\b|\breason\b|\bhow come\b", t):
        return " ".join(x for x in (why_this(more, asked), where) if x)
    for word, one, many in _COUNTED:
        if re.search(rf"\bhow many\b.*\b(?:{word})", t):
            n = counts.get(one, 0)
            return f"It has {'no' if n == 0 else count(n)} {one if n == 1 else many}."
    if re.search(r"\b(?:music|song|track)\b", t):
        return f"The music is {more['music']}." if more.get("music") else "It has no music."
    if re.search(r"\bfont\b", t) and more.get("font"):
        return f"The captions are in {more['font']}."
    if re.search(r"\bchange[ds]?\b|\bversions?\b|\bdifferent\b", t):
        notes: list[str] = more.get("changes") or []
        if not notes:
            return "Nothing yet. This is the first version."
        return f"This is version {view['version']}. The last change was “{shorten(notes[0], 80)}”."
    if re.search(r"\bstyle\b|\blook\b|\bpreset\b", t):
        return style
    if re.search(r"\bhow long\b|\blength\b|\bduration\b|\bseconds\b|\bminutes?\b", t):
        return length
    if _ASKS_SHAPE.search(t):
        return size
    if where and _ASKS_PART.search(t):
        return where
    return " ".join(x for x in (f"{length[:-6]} long and {shape(view['width'], view['height'])}.", where, style) if x)


# ------------------------------------------------------------------ styles

WHICH_VIDEOS = "Add a video or two whose style you like, or paste a link, and I'll learn from them."
WONT_ASK_AGAIN = "Okay, I'll leave it and won't ask about that again."
STYLE_GONE = "That style isn't there any more."
STYLE_MOVED_ON = "That's been changed again since, so I left it as it is."
PUT_BACK = "Okay, it's back to how it was."
NOTHING_TO_UNDO = "There's nothing to undo right now."
NO_USUAL = "You don't have a usual style. Say which one you mean, or ask which styles you have."

_MAKES = {"9:16": "vertical shorts", "1:1": "square shorts", "16:9": "long-form videos", "4:5": "tall videos"}
_INCLUDES = {
    "captions": "captions", "zooms": "zooms", "sounds": "sound effects", "pictures": "pictures", "music": "music",
}  # fmt: skip


def before_learning(n: int, into: str | None) -> str:
    what = those_videos(n)
    return f"I'll learn from {what} for your {into} style." if into else f"I'll learn the style of {what} and save it."


def learned_style(name: str, style: dict[str, Any], *, new: bool) -> str:
    first = saved_style(name) if new else f"{name} is up to date."
    return f"{first} It makes {style_has(style)}."


def not_measured(n: int) -> str:
    return "I couldn't use one of the videos." if n == 1 else f"I couldn't use {count(n)} of the videos."


def style_has(style: dict[str, Any]) -> str:
    """ "vertical shorts with yellow captions in capitals, smooth zooms and music, and no pictures"."""
    from polish.grammar import COLORS

    def part(name: str) -> dict[str, Any]:
        return style.get(name) or {}

    caps, zoom = part("captions"), part("zoom")
    has: list[str] = []
    no: list[str] = []
    if caps.get("enabled", True):
        color = next((c for c, h in COLORS.items() if h == str(caps.get("fill", "#FFFFFF")).upper()), "")
        has.append(f"{color} captions".strip() + (" in capitals" if caps.get("uppercase", True) else ""))
    else:
        no.append("captions")
    if zoom.get("enabled", True):
        often = float(zoom.get("max_per_min", 6.0))
        rate = f"up to {count(round(often))} a minute" if often >= 2 else "now and then"  # noqa: PLR2004
        has.append(f"{'snappy' if zoom.get('style') == 'punch' else 'smooth'} zooms, {rate}")
    else:
        no.append("zooms")
    for name, words, on in (("sfx", "sound effects", True), ("inserts", "pictures", False), ("music", "music", False)):
        (has if part(name).get("enabled", on) else no).append(words)
    makes_ = _MAKES.get(str(part("format").get("aspect")), "videos")
    ends = f", and no {join(no, 'or')}" if no else ""
    return f"{makes_} with {join(has)}{ends}" if has else f"{makes_} with no {join(no, 'or')}"


def style_is(name: str, style: dict[str, Any], *, refs: int, builtin: bool, usual: bool) -> str:
    out = f"{name} makes {style_has(style)}."
    if builtin:
        out += " It's built in."
    elif refs:
        out += f" It was learned from {count(refs)} {'video' if refs == 1 else 'videos'}."
    return f"{out} It's your usual style." if usual else out


def styles_are(mine: Sequence[str], builtin: Sequence[str], usual: str | None) -> str:
    named = [f"{n} (your usual one)" if n == usual else n for n in mine]
    first = f"You have {count(len(mine))} of your own: {join(named)}. " if mine else "You haven't saved a style yet. "
    if usual in builtin:
        rest = f"{join(builtin)} are built in, and {usual} is your usual one."
    else:
        rest = f"{join(builtin)} are built in."
    return first + rest + ("" if usual else " None of them is your usual one.")


def style_changed(name: str, said: str, *, usual: bool) -> str:
    return f"{name} has {said} now." + (" That's your usual style, so new edits get it." if usual else "")


def own_copy(name: str, said: str, of: str | None, aspect: str, *, usual: bool) -> str:
    if of is None:
        return (f"I saved a style for that, called {name}, with {said}. "
                f"It makes {_MAKES.get(aspect, 'videos')}, and it's your usual style now.")  # fmt: skip
    ends = " It's your usual style now." if usual else ""
    return f"{of} is built in, so I made your own copy, called {name}, with {said}.{ends}"


def style_already(name: str, has: Sequence[str], unread: Sequence[str]) -> str:
    first = f"{name} already has {join(has)}, or can't go further." if has else ""
    return f"{first} {style_leftovers([], unread)}".strip()


def style_leftovers(already: Sequence[str], unread: Sequence[str]) -> str:
    out: list[str] = []
    if already:
        out.append(f"It already had {join(already)}.")
    if unread:
        out.append(f"I didn't get {quoted(unread)}.")
    return " ".join(out)


def didnt_get_style_change(unread: Sequence[str]) -> str:
    got = f"I didn't get {quoted(unread)}. " if unread else "I'm not sure what to change in it. "
    return got + "In a style I can change captions, zooms, sound effects, pictures, music, pauses and color."


def edits_include(now: dict[str, str]) -> str:
    on = [_INCLUDES[k] for k, v in now.items() if v == "on"]
    off = [_INCLUDES[k] for k, v in now.items() if v == "off"]
    has = f"have {join(on)}" if on else ""
    lacks = f"won't have {join(off, 'or')} unless you ask for them" if off else ""
    if has and lacks:
        return f"New edits will {has}, and {lacks}."
    return f"New edits will {has}." if has else f"New edits {lacks}."


def include_already(now: dict[str, str]) -> str:
    return "They already do." if set(now.values()) == {"on"} else "That's how it already is for new edits."


def copy_removed(name: str) -> str:
    return f"Okay, {name} is gone and everything is back to how it was."


def usual_now(name: str | None) -> str:
    return f"{name} is your usual style now." if name else "Okay, new edits won't use a style unless you ask for one."


def usual_again(name: str | None) -> str:
    return f"{name} is your usual style again." if name else "Okay, you have no usual style again."


def usual_already(name: str | None) -> str:
    return f"{name} is already your usual style." if name else "You don't have a usual style, so that's how it is now."


def built_in(name: str, what: str) -> str:
    return f"{name} is built in, so it can't be {what}. Say “copy {name}” to make one of your own from it."


def delete_style(name: str) -> str:
    return f"Delete {name}? Edits you've already made with it stay as they are."


def style_deleted(name: str, *, usual: bool) -> str:
    return f"I deleted {name}." + (" It was your usual style, so new edits won't use one." if usual else "")


def made_often(which: str) -> tuple[str, str]:
    """(what they did again and again, what the style would have) for a suggestion's id."""
    from polish.grammar import COLORS

    if which.startswith("captions.fill."):
        name = next((c for c, h in COLORS.items() if h == which.rpartition(".")[2].upper()), None)
        return (f"made captions {name}", f"{name} captions") if name else ("changed the caption color", "that color")
    return {
        "zoom.down": ("made zooms smaller", "gentler zooms"),
        "zoom.up": ("made zooms stronger", "zooms that go in closer"),
        "captions.bigger": ("made captions bigger", "bigger captions"),
        "captions.smaller": ("made captions smaller", "smaller captions"),
        "music.down": ("turned the music down", "quieter music"),
    }.get(which, ("made the same change", "that change"))


def offer_style(did: str, times: int, name: str | None) -> str:
    return f"You've {did} {count(times)} times. Want that " + (f"in {name}?" if name else "every time?")


# ------------------------------------------------------------------ places left empty


def slots_left(slots: Sequence[dict[str, Any]]) -> str:
    """ "I left one spot empty at 0:34. What should go there?" """
    at = clock(float(slots[0]["start_s"]))
    about = str(slots[0].get("query") or "").strip()
    hint = f" I looked for {shorten(about, 40)} and found nothing good." if about else ""
    if len(slots) == 1:
        return f"I left one spot empty at {at}.{hint} What should go there?"
    return f"I left {count(len(slots))} spots empty. The first is at {at}.{hint} What should go there?"
