"""One message → which parts of the edit it's about, and what to change in each (docs/CHAT_UI_SPEC.md §5).

"bigger captions from 0:04 to 0:19, and no zoom at 0:08" is two parts. A time said first covers what follows it
("at 0:08 no zoom and quieter music"); a time said last covers only what it was said with ("bigger captions, and no
zoom at 0:08"). What a clause means is the change grammar's business (`polish.grammar`), not this file's.
"""

# ruff: noqa: E501  (one pattern per line reads better than wrapped ones)
from __future__ import annotations

import re
from dataclasses import dataclass

from polish.grammar import _target as noun_of  # pyright: ignore[reportPrivateUsage]
from polish.grammar import parse

from .refer import CLOCK, EDGE_S, NUM, clock_s, norm, number
from .wording import named, plainly, without_reason

Span = tuple[float, float]
AROUND_S = 1.0  # "at 0:08" is the second before it and the second after (§5)

_T = rf"(?:{CLOCK}|\d+ ?s(?:ec\w*)?\b)"
_COUNT = rf"(?:{NUM}|couple(?: of)?|few)"
_ON = r"(?:at|in|from|on|for|near|during|over|through|to|of|around|under)"
_START = r"(?:start|beginning|intro|opening|opener)"
_END = r"(?:end(?:ing)?|outro)"
# the longer readings first: "from 0:04 to 0:19" must not be read as "0:04"
_TIMES: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (kind, re.compile(rx))
    for kind, rx in (
        ("range", rf"\bbetween ({_T}) and ({_T})"),
        ("range", rf"\b(?:from |for )?({_T}) ?(?:-|–|to|until|till|through) ?({_T})"),
        ("after", rf"\b(?:after|from|past|since|starting (?:at|from)) ({_T})(?: (?:on(?:wards?)?|to the end))?"),
        ("before", rf"\b(?:before|until|till|up to|up until) ({_T})"),
        ("first", rf"\b(?:{_ON} )?(?:the |my )?(?:very )?(?:first|opening) ({_COUNT} )?sec(?:ond)?s?\b"),
        ("last", rf"\b(?:{_ON} )?(?:the |my )?(?:very )?(?:last|final|closing) ({_COUNT} )?sec(?:ond)?s?\b"),
        ("half1", rf"\b(?:{_ON} )?the first half\b"),
        ("half2", rf"\b(?:{_ON} )?the (?:second|last|other) half\b"),
        ("at", rf"\b(?:(?:right |just )?(?:at|around|near|about|on|by) (?:the )?)?({CLOCK})(?: mark)?\b"),
        ("at", r"\b(?:at|around|near) (?:the )?(\d+) ?s(?:ec\w*)?\b(?: mark)?"),
        ("start", rf"\b(?:right )?(?:{_ON} )(?:the )?(?:very )?{_START}\b(?: of the (?:clip|video|edit|short))?"),
        ("start", r"(?:^|(?<=[,.;] ))(?:the )?(?:start of the \w+|intro|opening|opener)\b"),
        ("end", rf"\b(?:right )?(?:{_ON} )(?:the )?(?:very )?{_END}\b(?: of the (?:clip|video|edit|short))?"),
        ("end", r"(?:^|(?<=[,.;] ))(?:the )?(?:end of the \w+|outro)\b"),
        (
            "start",
            r"\b(?:the |an? )?(?:intro|openin|opening|opener)\b(?= (?:captions?|words|letters|zoom|music|text|sounds?))",
        ),
        (
            "end",
            r"\b(?:the |an? )?(?:outro|closing|ending|end|final)\b(?= (?:captions?|words|letters|zoom|music|text|be\b))",
        ),
    )
)
_BREAK = re.compile(
    r"(\s*(?:[.!?;,:\n()]+(?=\s|$|⟦)|(?<=\s)[(/]|\s[-–—/]+\s)\s*(?:(?:and then|and also|and|then|also|but|plus|oh and|or)\b\s*)*"
    r"|\s+(?:and then|and also|and|then|also|but|plus|&)\s+)"
)
_ALL = re.compile(
    r"\b(?:(?:for|across|over|through|in|on)? ?the (?:whole|entire) (?:thing|video|edit|short|clip|time)|everywhere|"
    r"throughout|(?:all|the whole) (?:the )?way thr(?:ough|u)|across the short|overall)\b"
)
_ASIDE = re.compile(
    r"^(?:(?:ok(?:ay)?|so|hey|yo|bro|dude|ooh+|please|pls|plz|thanks|thank you|ty|lol|lmao|btw|oh|um+|also|and|then|now|just|actually|"
    r"can (?:we|you)|could (?:we|you)|can|could|i want|i need)\b ?)+|(?: (?:please|pls|plz|thanks|ty|lol|lmao|rn|too|either|that'?d be \w+|if you can))+$"
)
# Why, not what: "it feels like a jump scare", "so you hear the last line".
_REMARK = re.compile(
    r"^(?:it'?s?|that'?s?|this|these|those|because|cuz|cause|so|since|when|where|watched|looks?|feels?|for some reason)\b"
)
_ABOUT_THEM = re.compile(
    r"^(?:i|i'?m|we|he|she|they|chat|my duo|people|ppl)\b(?!.*\b(?:can|could|pls|please) (?:you|we)\b)"
)


_BW = re.compile(r"\bblack ?(?:and|&|n) ?white\b|\bb ?(?:&|and) ?w\b")
_THERE = re.compile(r"\b(?:there|that (?:part|bit|section)|the same (?:part|bit|spot|place))$")
_IT = re.compile(r"\b(?:it|them|em|that|those|this|these)\b")
_VERB = {"remove": "remove", "mute": "mute", "add": "add", "quieter": "quieter", "louder": "louder", "more": "more",
         "less": "less", "bigger": "bigger", "smaller": "smaller"}  # fmt: skip


@dataclass(frozen=True)
class Ask:
    text: str  # in the change grammar's words
    said: str  # in the user's
    span: Span | None  # seconds of the edit; None: all of it
    point: bool = False  # one time was named ("at 0:08"), not a part: it means what's there


@dataclass
class _Clause:
    text: str
    span: Span | None = None
    leads: bool = False  # the time came before the words
    joined: bool = False  # by "and" to what came before, not a new sentence
    everywhere: bool = False


def _time(x: str) -> float:
    return clock_s(x) if ":" in x else float(re.sub(r"\D", "", x))


def _span(kind: str, m: re.Match[str], end: float) -> Span | None:
    got = [g for g in m.groups() if g]
    if kind == "range":
        a, b = sorted((_time(got[0]), _time(got[1])))
    elif kind == "after":
        a, b = _time(got[0]), end
    elif kind == "before":
        a, b = 0.0, _time(got[0])
    elif kind in ("first", "last"):
        n = float(number((got[0] if got else "one").strip().replace(" of", "")))
        a, b = (0.0, n) if kind == "first" else (end - n, end)
    elif kind == "half1":
        a, b = 0.0, end / 2
    elif kind == "half2":
        a, b = end / 2, end
    elif kind == "at":
        at = _time(got[0])
        a, b = at - AROUND_S, at + AROUND_S
    elif kind == "start":
        a, b = 0.0, EDGE_S
    else:
        a, b = end - EDGE_S, end
    a, b = max(0.0, a), min(end, b)
    return (a, b) if b > a else None


def past_end(text: str, end: float) -> float | None:
    """A time in the message that the edit doesn't have ("at 2:10" of a 40-second edit)."""
    times = [clock_s(x) for x in re.findall(rf"\b{CLOCK}\b", norm(text))]
    return next((t for t in times if t > end + 0.5), None)


def _mask(t: str, end: float, points: set[Span]) -> tuple[str, list[Span]]:
    """The times taken out, each left as ⟦n⟧, so splitting on "and" can't cut "between 0:04 and 0:19"."""
    spans: list[Span] = []

    def keep(kind: str, m: re.Match[str]) -> str:
        s = _span(kind, m, end)
        if s is None:
            return m.group(0)
        spans.append(s)
        if kind == "at":
            points.add(s)
        return f" ⟦{len(spans) - 1}⟧ "

    for kind, rx in _TIMES:
        t = rx.sub(lambda m, kind=kind: keep(kind, m), t)
    return t, spans


def _clauses(t: str, spans: list[Span]) -> list[_Clause]:
    out: list[_Clause] = []
    pieces = _BREAK.split(t)
    for raw, sep in zip(pieces[::2], ["", *pieces[1::2]], strict=True):
        joined = bool(re.search(r"\band\b|&", sep)) and not re.search(r"[.!?;:\n]", sep)
        c = _ASIDE.sub("", re.sub(r"[^\w\s'’\"&%#+×⟦⟧.-]", " ", raw)).strip(" ,.")
        c = re.sub(r"\s+", " ", c).strip()
        everywhere = bool(_ALL.search(c))
        marks = list(re.finditer(r"⟦(\d+)⟧", c))
        if not marks:
            c = re.sub(r"\s+", " ", _ALL.sub("", c)).strip()
            if c:
                out.append(_Clause(c, None, False, joined, everywhere))
            continue
        # words before the first time belong to it, and so do the words after it, up to the next time
        lead = c[: marks[0].start()].strip()
        for i, m in enumerate(marks):
            stop = marks[i + 1].start() if i + 1 < len(marks) else len(c)
            tail = c[m.end() : stop].strip()
            before = lead if i == 0 else ""
            out.append(_Clause(_ASIDE.sub("", f"{before} {tail}").strip(), spans[int(m.group(1))], not before, joined))
    return out


def _reads(text: str) -> bool:
    return parse(text) is not None


def _modifier(text: str) -> bool:
    """Only how, not what: "yellow", "a bit bigger"."""
    got = parse(text) if named(text) is None and len(text.split()) <= 4 else None
    return got is not None and got[0].target in ("any", "captions")


def _said_already(before: str, now: str) -> bool:
    """The same thing to the same thing: doing it twice would do twice as much."""
    was, more = parse(before), parse(now)
    done = {(i.action, i.target) for i in was or []}
    same = {a for a, _ in done}
    return bool(more) and all(
        ((i.action, i.target) in done or i.target == "any" and i.action in same) and not i.word for i in more or []
    )


def split(text: str, duration: float) -> list[Ask]:
    """The asks in the order they were said."""
    points: set[Span] = set()
    t, spans = _mask(_BW.sub("bw", norm(text)), duration, points)
    carried: Span | None = None
    ahead: list[Span] = []  # times said before any words: "at 0:08 and 0:14, no zoom"
    placed: list[_Clause] = []
    before: _Clause | None = None
    for c in _clauses(t, spans):
        if not c.text and c.span is not None:
            if c.joined and before is not None and before.span is not None and not before.leads and not ahead:
                placed.append(before := _Clause(before.text, c.span))  # "no zoom at 0:08 and 0:14"
            else:
                ahead.append(c.span)
            continue
        if c.span is None and before is not None and _THERE.search(c.text):
            c.span = before.span
        elif c.everywhere:
            carried = None
        elif c.span is None:
            c.span = ahead[-1] if ahead else carried
            carried = c.span
        else:
            carried = c.span if c.leads else None
            last = placed[-1] if placed else None
            if not c.leads and last and last.span is None and not last.everywhere and _modifier(c.text):
                last.span = c.span  # "captions bigger and yellow at 0:08": both
        placed += [_Clause(c.text, s) for s in ahead if s != c.span]
        ahead = []
        if c.text:
            placed.append(c)
            before = c
    out: list[Ask] = []
    noun: str | None = None
    for c in placed:
        words = plainly(c.text)
        mine = noun_of(words) or named(c.text)
        short = without_reason(c.text)
        points_back = bool(_IT.search(short))
        if len(short.split()) <= (9 if points_back else 5):
            last = parse(out[-1].text) if out else None
            own = parse(words)
            vague = own is None or own[0].target == "any" or own[0].action == "color"
            if mine is None and noun and vague and _reads(f"{noun} {short}"):
                words = f"{noun} {short}"
            elif mine and last and not _reads(words) and (verb := _VERB.get(last[-1].action)):
                words = f"{verb} {short}"  # "delete the music and that end sound"
        if len(placed) > 1 and (
            _REMARK.match(c.text) and not _reads(words) or _ABOUT_THEM.match(c.text) and not _reads(c.text)
        ):
            continue  # why, not what
        if out and _said_already(out[-1].text, words):
            if out[-1].span == c.span:
                continue  # "the captions are huge, shrink them": one ask
            if out[-1].span is None and points_back:
                out.pop()  # "the song is too loud, turn it down at the end": only at the end
        if out and out[-1].span == c.span and _reads(out[-1].text) and _reads(words):
            out[-1] = Ask(f"{out[-1].text}, {words}", f"{out[-1].said}, {c.text}", c.span, c.span in points)
        else:  # words the grammar can't read stand alone, so they don't spoil the ones it can
            out.append(Ask(words, c.text, c.span, c.span in points))
        noun = mine or noun
    return out
