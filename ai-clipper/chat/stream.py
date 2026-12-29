"""Questions about a stream, answered only from what was heard, seen and measured in it (spec §6).

Nothing here interprets: an answer is a time, a quote, a title the stream already has, or a measurement. When
what was asked isn't there, that's the answer.
"""

# ruff: noqa: E501  (one pattern per line reads better than wrapped ones)
from __future__ import annotations

import bisect
import re
from dataclasses import dataclass
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from engine import segments as seg
from engine.find import find_candidates, search_transcript
from index.view import IndexView

from . import answer
from .edits import Footage, hours_to_read, pick_footage
from .facts import Video, source_label
from .refer import moment, norm, quoted, without_footage, without_quoted
from .route import Route
from .store import Message, Part, Thread

if TYPE_CHECKING:
    from .service import ChatService, Turn

LINES = 5  # spec §6: at most five
BEST = 3
QUOTES = 3
FURTHER = 10  # "look further back": this many of the newest recordings
AROUND_S = 12.0  # "what was I saying at 0:08": this much on either side


@dataclass(frozen=True)
class Stream:
    video: Video
    view: IndexView
    day: str  # said before a time when there are several


@dataclass(frozen=True)
class Line:
    """One moment of an answer, and what a short of it would be made from."""

    stream: Stream
    start: float
    end: float
    at: float
    title: str = ""
    why: str = ""
    quote: str = ""

    def said(self, several: bool) -> str:
        when = f"{self.stream.day}, {answer.clock(self.at)}" if several else answer.clock(self.at)
        what = f"“{self.quote}”" if self.quote else ". ".join(x for x in (self.title.rstrip(".! "), self.why) if x)
        return f"{when}  {what}"

    def to_json(self) -> dict[str, Any]:
        label = self.title or self.quote
        return {"start": round(self.start, 2), "end": round(self.end, 2), "label": label,
                "footage": self.stream.video.path}  # fmt: skip


# ------------------------------------------------------------------ what's being asked

# Words that say it's a question about a stream, not what to look for in it.
_ASKING = frozenset(
    "stream streams streamed stream's vod vods vod's video videos recording recordings broadcast night yesterday "
    "today tonight monday tuesday wednesday thursday friday saturday sunday monday's tuesday's wednesday's "
    "thursday's friday's saturday's sunday's morning evening afternoon happen happened happens happening talk talked "
    "talking mention mentioned mentioning saying tell told telling remind find where's what's when's who's time times "
    "timestamp did does was were ever even actually exactly first last start started second part parts bit bits "
    "moment moments anything something everything please thanks full actual give show best funniest good great highlights "
    "highlight recap catch fill went going down after before during between since until while midnight half hour hours "
    "minute minutes end ending beginning many often much long play played playing chat i'm i've we've been being recorded "
    "that's any someone anyone somebody guy person thing things stuff around about point again late earlier done".split()
)
_BEST = re.compile(r"\b(?:best|funniest|highlights?|good (?:bits|parts|moments)|stood out|craziest|wildest)\b")
_GAMES = re.compile(r"\b(?:what|which) (?:games?|did (?:i|we) play)\b|\bgames? did\b")
_LENGTH = re.compile(r"\bhow long (?:was|is|did|were)\b.*\b(?:streams?|vods?|recordings?|broadcast|i (?:stream|live))\b|"
                     r"\bhow long (?:did|was) (?:i|we) (?:stream|live|on)\w*")  # fmt: skip
_MARKERS = re.compile(r"\bmarkers?\b|\bi mark(?:ed)?\b")
_COUNT = re.compile(
    r"\bhow (?:many times|often) (?:did|do|have) (?:i|we|he|she|they|chat|anyone)\w* (?:say|said)\b (?P<q>.+)"
)
_SOUNDS = [
    ("laugh", r"laugh\w*|giggl\w*|crack(?:ed|ing) up|los(?:e|ing) it|funniest"),
    ("scream", r"scream\w*|yell\w*|shout\w*|rag(?:e|ed|ing)"),
    ("chat", r"chat (?:was |were |is )?(?:going |went |go |popp?ed |blew |spamm?\w*)|chat (?:was )?(?:crazy|wild|feral|hype)"),
    ("clips", r"viewers? clip\w*|(?:any\w*|people|someone|chat) clip(?:ped)?"),
    ("spike", r"loud(?:est)?|noisiest"),
]  # fmt: skip


def topic(text: str) -> list[str]:
    """What to look for, in the words it was asked in."""
    from context.segments import STOP

    if exact := quoted(text):
        return exact.split()
    words = re.findall(r"[A-Za-z0-9][\w'-]*", without_footage(text))
    return [w for w in words if w.lower() not in _ASKING and w.lower() not in STOP and len(w) > 2]


def part_of_stream(text: str, s: Stream) -> tuple[float, float, str] | None:
    """ "after midnight", "the second half", "the last hour": (from, to, how to say it)."""
    t, end = norm(text), s.view.duration
    if m := re.search(r"\b(after|before|past) midnight\b", t):
        start = s.video.when.start
        midnight = (start + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        at = (midnight - start).total_seconds()
        if m.group(1) == "before":
            return 0.0, min(end, at), "before midnight"
        return min(end, at), end, "after midnight"
    if m := re.search(r"\b(first|second|last) half\b", t):
        return (0.0, end / 2, "in the first half") if m.group(1) == "first" else (end / 2, end, "in the second half")
    if m := re.search(r"\b(first|last|final) (?:(\d+|an?|two|three|couple(?: of)?|few) )?(hour|minute)s?\b", t):
        n = {"": 1, "a": 1, "an": 1, "two": 2, "three": 3, "couple": 2, "couple of": 2, "few": 3}.get(m.group(2) or "")
        span = float(n or m.group(2)) * (3600 if m.group(3) == "hour" else 60)
        said = f"in the {'first' if m.group(1) == 'first' else 'last'} {m.group(0).split(' ', 1)[1]}"
        return (0.0, min(end, span), said) if m.group(1) == "first" else (max(0.0, end - span), end, said)
    if re.search(r"\b(?:at|near|towards?|by) the (?:very )?end\b", t):
        return max(0.0, end - max(600.0, end / 10)), end, "near the end"
    if re.search(r"\b(?:at|near|in) the (?:very )?(?:start|beginning)\b|\bhow (?:does|did) it (?:start|begin)\b", t):
        return 0.0, min(end, max(600.0, end / 10)), "near the start"
    return None


# ------------------------------------------------------------------ the answers


def do_ask_stream(svc: ChatService, turn: Turn) -> None:
    if (n := turn.args.get("back")) is not None:
        videos = svc.facts.recordings(int(n))
        got: Footage | None = Footage(videos, source_label(videos)) if videos else None
    elif (inside := _in_open_edit(svc, turn)) is not None:
        _say_at(svc, turn, *inside)
        return
    else:
        got = pick_footage(svc, turn)
    if got is None:
        return
    streams = _read(svc, got.videos)
    unread = [v for v in got.videos if not v.skimmed]
    if not streams:
        _offer_to_read(svc, turn, got, unread)
        return
    if turn.args.get("back") is None:
        svc.store.update_thread(turn.thread.id, footage=got.paths, touch=False)
        svc.state(turn.thread.id, source=got.label)
    _answer(svc, turn, got, streams, len(unread))


def _read(svc: ChatService, videos: list[Video]) -> list[Stream]:
    return [Stream(v, svc.facts.stream(v), svc.facts.day(v.path)) for v in videos if v.skimmed]


def _agreed(turn: Turn) -> dict[str, Any]:
    """Which footage they said yes to, so the question isn't asked again once it's been read."""
    return {k: turn.args[k] for k in ("use", "back") if k in turn.args}


def _needs_twitch(turn: Turn, streams: list[Stream]) -> bool:
    """Markers were asked for with a link, and that page hasn't been read for this recording."""
    if not turn.twitch or len(streams) != 1 or turn.args.get("asked_twitch"):
        return False
    v = streams[0].view
    page: dict[str, Any] = v.read_json("twitch.json") if v.has("twitch.json") else {}
    return "offset_s" not in page or str(page.get("vod_id")) not in turn.twitch  # without one: times as Twitch has them


def _offer_to_read(svc: ChatService, turn: Turn, got: Footage, unread: list[Video]) -> None:
    """It's never started on its own (spec §6), unless the answer to this question was yes."""
    if turn.args.get("read"):
        for i, v in enumerate(unread):
            last = i == len(unread) - 1
            say = {"source": got.label if len(unread) == 1 else v.name, "then": turn.message.id if last else None,
                   "then_args": _agreed(turn), "quiet": True}  # fmt: skip
            params = {"vod": v.path, **({"twitch_vod": turn.twitch} if turn.twitch and len(unread) == 1 else {})}
            svc.start(turn.thread.id, f"I'll read {got.label} first." if i == 0 else "", "index.submit",
                      params, say)  # fmt: skip
        return
    hours, _n = hours_to_read(svc, unread, light=False)
    svc.ask(turn, answer.not_read_yet(got.label, hours, len(unread)), [
        {"label": "Read it" if len(unread) == 1 else "Read them", "intent": "ask_stream",
         "args": {**_agreed(turn), "read": True}, "yes": True},
        {"label": "Not now", "intent": "discard", "yes": False},
    ])  # fmt: skip


def _answer(svc: ChatService, turn: Turn, got: Footage, streams: list[Stream], unread: int) -> None:  # noqa: PLR0911
    t = norm(turn.text)
    several = len(streams) > 1
    missing = answer.some_not_read(unread) if unread else ""

    def say(text: str) -> None:
        svc.say(turn.thread.id, " ".join(x for x in (text, missing) if x))

    if _LENGTH.search(t):
        say(answer.how_long([(s.day if several else "", s.view.duration) for s in streams]))
        return
    if (at := moment(turn.text)) is not None:
        _say_at(svc, turn, streams[0], at, None)
        return
    if m := _COUNT.search(t):
        rest = re.sub(
            r"\b(?:last night|yesterday|today|on stream|in (?:the|this|that) \w+)\b|[?\".!]", "", m.group("q")
        )
        said = quoted(t) or rest.strip(" '")
        n = sum(len(search_transcript(s.view, said, limit=10_000)) for s in streams)
        say(answer.times_said(said, n))
        return
    if _MARKERS.search(t):
        if _needs_twitch(turn, streams):
            after = {"source": got.label, "then": turn.message.id, "then_args": {**_agreed(turn), "asked_twitch": True},
                   "quiet": True}  # fmt: skip
            svc.start(turn.thread.id, answer.GETTING_MARKERS, "index.submit",
                      {"vod": streams[0].video.path, "twitch_vod": turn.twitch}, after)  # fmt: skip
            return
        marks = [Line(s, x["start"], min(x["end"], x["start"] + 60), x["start"], title=x["title"])
                 for s in streams for x in seg.from_markers(s.view)][:LINES]  # fmt: skip
        if marks:
            _list(svc, turn, "Here are your markers:", marks, several, missing)
        else:
            say(answer.NO_MARKERS)
        return
    if _GAMES.search(t):
        rows = [(s, a) for s in streams for a in seg.detected(s.view)]
        lines = [Line(s, a["start"], a["end"], a["start"], title=a["title"], why=f"{answer.span(a['end'] - a['start'])}.")
                 for s, a in rows][:LINES]  # fmt: skip
        if lines:
            _list(
                svc,
                turn,
                f"Here's what you were doing {answer.during(got.label)}:",
                lines,
                several,
                missing,
                offer=False,
            )
        else:
            say(answer.CANT_TELL)
        return
    words = topic(turn.text)
    spans = {id(s): part_of_stream(turn.text, s) for s in streams}
    kind = next((k for k, rx in _SOUNDS if re.search(rf"\b(?:{rx})\b", t)), None)
    if kind is None and words:
        if lines := found(streams, " ".join(words), spans):
            _list(svc, turn, answer.comes_up(len(lines)), lines, several, missing)
        else:
            _nothing(svc, turn, got, " ".join(words), missing)
        return
    best = bool(_BEST.search(t))
    lines = stood_out(streams, kind, spans, by_time=not best, limit=BEST if best or kind else LINES)
    if not lines:
        say(answer.nothing_stood_out(kind))
        return
    where = next((x[2] for x in spans.values() if x), "") or answer.during(got.label)
    _list(svc, turn, answer.stood_out(len(lines), where, kind), lines, several, missing)


def _list(
    svc: ChatService, turn: Turn, lead: str, lines: list[Line], several: bool, tail: str = "", *, offer: bool = True
) -> None:
    text = f"{lead}\n\n" + "\n".join(x.said(several) for x in lines)
    ends = [tail] if tail else []
    if offer:
        ends.append("Want a short of it?" if len(lines) == 1 else "Want a short of one of them?")
    svc.say(turn.thread.id, "\n\n".join([text, *([" ".join(ends)] if ends else [])]))
    listed = [x.to_json() for x in lines]
    svc.state(turn.thread.id, listed=listed, offered=offer, ask=None, clips=None)


def _nothing(svc: ChatService, turn: Turn, got: Footage, words: str, missing: str) -> None:
    text = answer.not_in(words, got.label)
    older = len(svc.facts.recordings(FURTHER)) > len(got.videos)
    if missing or not older or turn.args.get("back") is not None or turn.footage:
        svc.say(turn.thread.id, " ".join(x for x in (text, missing) if x))
        return
    svc.ask(turn, f"{text} Want me to look further back?", [
        {"label": "Look further back", "intent": "ask_stream", "args": {"back": FURTHER}, "yes": True},
        {"label": "Leave it", "intent": "discard", "yes": False},
    ])  # fmt: skip


def found(streams: list[Stream], words: str, spans: dict[int, tuple[float, float, str] | None]) -> list[Line]:
    """Where it comes up, with the words that were said there."""
    try:
        hits = seg.find_many([s.view for s in streams], words, limit=QUOTES * 3, strict=True)
    except (FileNotFoundError, ValueError):
        return []
    out: list[Line] = []
    for h in hits:
        s = streams[int(h["view"])]
        at, quote = said_there(s.view, float(h["hit"]), words)
        span = spans.get(id(s))
        if span and not span[0] <= at <= span[1]:
            continue
        title = "" if quote else f"It's on screen around here, during “{h['title']}”."
        out.append(Line(s, max(0.0, at - 10), min(s.view.duration, at + 40), at, title=title, quote=quote))
    return out[:QUOTES]


def said_there(view: IndexView, hit: float, words: str) -> tuple[float, str]:
    """(when it's said, the words around it). No words: it was only on screen."""
    i = seg.where_said(view, hit, words)
    return (view.words[i].start, quote(view, i)) if i is not None else (hit, "")


def quote(view: IndexView, i: int, before: int = 7, after: int = 11) -> str:
    """A few words either side of word `i`, not running over a long pause."""
    w = view.words
    a, b = i, i
    while a > 0 and i - a < before and w[a].start - w[a - 1].end < 1.5:
        a -= 1
    while b < len(w) - 1 and b - i < after and w[b + 1].start - w[b].end < 1.5:
        b += 1
    text = " ".join(x.text.strip() for x in w[a : b + 1])
    return answer.shorten(text, 120)


def stood_out(
    streams: list[Stream],
    kind: str | None,
    spans: dict[int, tuple[float, float, str] | None],
    *,
    by_time: bool,
    limit: int,
) -> list[Line]:
    """The moments that stand out, one per part of the stream. `kind`: only for that reason ("laugh")."""
    rows: list[tuple[float, Line]] = []
    for s in streams:
        parts: list[dict[str, Any]] = []
        if s.view.has("context/segments.json"):
            parts = s.view.read_json("context/segments.json").get("segments", [])
        starts = [float(p["start"]) for p in parts]
        used: set[int] = set()
        cands = find_candidates(s.view, k=30)
        usual = {x: sum(c.signals.get(x, 0.0) for c in cands) / len(cands) for x in (cands[0].signals if cands else ())}
        titles = _titles(s.view)
        if kind:
            cands = sorted((c for c in cands if c.signals.get(kind)), key=lambda c: -c.signals[kind])
        else:
            cands = [c for c in cands if c.score > 0]  # above the stream's own average
        span = spans.get(id(s))
        for c in cands:
            if span and not span[0] <= c.start < span[1]:
                continue
            here = bisect.bisect_right(starts, (c.start + c.end) / 2) - 1
            if here in used and len(parts) > limit:
                continue
            used.add(here)
            own = next((t for a, b, t in titles if min(b, c.end) - max(a, c.start) > (c.end - c.start) / 2), "")
            title = own or (str(parts[here]["title"]) if here >= 0 else "")
            why = answer.why_there(c.signals, usual, kind)
            rows.append((c.signals[kind] if kind else c.score, Line(s, c.start, c.end, c.start, title=title, why=why)))
    rows.sort(key=lambda r: -r[0])
    lines = [x for _, x in rows[:limit]]
    order = [id(s) for s in streams]
    return sorted(lines, key=lambda x: (-order.index(id(x.stream)), x.start)) if by_time else lines


def _titles(view: IndexView) -> list[tuple[float, float, str]]:
    """What the moments found before were called: closer to what happened than the title of the whole part."""
    if not view.has("clips/detect.json"):
        return []
    return [(c["start"], c["end"], str(c["title"])) for c in view.read_json("clips/detect.json")["clips"]]


# ------------------------------------------------------------------ one moment


_GOING_ON = re.compile(  # what the stream knows about a moment, and the edit doesn't
    r"\bwhat(?:'s| is| was|s)? (?:happen\w*|going on|(?:did|do|was|were|am|is|are) (?:i|he|she|they|we|chat|being) ?(?:say|saying|said|talk\w*|do|doing)?|said)\b"
)


def tell_whats_there(svc: ChatService, turn: Turn) -> bool:
    """ "What happens at 0:17" about the open edit: what's said there in the stream. False: it asks something else."""
    if not _GOING_ON.search(norm(turn.text)) or (inside := _in_open_edit(svc, turn)) is None:
        return False
    _say_at(svc, turn, *inside)
    return True


def _in_open_edit(svc: ChatService, turn: Turn) -> tuple[Stream, float, float] | None:
    """ "what happens at 0:17" with an edit open is about the edit: (the stream it's from, when there, 0:17)."""
    from .refer import when

    at = moment(turn.text)
    cur = turn.thread.current
    if (
        at is None
        or not cur
        or turn.footage
        or when(turn.text, svc.now())
        or re.search(r"\b(?:vod|stream)\b", norm(without_quoted(turn.text)))
    ):
        return None
    source = svc.facts.source_of(cur, at)
    if source is None:
        return None
    try:
        streams = _read(svc, [svc.facts.video(source[0])])
    except OSError:
        return None
    return (streams[0], source[1], at) if streams else None


def _say_at(svc: ChatService, turn: Turn, s: Stream, at: float, shown: float | None) -> None:
    """What's said at a time. `shown`: the time they asked about, when that's in an edit."""
    if at >= s.view.duration:
        svc.say(turn.thread.id, answer.after_the_end(at, s.view.duration))
        return
    heard = s.view.words_between(at - 2, at + AROUND_S) if s.view.has("transcript.json") else []
    text = answer.shorten(" ".join(w.text.strip() for w in heard), 160)
    here = next((p for p in seg.detected(s.view) if p["start"] <= at < p["end"]), None)
    svc.say(
        turn.thread.id, answer.at_that_time(at if shown is None else shown, text, str(here["title"]) if here else "")
    )


def after_reading(svc: ChatService, t: Thread, m: Message, part: Part) -> bool:
    """The stream a question had to wait for has been read: answer it. True when that was the reason to read."""
    del m
    if then := part["say"].get("then"):
        svc.answer_as(t.id, str(then), Route("ask_stream", "answer", True, dict(part["say"].get("then_args") or {})))
        return True
    return bool(part["say"].get("quiet"))
