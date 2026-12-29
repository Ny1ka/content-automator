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


def makes(u: Any, style: Style | None) -> str:
    """ "a 60-second vertical short", "three square shorts": what comes out."""
    fmt = {"16:9": "long", "1:1": "square"}.get(style.aspect, "short") if style else (u.format or "short")
    shape = _SHAPE[fmt]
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


def before_edit(u: Any, style: Style | None, source: str, said_as: str = "", refs: int = 1) -> str:
    """What I understood, before the work starts."""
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
    if any(d.get("resolve_closed") for d in made):
        text += " Resolve closed while I was working, so I saved it as a video."
    skipped: list[dict[str, Any]] = []
    for d in made:
        skipped += d.get("skipped") or []
    for ask in dict.fromkeys(str(s["ask"]) for s in skipped):
        why = next(str(s.get("why") or "") for s in skipped if s["ask"] == ask)
        text += f" I couldn't do “{ask}”{': ' + why[:1].lower() + why[1:] if why else '.'}"
    return " ".join([text, *unreadable(result)])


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
    (r"couldn't find a moment to edit in (that|those) videos?", "I didn't find a moment that fits."),
    (r"couldn't read any of those videos", "None of those videos could be read."),
    (r"no such file|isn't there|moved or was deleted|FileNotFoundError", "A video it needs has moved or was deleted."),
    (r"no space left", "This Mac is out of disk space."),
    (r"no audio|no video stream|probe failed|invalid data found", "That video couldn't be read."),
    (r"yt-dlp|download|HTTP|urlopen|resolve host", "I couldn't download that video. Add it as a file instead."),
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
