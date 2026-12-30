"""Where in the video an essential edit is (`polish.essentials`): stretches of time to cut, from the words said in it.

What's quoted, or said word for word, is found by the words. What a part is *about* is for a language model when there is
one (`Finder`); the words themselves are the fallback. Cuts run from the start of a line to the start of the next, so what
follows comes in without a hole, and a whole line goes rather than half of one.
"""

# ruff: noqa: E501  (word lists and patterns)
from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Protocol

from .essentials import AIR_S, EDGE_S, JOIN_S, Edge, Essential, Finder, Line, Span

BREATH_S = 0.45  # a pause this long starts a new line
LINE_WORDS = 16  # and so does the end of a sentence, or this many words
MOSTLY = 0.6  # of the words looked for, how much a line (or two next to each other) must say
LEFT_S = 1.0  # an edit is never cut down to less than this


class Heard(Protocol):
    @property
    def text(self) -> str: ...
    @property
    def start(self) -> float: ...
    @property
    def end(self) -> float: ...


@dataclass(frozen=True)
class Said:
    text: str
    start: float
    end: float


@dataclass
class Places:
    cuts: list[Span] = field(default_factory=lambda: list[Span]())
    heard: str = ""  # the words that go (or stay, for "keep"), to show what was found
    missing: str = ""  # what couldn't be found


_UM = re.compile(r"^(?:u+m+|u+h+m*|e+r+m*|e+h+m*|h+m+|m+h*m+|a+h+m+)$")
_SWEAR = re.compile(
    r"^(?:(?:mother|bull|horse|dumb|jack|bad|bat|ass|god)?-?(?:fuck|shit|bitch|cunt|asshole|bastard|damn|dick(?:head)?|piss|crap|"
    r"prick|twat|wank)\w*|goddamn\w*|ass|asses|hell|wtf|stfu)$"
)


def _bare(w: str) -> str:
    return re.sub(r"[^a-z0-9']", "", w.lower().replace("’", "'")).strip("'")


def lines(words: Sequence[Heard]) -> list[Line]:
    out: list[Line] = []
    now: list[Heard] = []
    for i, w in enumerate(words):
        now.append(w)
        nxt = words[i + 1] if i + 1 < len(words) else None
        ends = re.search(r"[.!?][\"']?$", w.text.strip()) and len(now) >= 3
        if nxt is None or nxt.start - w.end >= BREATH_S or ends or len(now) >= LINE_WORDS:
            out.append(Line(now[0].start, now[-1].end, " ".join(x.text.strip() for x in now)))
            now = []
    return out


def places(e: Essential, words: Sequence[Heard], duration: float, find: Finder | None = None) -> Places:  # noqa: PLR0911
    """The cuts that make this happen. Silence isn't here: the planner cuts pauses itself."""
    ws = sorted(words, key=lambda w: w.start)
    if e.kind == "fillers":
        got = _each(ws, lambda i: _filler(ws, i, e.said), duration)
        return got if got.cuts else Places(missing="any filler words")
    if e.kind == "swearing":
        got = _each(ws, lambda i: 1 if _SWEAR.match(_bare(ws[i].text)) else 0, duration)
        return got if got.cuts else Places(missing="any swearing")
    if e.kind == "word":
        got = _each(ws, lambda i: _said_at(ws, i, e.about), duration)
        return got if got.cuts else Places(missing=f"“{e.about}”")
    if e.edge is not None:
        span, missing = _edge(e.edge, ws, duration, find)
        if span is None:
            return Places(missing=missing)
        if e.kind == "keep":
            return Places(_outside([span], duration), _heard(ws, span))
        return Places([span], _heard(ws, span))
    spans = _about(e.about, ws, find, e.whole)
    if not spans and (several := re.split(r"\s+and (?:the |that )?(?:one )?", e.about)) and len(several) > 1:
        each = [_about(x, ws, find) for x in several]  # "the chili crisp line and the raid greeting"
        spans = joined([s for x in each for s in x], 0.0) if all(each) else []
    if not spans:
        return Places(missing=_named(e.about))
    heard = " … ".join(_heard(ws, s) for s in spans)
    if e.kind == "keep":
        return Places(_outside([(max(0.0, a - AIR_S), min(duration, b + 0.3)) for a, b in spans], duration), heard)
    return Places([_to_next(s, ws, duration) for s in spans], heard)


# ------------------------------------------------------------------ word by word


def _filler(ws: Sequence[Heard], i: int, said: str) -> int:
    """How many words of a filler start here. "Like" and "you know" only where they're set apart: "I like it" isn't one."""
    w = _bare(ws[i].text)
    if _UM.match(w):
        return 1
    apart = i > 0 and (ws[i - 1].text.strip().endswith(",") or ws[i].start - ws[i - 1].end > 0.25)
    if w == "like" and (apart or i == 0) and (ws[i].text.strip().endswith(",") or "like" in said and apart):
        return 1
    if w == "you" and _said_at(ws, i, "you know") == 2 and ws[i + 1].text.strip().endswith(","):
        return 2
    return 0


def _letters(text: str) -> str:
    return "".join(_bare(x) for x in text.split()).replace("'", "")


def _said_at(ws: Sequence[Heard], i: int, phrase: str) -> int:
    """How many words from here on say the phrase, 0 when they don't. Letter by letter, because what the transcript has as
    "anti -tank" or "cant" is "anti-tank" and "can't" to whoever asks. It starts and ends at whole words."""
    want, so_far = _letters(phrase), ""
    if not want or not _letters(ws[i].text):
        return 0
    for n, w in enumerate(ws[i:], 1):
        so_far += _letters(w.text)
        if len(so_far) >= len(want) or not want.startswith(so_far):
            return n if so_far == want else 0
    return 0


def _each(ws: Sequence[Heard], size: Callable[[int], int], duration: float) -> Places:
    cuts: list[Span] = []
    heard: list[str] = []
    i = 0
    while i < len(ws):
        n = size(i)
        if not n:
            i += 1
            continue
        before = ws[i - 1].end if i else 0.0
        after = ws[i + n].start if i + n < len(ws) else duration
        a = max(before, min(ws[i].start, before + AIR_S))
        b = min(after, max(ws[i + n - 1].end, after - AIR_S))
        if b - a > 0.04:
            cuts.append((a, b))
            heard.append(" ".join(_bare(w.text) for w in ws[i : i + n]))
        i += n
    return Places(joined(cuts, 0.02), ", ".join(dict.fromkeys(heard)))


# ------------------------------------------------------------------ an end


def _edge(edge: Edge, ws: Sequence[Heard], duration: float, find: Finder | None) -> tuple[Span | None, str]:
    s = edge.seconds
    if edge.side == "range" and s is not None and edge.until is not None:
        a, b = s, min(duration, edge.until)
        return ((a, b), "") if b > a else (None, "that time")
    if edge.side == "first":
        lead = ws[0].start - AIR_S if ws else 0.0
        return (0.0, min(duration, s if s is not None else lead if lead > 0.6 else EDGE_S)), ""
    if edge.side == "last":
        tail = duration - ws[-1].end - AIR_S if ws else 0.0
        return (max(0.0, duration - (s if s is not None else tail if tail > 0.6 else EDGE_S)), duration), ""
    if s is not None:
        if s >= duration:
            return None, "that time"
        return ((0.0, s) if edge.side == "before" else (s, duration)), ""
    spoken = re.match(r"^(?:i|he|she|they|we|anyone|people|it|the talking)?(?:'?m| am| is| are)? ?(?:even |first |actually |finally )*"
                      r"(?:starts?|started|begins?|stops?|stopped|finish(?:es|ed)?|done)? ?(?:to )?(?:talk\w*|speak\w*|say\w* (?:anything|something))$", edge.phrase)  # fmt: skip
    if spoken and ws:
        if edge.side == "before":
            return ((0.0, max(0.0, ws[0].start - AIR_S)), "") if ws[0].start > AIR_S else (None, "anything before that")
        return (
            ((min(duration, ws[-1].end + AIR_S), duration), "")
            if duration - ws[-1].end > 0.3
            else (None, "anything after that")
        )
    found = _about(edge.phrase, ws, find, edge.whole)
    if not found:
        return None, _named(edge.phrase)
    exact = _exact(edge.phrase, ws)
    if edge.side == "before":
        a, b = exact[0] if exact else found[0]
        a = next((x.start for x in lines(ws) if x.start <= a < x.end + 0.01), a) if not exact else a
        at = _after(b, ws, duration) if edge.through else max(0.0, a - AIR_S)
        return ((0.0, at), "") if at > 0.05 else (None, "anything before that")
    a, b = exact[-1] if exact else found[-1]
    after = next((w.start for w in ws if w.start >= b - 0.01), duration)
    at = max(0.0, a - AIR_S) if edge.through else min(duration, b + 0.25, max(b, after))  # not into the next word
    return ((at, duration), "") if duration - at > 0.05 else (None, "anything after that")


def _named(about: str) -> str:
    return f"“{about.strip(chr(34))}”" if about.startswith('"') else about


def _after(t: float, ws: Sequence[Heard], duration: float) -> float:
    return next((max(t, w.start - AIR_S) for w in ws if w.start >= t - 0.01), duration)


# ------------------------------------------------------------------ what a part is about

_SMALL = frozenset(
    "a an the and or but of to in on at for with from by about it its it's that this these those is are was were be been am i me my we us our you "
    "your he him his she her they them their do does did have has had just so very really where when what who how there here then than as if not no "
    "get got go going went say says said saying talk talking talked talks start starts starting stop chat part bit whole".split()
)


def _stem(w: str) -> str:
    for end in ("ings", "ing", "ies", "ied", "ed", "es", "s", "'s"):
        if w.endswith(end) and len(w) - len(end) >= 3 and not w.endswith("ss"):
            w = w[: -len(end)]
            return w[:-1] if len(w) > 3 and w[-1] == w[-2] else w
    return w.rstrip("ey") if len(w) > 4 else w


def _same(a: str, b: str) -> bool:
    if a == b:
        return True
    x, y = _stem(a), _stem(b)
    return x == y or min(len(x), len(y)) >= 4 and (x.startswith(y) or y.startswith(x))


def _exact(phrase: str, ws: Sequence[Heard]) -> list[Span]:
    """Where it's said: to the letter, or else, when it's quoted, with other endings ("I scream" for "I screamed")."""
    quoted, phrase = phrase.startswith('"'), phrase.strip('"')
    if hits := [(ws[i].start, ws[i + n - 1].end) for i in range(len(ws)) if (n := _said_at(ws, i, phrase))]:
        return hits
    if not quoted:
        return []
    want = [x for x in (_bare(p) for p in phrase.split()) if x]
    return [
        (ws[i].start, ws[i + len(want) - 1].end)
        for i in range(len(ws) - len(want) + 1)
        if want and all(_same(x, _bare(w.text)) for x, w in zip(want, ws[i:], strict=False))
    ]


def _about(about: str, ws: Sequence[Heard], find: Finder | None, whole: str = "") -> list[Span]:
    rows = lines(ws)
    if not rows or not about:
        return []
    phrase = about.strip('"')
    if about.startswith('"'):  # words that were said. Never something like them: "game over" isn't "game"
        hits = _exact(about, ws)
        return joined([(r.start, r.end) for r in rows if any(a < r.end and b > r.start for a, b in hits)], 0.0)
    if find is not None and (got := find(rows, whole or phrase)) is not None:
        return joined([(rows[a].start, rows[b].end) for a, b in _one_part(got, whole or phrase)], 0.0)
    return by_words(phrase, rows)


_SEVERAL = re.compile(
    r"\b(?:and|both|every|each|all|any|parts|bits|times|moments|lines|whenever|everything|stuff|things)\b"
)


def _one_part(runs: Sequence[tuple[int, int]], asked: str) -> list[tuple[int, int]]:
    """ "The part about the storm" is one part: a line missed in the middle of it goes too, and a stray line far from it
    doesn't. "The storm and the raid" can be two."""
    out: list[tuple[int, int]] = []
    for a, b in sorted(runs):
        if out and a - out[-1][1] <= 2:
            out[-1] = (out[-1][0], max(b, out[-1][1]))
        else:
            out.append((a, b))
    if len(out) < 2 or _SEVERAL.search(asked):
        return sorted(runs) if _SEVERAL.search(asked) else out
    return [max(out, key=lambda r: r[1] - r[0])]


def by_words(phrase: str, rows: Sequence[Line]) -> list[Span]:
    """Without a model: the lines that say most of the words looked for, and what's between two of them."""
    phrase = re.sub(r" (?:at|near|in|from) the (?:very )?(?:start|beginning|end|middle|top)$", "", phrase)
    want = [x for x in dict.fromkeys(_bare(p) for p in re.split(r"[\s-]+", phrase)) if x and x not in _SMALL]
    if not want:
        return []

    def says(r: Line) -> set[str]:
        there = [_bare(x) for x in re.split(r"[\s-]+", r.text)]
        return {w for w in want if any(_same(w, x) for x in there)}

    held = [says(r) for r in rows]
    none: set[str] = set()
    enough = max(1, round(MOSTLY * len(want)))
    near = [h | (held[i - 1] if i else none) | (held[i + 1] if i + 1 < len(held) else none) for i, h in enumerate(held)]
    hits = [i for i, h in enumerate(held) if h and len(near[i]) >= enough]
    if not hits:
        return []
    out: list[Span] = []
    first = prev = hits[0]
    for i in [*hits[1:], len(rows) + 9]:
        if i - prev > 3:
            out.append((rows[first].start, rows[prev].end))
            first = i
        prev = i
    return out


# ------------------------------------------------------------------ spans


def _to_next(s: Span, ws: Sequence[Heard], duration: float) -> Span:
    return max(0.0, s[0] - AIR_S), _after(s[1], ws, duration)


def joined(spans: Sequence[Span], gap: float = JOIN_S) -> list[Span]:
    out: list[Span] = []
    for a, b in sorted(spans):
        if out and a - out[-1][1] <= gap:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def _outside(keep: Sequence[Span], duration: float) -> list[Span]:
    out: list[Span] = []
    at = 0.0
    for a, b in joined(keep, 0.0):
        if a - at > 0.05:
            out.append((at, a))
        at = b
    if duration - at > 0.05:
        out.append((at, duration))
    return out


def leaves_enough(cuts: Sequence[Span], duration: float) -> bool:
    return duration - sum(b - a for a, b in joined(cuts, 0.0)) >= LEFT_S


def _heard(ws: Sequence[Heard], s: Span) -> str:
    return " ".join(w.text.strip() for w in ws if s[0] - 0.01 <= w.start < s[1])


# ------------------------------------------------------------------ a whole message


@dataclass(frozen=True)
class Cut:
    """One stretch to take out. Cuts of the same `group` are one change to the user."""

    start: float
    end: float
    group: int
    said: str


@dataclass
class Located:
    """What a message's essential edits come to in one video, in seconds of it."""

    cuts: list[Cut] = field(default_factory=lambda: list[Cut]())
    labels: list[tuple[str, str]] = field(default_factory=lambda: list[tuple[str, str]]())  # (what, detail) per group
    silence: list[Span] = field(default_factory=lambda: list[Span]())  # where pauses go
    silence_said: str = ""
    missing: list[tuple[str, str]] = field(default_factory=lambda: list[tuple[str, str]]())  # (said, what's not there)
    stay: list[Span] = field(default_factory=lambda: list[Span]())  # what was asked to stay
    too_much: bool = False  # it would take out everything, so nothing is cut


_COUNTED = {"fillers": ("filler word", "filler words"), "swearing": ("swear word", "swear words")}


def _quote(heard: str) -> str:
    ws = heard.split()
    return f"“{heard}”" if len(ws) <= 7 else f"“{' '.join(ws[:4])} … {' '.join(ws[-2:])}”"


def _clock(s: float) -> str:
    return f"{int(s) // 60}:{int(s) % 60:02d}"


def _label(e: Essential, p: Places) -> tuple[str, str]:
    n = len(p.cuts)
    if e.kind in _COUNTED:
        return f"Cut {n} {_COUNTED[e.kind][n != 1]}", p.heard
    if e.kind == "word":
        return f"Cut “{e.about}”" + (f", {n} times" if n > 1 else ""), ""
    if e.kind == "keep":
        return "Keep only one part", _quote(p.heard) if p.heard else ""
    seconds = round(sum(b - a for a, b in p.cuts), 1) or 0.1
    at = ", ".join(f"{_clock(a)}–{_clock(b)}" for a, b in p.cuts)
    return f"Cut {seconds:g} second{'' if seconds == 1 else 's'}", f"{at} · {_quote(p.heard)}" if p.heard else at


def locate(
    asks: Sequence[Essential],
    kept: Sequence[Essential],
    words: Sequence[Heard],
    duration: float,
    find: Finder | None = None,
    within: Sequence[Span] = (),
) -> Located:
    """Where each of the asks is. `kept`: parts that stay whatever else goes. `within`: only look in these parts."""
    out = Located()
    stay: list[Span] = []
    for e in kept:
        p = places(e, words, duration, find)
        if p.missing:
            continue
        stay += _outside(p.cuts, duration)
    out.stay = joined(stay, 0.0)
    free = _outside(stay, duration) if stay else [(0.0, duration)]
    if within:
        free = _overlap(free, joined(within, 0.0))
    for e in asks:
        if e.kind == "add":
            continue
        if e.kind == "silence":
            out.silence, out.silence_said = free, e.said
            continue
        p = places(e, words, duration, find)
        # an earlier ask has taken it already: "cut the intro and the part where I say hello"
        gone = [(c.start, c.end) for c in out.cuts]
        left = [s for s in _overlap(_overlap(p.cuts, free), _outside(gone, duration)) if s[1] - s[0] > 0.04]
        if p.missing or not left and not gone:
            out.missing.append((e.said, p.missing or _named(e.about) or e.said))
            continue
        if not left:
            continue
        out.cuts += [Cut(a, b, len(out.labels), e.said) for a, b in left]
        out.labels.append(_label(e, Places(left, p.heard)))
    if out.cuts and not leaves_enough([(c.start, c.end) for c in out.cuts], duration):
        return Located(
            silence=out.silence, silence_said=out.silence_said, missing=out.missing, stay=out.stay, too_much=True
        )
    return out


def _overlap(a: Sequence[Span], b: Sequence[Span]) -> list[Span]:
    return sorted((max(x[0], y[0]), min(x[1], y[1])) for x in a for y in b if min(x[1], y[1]) > max(x[0], y[0]))
