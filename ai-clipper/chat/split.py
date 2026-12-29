"""One message → which parts of the edit it's about, and what to change in each (docs/CHAT_UI_SPEC.md §5).

"bigger captions from 0:04 to 0:19, and no zoom at 0:08" is two parts. A time said first covers what follows it
("at 0:08 no zoom and quieter music"); a time said last covers only what it was said with ("bigger captions, and no
zoom at 0:08"). What a clause means is the change grammar's business (`polish.grammar`), not this file's.
"""

# ruff: noqa: E501  (one pattern per line reads better than wrapped ones)
from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass

from polish.grammar import COLORS, parse
from polish.grammar import _target as noun_of  # pyright: ignore[reportPrivateUsage]

from . import guess
from .refer import CLOCK, EDGE_S, clock_s, norm, number
from .refer import NUM as _SMALL_NUM
from .wording import named, plainly, without_reason

Span = tuple[float, float]
AROUND_S = 1.0  # "at 0:08" is the second before it and the second after (§5)

# How sure `guess` must be. Measured on phrases it had not learned (eval/results/chat_changes.md).
SURE = 0.35  # to plan what the rules could not read: right 3 times in 4 there, and more often above it
OVERRULE = (
    0.5  # to plan something else than what the rules read: right 51 to 95% of the time there, and the rules at most 33%
)
CHATTER = 0.5  # to pass over words as not asking for anything
MAYBE = 0.08  # to be offered as a button
OFFERS = 3

# "from fifteen to twenty five seconds": dictated times are often in words
NUM = (r"(?:twenty|thirty|forty|fifty)(?:[- ](?:one|two|three|four|five|six|seven|eight|nine))?|sixty|eleven|twelve|"
       rf"thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|{_SMALL_NUM}")  # fmt: skip
_SEC = r"s(?:ec\w*)?\b"
_T = rf"(?:{CLOCK}|(?:{NUM}) ?{_SEC})"
_COUNT = rf"(?:{NUM}|couple(?: of)?|few)"
_ON = r"(?:at|in|from|on|for|near|during|over|through|to|of|around|under)"
_START = r"(?:start|beginning|intro|opening|opener)"
_END = r"(?:end(?:ing)?|outro)"
# the longer readings first: "from 0:04 to 0:19" must not be read as "0:04"
_TIMES: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (kind, re.compile(rx))
    for kind, rx in (
        (
            "range",
            rf"\b(?:from|between|at|in|during) ({NUM}) ?(?:-|–|to|and|until|till|through) ?((?:{NUM}) ?{_SEC})(?! long)",
        ),
        ("range", rf"\bbetween ({_T}) and ({_T})"),
        ("range", rf"\b(?:from |for )?({_T}) ?(?:-|–|to|until|till|through) ?({_T})"),
        ("after", rf"\b(?:after|from|past|since|starting (?:at|from)) ({_T})(?: (?:on(?:wards?)?|to the end))?"),
        ("before", rf"\b(?:before|until|till|up to|up until) ({_T})"),
        ("first", rf"\b(?:{_ON} )?(?:the |my )?(?:very )?(?:first|opening) ({_COUNT} )?sec(?:ond)?s?\b"),
        ("last", rf"\b(?:{_ON} )?(?:the |my )?(?:very )?(?:last|final|closing) ({_COUNT} )?sec(?:ond)?s?\b"),
        ("half1", rf"\b(?:{_ON} )?the first half\b"),
        ("half2", rf"\b(?:{_ON} )?the (?:second|last|other) half\b"),
        ("at", rf"\b(?:(?:right |just )?(?:at|around|near|about|on|by) (?:the )?)?({CLOCK})(?: mark)?\b"),
        ("at", rf"\b(?:at|around|near) (?:the )?({NUM}) ?{_SEC}(?: mark)?"),
        ("at", rf"\b(?:about )?({NUM}) ?{_SEC} in(?:to (?:it|the \w+))?\b(?! the)"),
        ("start", rf"\b(?:right )?(?:{_ON} )(?:the )?(?:very )?{_START}\b(?: of the (?:clip|video|edit|short))?"),
        ("start", r"(?:^|(?<=[,.;] ))(?:the )?(?:start of the \w+|intro|opening|opener|start(?=:))\b"),
        ("end", rf"\b(?:right )?(?:{_ON} )(?:the )?(?:very )?{_END}\b(?: of the (?:clip|video|edit|short))?"),
        ("end", r"(?:^|(?<=[,.;] ))(?:the )?(?:end of the \w+|outro|end(?=:))\b"),
        (
            "start",
            r"\b(?:the |an? )?(?:intro|openin|opening|opener)\b(?= (?:captions?|subtitles?|subs|words|letters|zoom|music|text|sounds?))",
        ),
        (
            "end",
            r"\b(?:the |an? )?(?:outro|closing|ending|end|final)\b(?= (?:captions?|subtitles?|subs|words|letters|zoom|music|text|be\b))",
        ),
    )
)
_BREAK = re.compile(
    r"(\s*(?:[.!?;,:\n()]+(?=\s|$|⟦)|(?<=\s)[(/]|\s[-–—/]+\s)\s*(?:(?:and then|and also|and|then|also|but|plus|oh and|or)\b\s*)*"
    r"|\s+(?:and then|and also|and|then|also|but|plus|&)\s+)"
)
_ALL = re.compile(
    r"\b(?:(?:for|across|over|through|in|on)? ?the (?:whole|entire) (?:thing|video|edit|short|clip|time)|everywhere|"
    r"throughout|(?:all|the whole) (?:the )?way thr(?:ough|u)|across the short|overall|entirely|altogether|for good)\b"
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


# Told to do something, even if it's not clear what: that's never passed over without a word.
_TOLD = re.compile(
    r"^(?:make|add|give|put|get|do|don'?t|use|turn|cut|take|let|have|keep|move|change|fix|try|need|want|more|less|no|"
    r"can|could|should|swap|show|bring|drop|throw|stick|remove|lose|extend|shorten|trim|redo|boost|mute|lower|raise|"
    r"crank|pull|kill|start|end|stop|push|speed|slow|delay|soften|shrink|ease|hold|leave)\b"
)
# "cut the clip", "no zoom", "bigger captions": an ask and the thing, and nothing around them. That means what it says.
_PLAIN = re.compile(
    r"^(?:please |pls |just )*(?:cut|remove|delete|mute|add|no|get rid of|take out|drop|kill|lose|swap|replace|redo|"
    r"bigger|smaller|louder|quieter|more|less|higher|lower|shorter|longer|smoother|earlier|later|make|turn|move)(?: out)?"
    r"(?: (?:the|this|that|these|those|my|all|a|an|any|some|of|it))*(?: [a-z-]+)?"
    r"(?: (?:bigger|smaller|louder|quieter|higher|lower|shorter|longer|smoother|up|down|out|off|earlier|later))?"
    r"(?: a (?:bit|little|lot))?$"
)
# Not to do something: doing nothing is what's asked.
_HANDS_OFF = re.compile(
    r"^(?:(?:pls |please |but |just )*(?:don'?t|do not|never) (?:touch|change|mess with|alter|edit|do anything (?:to|with))\b"
    r"|(?:pls |please |but |just )*(?:leave|keep) .*\b(?:alone|as (?:is|it is|they are|it was)|(?:how|the way) (?:it|they) (?:is|are|was|were)|"
    r"the same|unchanged|untouched)\b)"
)
# It's good as it is: "my mic is good", "the zooms are great", "love the music drop".
_LIKED = re.compile(
    r"^(?:(?:the|my|your|that|those|these|this|all|both|\w+'s) )?(?:[\w'-]+ ){1,4}?(?:is|are|'s|was|were|sounds?|looks?|feels?) "
    r"(?:(?:all|already|really|so|super|pretty|just|totally|actually) )*(?:fine|good|great|perfect|ok|okay|clean|nice|sick|fire|"
    r"awesome|amazing|solid)(?: (?:there|here|now|already|as (?:is|it is)|tho|though|btw|to me))*$"
    r"|^(?:i |we )?(?:really |still |absolutely )?(?:love|like|dig|loved|liked)(?:ing)? (?:the|that|those|how|your|this|these)\b(?!.*\bbut\b)"
)
# Whatever else it says: "love the music drop".
_LOVED = re.compile(
    r"^(?:i |we )?(?:really |still |absolutely )?(?:love|loved|loving) (?:the|that|those|how|your|this|these)\b(?!.*\bbut\b)"
)
# A time that none of the patterns above could place. Without it the change would be made to the whole edit.
_LOST = re.compile(
    rf"\b{CLOCK}\b|\b(?:at|after|before|from|between|until|till|past|around|near) (?:the |about )?"
    r"(?:\d+ ?(?:s|secs?|seconds?|mins?|minutes?)|[a-z]+(?:[- ][a-z]+)? (?:secs?|seconds?|mins?|minutes?))\b"
)
_BW = re.compile(r"\bblack ?(?:and|&|n) ?white\b|\bb ?(?:&|and) ?w\b")
_THERE = re.compile(r"\b(?:there|that (?:part|bit|section)|the same (?:part|bit|spot|place))$")
_RIGHT_THERE = re.compile(r"\b(?:right|just) there\b")
_FACT = re.compile(
    r"^(?:that |it |this )?(?:is|was|'s) (?:where|when|the (?:first|second|last|moment|part|bit|one)|how)\b"
)
_COLORING = re.compile(r"\b(?:saturation|colou?rs?|vivid|gr[ae]y ?scale|bw)\b")
# What the rules take for something else, said in one way only.
_SO = (
    (re.compile(r"\bdrop (the |my |those )?(captions?|subtitles?|subs|words|text|lettering) (lower|down)\b"), r"move \1\2 lower"),
    (re.compile(r"\b(?:zero|no) (music|song|voice|mic) volume\b"), r"mute the \1"),
    (re.compile(r"^(?:the )?(zoom|sound|sfx)s? (?:start|come|kick|play|hit|land)s?(?: in)?(?: (?:a|just|the) (?:\w+ )?(?:bit|little|touch|hair|beat))? (?:sooner|earlier)$"), r"\1 earlier"),
    (re.compile(r"^(?:the )?(zoom|sound|sfx)s? (?:start|come|kick|play|hit|land)s?(?: in)?(?: (?:a|just|the) (?:\w+ )?(?:bit|little|touch|hair|beat))? later$"), r"\1 later"),
)  # fmt: skip
_IT = re.compile(r"\b(?:it|them|em|that|those|this|these)\b")
_VERB = {"remove": "remove", "mute": "mute", "add": "add", "quieter": "quieter", "louder": "louder", "more": "more",
         "less": "less", "bigger": "bigger", "smaller": "smaller"}  # fmt: skip


@dataclass(frozen=True)
class Ask:
    text: str  # in the change grammar's words
    said: str  # in the user's
    span: Span | None  # seconds of the edit; None: all of it
    point: bool = False  # one time was named ("at 0:08"), not a part: it means what's there
    maybe: tuple[str, ...] = ()  # it can't be read: what it may mean, likeliest first


@dataclass
class _Clause:
    text: str
    span: Span | None = None
    leads: bool = False  # the time came before the words
    joined: bool = False  # by "and" to what came before, not a new sentence
    everywhere: bool = False


def _time(x: str) -> float:
    return clock_s(x) if ":" in x else float(number(re.sub(rf" ?{_SEC}$", "", x).strip()))


def _span(kind: str, m: re.Match[str], end: float) -> Span | None:
    got = [g for g in m.groups() if g]
    if kind == "range":
        a, b = sorted((_time(got[0]), _time(got[1])))
        if a == b:
            a, b = a - AROUND_S, b + AROUND_S
    elif kind == "after":
        a, b = _time(got[0]), end
    elif kind == "before":
        a, b = 0.0, max(1.0, _time(got[0]))
    elif kind in ("first", "last"):
        n = max(1.0, float(number((got[0] if got else "one").strip().replace(" of", ""))))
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
    """A time in the message that the edit doesn't have ("at 2:10" or "at 50 seconds" of a 40-second edit)."""
    times = [clock_s(x) for x in re.findall(rf"\b{CLOCK}\b", norm(text))]
    beyond: list[float] = []
    _mask(norm(text), end, set(), beyond)
    return next((t for t in times if t > end + 0.5), beyond[0] if beyond else None)


def _mask(t: str, end: float, points: set[Span], beyond: list[float] | None = None) -> tuple[str, list[Span]]:
    """The times taken out, each left as ⟦n⟧, so splitting on "and" can't cut "between 0:04 and 0:19"."""
    spans: list[Span] = []

    def keep(kind: str, m: re.Match[str]) -> str:
        s = _span(kind, m, end)
        if s is None:  # it's past the end of the edit
            if beyond is not None:
                beyond.append(min(_time(g) for g in m.groups() if g))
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


# These are always about one end of the edit, said or not.
_EDGES = {"extend_start footage": "start", "extend_end footage": "end"}
_GOES_ON = re.compile(
    r"^(?:(?:then|also|just) )*(?:have|make|let|turn|put|move|get|bring|keep|delay|start|end|give|push|cut|take|drop|show)\b.*\b(?:it|them)\b"
)


def _goes_on(text: str) -> bool:
    """More about what was just named: "and turn it down"."""
    return bool(_GOES_ON.match(text)) and named(re.sub(r"\b(?:it|them)\b", " ", text)) is None


_LOOK = {
    "size": r"(?:a (?:bit|little|lot|touch) )?(?:bigger|larger|smaller|tinier)",
    "color": rf"(?:{'|'.join(COLORS)})",
    "case": r"(?:in )?(?:all[- ]?caps|uppercase|lower ?case|caps)",
    "place": r"(?:a (?:bit|little|lot|touch) )?(?:higher|lower)(?: (?:up|down))?",
}
_CAPTIONS = r"(?:captions?|captoins|subtitles?|subs|words|text)"
_LOOKS = re.compile(rf"^(?:(?:{'|'.join(_LOOK.values())}|{_CAPTIONS}|the|my|and) ?)+$")


def _looks(c: _Clause) -> list[_Clause]:
    """ "bigger yellow captions higher up": each of the things it says about how they look, on its own."""
    if not re.search(rf"\b{_CAPTIONS}\b", c.text) or not _LOOKS.match(c.text):
        return [c]
    found = sorted((m.start(), m.group(0)) for rx in _LOOK.values() if (m := re.search(rf"\b{rx}\b", c.text)))
    if len(found) < 2:
        return [c]
    return [_Clause(f"captions {w}", c.span, c.leads, c.joined, c.everywhere) for _, w in found]


def _so(text: str) -> str:
    for rx, said in _SO:
        text = rx.sub(said, text)
    return text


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


def _likely(clause: str, words: str, about: str | None) -> tuple[str, tuple[str, ...]] | None:
    """(the change in the grammar's words, what else it may mean), by what the phrases it learned from make of it.
    None: it isn't asking for a change."""
    rules = guess.label_of(words)
    if rules is None and _reads(words):  # more than one thing: the rules know better
        return words, ()
    context = about if named(clause) is None and _IT.search(clause) else None
    got = guess.guesses(clause, context)
    best = got[0]
    if rules is not None:
        plain = _PLAIN.match(clause) and guess.label_of(clause)
        if plain or best.label in (rules, guess.NOTHING) or best.p < OVERRULE:
            return words, ()
        return guess.words_for(best.label, clause) or words, ()
    if best.label == guess.NOTHING and best.p >= CHATTER and not _TOLD.match(clause):
        return None
    if best.label != guess.NOTHING and best.p >= SURE and (says := guess.words_for(best.label, clause)):
        return says, ()
    offers = [guess.words_for(g.label, clause) for g in got[: OFFERS + 2] if g.p >= MAYBE]
    return words, tuple(x for x in offers if x)[:OFFERS]


def own_words(said: str) -> str | None:
    """How a clause is remembered once the user has said what it means. None: it only makes sense where it was said
    ("make it pop")."""
    t = without_reason(norm(said))
    return None if _IT.search(t) and named(t) is None else t


def says_when(text: str, duration: float) -> bool:
    """A time in the edit is named."""
    return bool(_mask(norm(text), duration, set())[1])


def split(text: str, duration: float, known: Mapping[str, str] | None = None) -> list[Ask]:
    """The asks in the order they were said. `known`: the user's own words for a change, by `own_words`."""
    points: set[Span] = set()
    text = re.sub(r"(?<![\d:]):([0-5]\d)\b", r"0:\1", text)  # "at :32"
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
        if c.span is None and before is not None and (_THERE.search(c.text) or _RIGHT_THERE.search(c.text)):
            c.span = before.span
        elif c.everywhere:
            carried = None
        elif c.span is None and c.joined and before is not None and not carried and not ahead and _goes_on(c.text):
            c.span = before.span  # "delay the chime at 0:24 and turn it down": both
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
    head: str | None = None  # "zoom: start sooner, tighter, hold longer"
    placed = [one for c in placed for one in _looks(c)]
    for n, c in enumerate(placed):
        if len(c.text.split()) == 1 and noun_of(c.text) and not _reads(c.text) and n + 1 < len(placed):
            head = noun = c.text
            continue
        if _LOST.search(c.text):
            out.append(Ask("", c.text, c.span))
            continue
        if len(placed) > 1 and _FACT.match(c.text):
            continue  # "0:16 is where I open the chest"
        c.text = _so(c.text)
        words = plainly(c.text)
        mine = noun_of(words) or named(c.text)
        short = without_reason(c.text)
        if head and named(c.text) is None:
            short = words = _so(f"{head} {short}")
            mine = head
        elif mine:
            head = None
        same_verb = False
        points_back = bool(_IT.search(short))
        if len(short.split()) <= (9 if points_back else 5):
            last = parse(out[-1].text) if out else None
            own = parse(words)
            vague = own is None or own[0].target == "any" or own[0].action == "color"
            if mine is None and noun and vague and not _COLORING.search(short) and _reads(f"{noun} {short}"):
                words = _so(f"{noun} {short}")
            elif (
                mine and last and not _TOLD.match(short) and not _reads(words) and (verb := _VERB.get(last[-1].action))
            ):
                words = f"{verb} {short}"  # "delete the music and that end sound"
                same_verb = _reads(words)
        if len(placed) > 1 and (
            _REMARK.match(c.text) and not _reads(words) or _ABOUT_THEM.match(c.text) and not _reads(c.text)
        ):
            continue  # why, not what
        if _LOVED.match(c.text) or _LIKED.match(c.text) and not _reads(c.text):
            noun = mine or noun  # "the captions are good but make them bigger"
            continue
        if _HANDS_OFF.match(c.text):
            if len(placed) == 1:
                out.append(Ask("", c.text, c.span))
            continue
        theirs = (known or {}).get(own_words(c.text) or "")
        likely = (theirs, ()) if theirs else (words, ()) if same_verb else _likely(short, words, noun)
        if likely is None and len(placed) > 1:
            continue
        words, maybe = likely or (words, ())
        if c.span is None and (at := _EDGES.get(guess.label_of(words) or "")):
            c.span = (0.0, min(EDGE_S, duration)) if at == "start" else (max(0.0, duration - EDGE_S), duration)
        mine = noun_of(words) or mine
        if out and _said_already(out[-1].text, words):
            if out[-1].span == c.span:
                continue  # "the captions are huge, shrink them": one ask
            if out[-1].span is None and points_back:
                out.pop()  # "the song is too loud, turn it down at the end": only at the end
        if out and out[-1].span == c.span and _reads(out[-1].text) and _reads(words):
            out[-1] = Ask(f"{out[-1].text}, {words}", f"{out[-1].said}, {c.text}", c.span, c.span in points)
        else:  # words the grammar can't read stand alone, so they don't spoil the ones it can
            out.append(Ask(words, c.text, c.span, c.span in points, maybe))
        noun = mine or noun
    return [one for a in out for one in _apart(a)]


def _apart(a: Ask) -> list[Ask]:
    """One ask for each thing, if they mean the same on their own: then each can be answered, replaced or left out
    without the others."""
    words, said = a.text.split(", "), a.said.split(", ")
    if len(words) < 2 or parse(a.text) != [i for w in words for i in parse(w) or []]:
        return [a]
    return [Ask(w, s, a.span, a.point) for w, s in zip(words, said if len(said) == len(words) else words, strict=True)]
