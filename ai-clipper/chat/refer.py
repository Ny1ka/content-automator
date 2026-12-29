"""What a message points at: "the second one", "last night", "at 0:08", "in my funny style". No AI.

Everything here is a pure function of the words and what's on hand (a list, a set of recordings, the
edit's length), so a wrong guess is a failing test, not a mystery.
"""

# ruff: noqa: E501  (one pattern per line reads better than wrapped ones)
from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

EDGE_S = 3.0  # "the start" and "the end" of an edit (docs/CHAT_UI_SPEC.md §5)
DAY_STARTS = 6  # a stream at 2 am belongs to the evening before
EVENING = 17

_UNITS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "a couple": 2, "a few": 3, "couple": 2, "few": 3,
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17,
    "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
}  # fmt: skip
_ORD = {
    "first": 1, "1st": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3, "fourth": 4, "4th": 4, "fifth": 5, "5th": 5,
    "sixth": 6, "6th": 6, "seventh": 7, "7th": 7, "eighth": 8, "8th": 8,
}  # fmt: skip
_ORD_RX = "|".join(_ORD)
NUM = r"\d+|one|two|three|four|five|six|seven|eight|nine|ten"


def norm(text: str) -> str:
    """Lower case, plain quotes, single spaces. Punctuation stays: "0:08" and "?" matter."""
    t = text.lower().replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"').replace("–", "-")
    return re.sub(r"\s+", " ", t).strip()


def one_slip(a: str, b: str) -> bool:
    """One letter missing, extra or wrong, or two swapped."""
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        d = [i for i in range(len(a)) if a[i] != b[i]]
        return len(d) == 1 or (len(d) == 2 and d[1] == d[0] + 1 and a[d[0]] == b[d[1]] and a[d[1]] == b[d[0]])
    s, long = sorted((a, b), key=len)
    return any(long[:i] + long[i + 1 :] == s for i in range(len(long)))


def number(word: str) -> int:
    if m := re.fullmatch(r"(twenty|thirty|forty|fifty)[- ](\w+)", word):
        return _UNITS[m.group(1)] + _UNITS[m.group(2)]
    return _UNITS[word] if word in _UNITS else int(word)


# ------------------------------------------------------------------ one of a list


def picks(text: str, n: int) -> list[int] | None:
    """Which of `n` listed things the message names, from 0. None when it names none."""
    t = norm(text)
    if n <= 0:
        return None
    every = list(range(n))
    if m := re.search(rf"\b(?:the )?(first|top|last) ({NUM}|couple|few)\b(?! (?:sec|min|hour|day|stream|vod|s\b))", t):
        k = min(n, number(m.group(2)))
        return every[-k:] if m.group(1) == "last" else every[:k]
    if re.search(r"\b(all|every one|everything|the lot)\b", t) or (n == 2 and re.search(r"\bboth\b", t)):
        return every
    found: list[int] = []
    for m in re.finditer(
        rf"\b({_ORD_RX})\b(?! (?:(?:{NUM}) )?(?:sec|min)\w*)|(?:#|\bnumbers? |\bno\.? ?)(\d+|{NUM})\b", t
    ):
        found.append(_ORD[m.group(1)] if m.group(1) else number(m.group(2)))
    if found and (m := re.search(r"(?:#|\bnumbers? )\d+(?:\s*(?:,|and|&)\s*#?(\d+))+", t)):
        found += [int(x) for x in re.findall(r"\d+", m.group(0))]
    if not found:
        if m := re.fullmatch(r"#?(\d)(?:\s*(?:,|and|&|\+)\s*#?(\d))*(?: please| pls)?[.!]?", t):
            found = [int(x) for x in re.findall(r"\d", t)]
        elif re.search(r"\b(the )?last (one|clip|moment)\b", t):
            found = [n]
    out = sorted({k - 1 for k in found if 1 <= k <= n})
    return out or None


_VIDEO = r"one|short|edit|video|clip|tiktok|reel"
ONE_OF = rf"\b(?:the )?({_ORD_RX}|last) (?:{_VIDEO})\b|\b(?:{_VIDEO}|number|#) ?(\d)\b(?! ?(?:s|sec|min))"


def one_of(text: str, n: int) -> int | None:
    """Which of the `n` videos just made a message is about: "in the second one", "short 2", "the last video".
    "The second zoom" is about none of them."""
    if (m := re.search(ONE_OF, norm(text))) is None:
        return None
    i = int(m.group(2)) if m.group(2) else n if m.group(1) == "last" else _ORD[m.group(1)]
    return i - 1 if 1 <= i <= n else None


def match_option(text: str, labels: Sequence[str]) -> int | None:
    """The option a reply picks: by position, by its words ("the ranked match"), or yes / no for a pair."""
    t = norm(text)
    words = [_content(x) for x in labels]
    shared = {w for w in words[0] if all(w in x for x in words)} if len(words) > 1 else set[str]()
    said = _content(t)
    scores = [len(said & (w - shared)) for w in words]
    best = max(scores, default=0)
    if best > 0 and scores.count(best) == 1:
        return scores.index(best)
    at = picks(t, len(labels))
    if at and len(at) == 1:
        return at[0]
    if (y := yes_no(t)) is not None:
        for i, label in enumerate(labels):
            if (yes_no(label) is True) == y and yes_no(label) is not None:
                return i
    return None


_SMALL = frozenset(
    "the a an of to in on at it is was one that this my your i me you and or for with from use do please pls sorry sry "
    "mean meant said bad oh ok okay just lets let go".split()
)


def _content(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9':]+", norm(text)) if w not in _SMALL}


_YES = re.compile(
    r"^(y|ya|yes|yea|yeah|yep|yup|yessir|sure|ok|okay|k|kk|alright|aight|bet|please|pls|absolutely|definitely|perfect|"
    r"great|good|nice|cool|love it|go( for it| ahead)?|do it|do that|sounds good|looks good|lgtm|send it|ship it|"
    r"works for me|apply|correct|right|exactly|why not)\b"
)
_NO = re.compile(
    r"^(n|no|nah|nope|naw|not now|not really|no thanks|don'?t|never ?mind|nvm|i'?m good|all good|leave it|skip)\b"
)


def yes_no(text: str) -> bool | None:
    t = norm(text)
    if _NO.search(t):
        return False
    if _YES.search(t):
        return True
    return None


# ------------------------------------------------------------------ times


CLOCK = r"(?:\d{1,2}:)?\d{1,3}:[0-5]\d"
_AT = rf"(?:{CLOCK}|\d+ ?s(?:ec\w*)?)"
_FROM_TO = rf"\b(?:from |between )?({_AT}) ?(?:-|to|and|until|till) ?({_AT})\b"


def clock_s(text: str) -> float:
    s = 0
    for p in text.split(":"):
        s = s * 60 + int(p)
    return float(s)


def moment(text: str) -> float | None:
    """A point in a stream: "48:12", "the one at 48 minutes", "an hour and a half in", "1h20m"."""
    t = norm(text)
    if m := re.search(rf"\b({CLOCK})\b", t):
        return clock_s(m.group(1))
    if m := re.search(r"\b(\d+) ?h(?:ours?|rs?)?(?: and)? ?(\d+) ?m(?:in(?:ute)?s?)?\b", t):
        return int(m.group(1)) * 3600.0 + int(m.group(2)) * 60.0
    if m := re.search(rf"\b(an?|{NUM}) hours?( and a half)?(?: (?:and )?({NUM}) min\w*)?\b(?= in\b| mark\b|$)", t):
        h = 1 if m.group(1) in ("a", "an") else number(m.group(1))
        return h * 3600.0 + (1800.0 if m.group(2) else 0.0) + (number(m.group(3)) * 60.0 if m.group(3) else 0.0)
    if re.search(r"\bhalf an hour in\b", t):
        return 1800.0
    if m := re.search(rf"\b(?:at|around|the) (\d+|{NUM}) ?(?:min(?:ute)?s?)\b|\b(\d+) ?min(?:ute)?s? in\b", t):
        return number(m.group(1) or m.group(2)) * 60.0
    return None


def edit_span(text: str, duration: float) -> tuple[float, float] | None:
    """The part of an edit a clause is about: "from 0:04 to 0:19", "at 0:08", "the first three seconds",
    "the start", "the end". None: the whole edit."""
    t = norm(text)
    if m := re.search(_FROM_TO, t):
        a, b = (_edit_time(x) for x in m.groups())
        return _within(min(a, b), max(a, b), duration)
    if m := re.search(rf"\b(first|opening|last|final) ({NUM}|couple(?: of)?|few)? ?sec\w*", t):
        k = float(number((m.group(2) or "one").replace(" of", "")))
        return (
            _within(0, k, duration) if m.group(1) in ("first", "opening") else _within(duration - k, duration, duration)
        )
    if m := re.search(rf"\b({CLOCK})\b", t) or re.search(r"\bat (\d+) ?s(?:ec\w*)?\b", t):
        at = _edit_time(m.group(1))
        return _within(at - 1.0, at + 1.0, duration) if at < duration else None
    if re.search(r"\b(?:at|in|from|on|for) the (?:very )?(?:start|beginning|intro|opening)\b|\bintro\b", t):
        return _within(0, EDGE_S, duration)
    if re.search(r"\b(?:at|in|on|for|near) the (?:very )?end(?:ing)?\b|\boutro\b", t):
        return _within(duration - EDGE_S, duration, duration)
    return None


def _edit_time(x: str) -> float:
    return clock_s(x) if ":" in x else float(re.sub(r"\D", "", x))


def _within(a: float, b: float, duration: float) -> tuple[float, float] | None:
    a, b = max(0.0, a), min(duration, b)
    return (a, b) if b > a else None


def without_span(text: str) -> str:
    """The clause without its "at 0:08", so the change grammar reads the change alone."""
    t = norm(text)
    t = re.sub(
        _FROM_TO,
        " ",
        t,
    )
    t = re.sub(rf"\b(?:at|around|near)? ?{CLOCK}\b|\bat \d+ ?s(?:ec\w*)?\b", " ", t)
    t = re.sub(
        r"\b(?:at|in|from|on|for|near) the (?:very )?(?:start|beginning|intro|opening|end(?:ing)?|outro)\b", " ", t
    )
    t = re.sub(
        rf"\b(?:in |for |of )?the (?:first|opening|last|final) (?:{NUM}|couple(?: of)?|few)? ?sec\w*",
        " this part ",
        t,
    )
    return re.sub(r"\s+", " ", t).strip(" ,.")


# ------------------------------------------------------------------ which recording


@dataclass(frozen=True)
class Recording:
    path: str
    start: datetime
    end: datetime


_STAMP = re.compile(r"(20\d\d)[-_. ]?([01]\d)[-_. ]?([0-3]\d)(?:[ _T-]+([0-2]\d)[-_:.]([0-5]\d)(?:[-_:.]([0-5]\d))?)?")


def recording(path: str, modified: float, duration_s: float | None = None) -> Recording:
    """When a video was recorded: from its name (OBS writes "2026-12-20 21-04-11"), else its file date, which
    is when the recording ended."""
    length = timedelta(seconds=duration_s or 0.0)
    m = _STAMP.search(Path(path).stem)
    if m:
        try:
            y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
            if m.group(4):
                start = datetime(y, mo, d, int(m.group(4)), int(m.group(5)), int(m.group(6) or 0))
                return Recording(path, start, start + length)
            # a date with no time: the evening of that day, or the file's own time when that agrees
            end = datetime.fromtimestamp(modified)
            if stream_day(end - length) == datetime(y, mo, d).date():
                return Recording(path, end - length, end)
            start = datetime(y, mo, d, EVENING)
            return Recording(path, start, start + length)
        except ValueError:
            pass
    end = datetime.fromtimestamp(modified)
    return Recording(path, end - length, end)


def stream_day(t: datetime) -> date:
    return (t - timedelta(hours=DAY_STARTS)).date()


_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_MONTH = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
_MONTH_DAY = re.compile(
    rf"\b(?P<m1>{_MONTH}) (?P<d1>[0-3]?\d)(?:st|nd|rd|th)?\b|\b(?P<d2>[0-3]?\d)(?:st|nd|rd|th)? (?:of )?(?P<m2>{_MONTH})(?!\w)"
)
_DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_DAY_RX = r"\b(mon|tues?|wed(?:nes)?|thu(?:rs)?|fri|sat(?:ur)?|sun)(?:day)?(?:'?s)?\b"


@dataclass(frozen=True)
class When:
    """A time the message names, and the words it used, for the reply."""

    label: str
    day: date | None = None
    last: int = 0  # the last N recordings
    evening: bool = False


def when(text: str, now: datetime) -> When | None:
    t = norm(text)
    today = stream_day(now)
    if re.search(r"\blast night(?:'?s)?\b", t):
        # after midnight "last night" can still be this evening's stream; `choose` handles both
        return When("last night", today - timedelta(days=1), evening=True)
    if re.search(r"\byesterday(?:'?s)?\b", t):
        return When("yesterday", today - timedelta(days=1))
    if re.search(r"\b(today(?:'?s)?|tonight(?:'?s)?|this (?:morning|afternoon|evening)(?:'?s)?|earlier today)\b", t):
        return When("today", today)
    what = r"(?:streams?|vods?|videos?|recordings?|broadcasts?)"
    if m := re.search(
        rf"\b(?:my |the )?(?:last|past|latest|previous|recent) ({NUM}|couple(?: of)?|few) (?:of )?(?:my )?{what}\b",
        t,
    ):
        k = number(m.group(1).replace(" of", ""))
        return When(f"your last {k} streams", last=k)
    if re.search(rf"\b(?:last|latest|newest|most recent|previous) {what}\b", t):
        return When("your last stream", last=1)
    if m := re.search(_DAY_RX, t):
        i = next(k for k, d in enumerate(_DAYS) if d.startswith(m.group(1)[:3]))
        back = (today.weekday() - i) % 7 or 7
        return When(_DAYS[i].capitalize(), today - timedelta(days=back))
    try:
        if m := _MONTH_DAY.search(t):  # "dec 18": the latest one that isn't in the future
            mo = _MONTHS.index((m.group("m1") or m.group("m2"))[:3]) + 1
            d = date(today.year, mo, int(m.group("d1") or m.group("d2")))
            d = d if d <= today else d.replace(year=today.year - 1)
            return When(f"{_MONTHS[mo - 1].capitalize()} {d.day}", d)
        if m := _STAMP.search(t):
            return When(m.group(0), date(int(m.group(1)), int(m.group(2)), int(m.group(3))))
    except ValueError:  # "feb 31"
        return None
    return None


def choose(recs: Sequence[Recording], w: When) -> list[Recording]:
    """The recordings a date means, newest first."""
    newest = sorted(recs, key=lambda r: r.start, reverse=True)
    if w.last:
        return newest[: w.last]
    out = [r for r in newest if stream_day(r.start) == w.day]
    if w.evening:
        late = [
            r for r in out if r.start.hour >= EVENING - 2 or r.start.hour < DAY_STARTS or r.end.date() > r.start.date()
        ]
        return late or out
    return out


# ------------------------------------------------------------------ a saved style


def named_style(text: str, styles: Sequence[tuple[str, str]]) -> str | None:
    """The saved style a message names: "in my funny style", "use Square short". `styles`: (slug, name)."""
    t = norm(text)
    asked = re.search(r"\b(?:in|with|using|use) (?:my |the )?(.{2,40}?) (?:style|look|preset)\b", t)
    if asked and re.fullmatch(r"(usual|default|normal|regular|same|this|that|own)", asked.group(1).strip()):
        return None
    exact = [s for s, name in styles if re.search(rf"\b{re.escape(norm(name))} (?:style|look|preset)\b", t)
             or re.search(rf"\b(?:in|with|using|use) (?:my |the )?{re.escape(norm(name))}\b", t)]  # fmt: skip
    if exact:
        return exact[0]
    if not asked:
        return None
    said = _content(asked.group(1))
    best = [(len(said & _content(name)), s) for s, name in styles]
    top = max(best, default=(0, ""))
    return top[1] if top[0] and [b for b, _ in best].count(top[0]) == 1 else None


# ------------------------------------------------------------------ what's left for the edit

_WHEN_WORDS = (
    r"(?:last night|yesterday|today|tonight|this (?:morning|afternoon|evening)|earlier today)(?:'?s)?|"
    r"(?:mon|tues|wednes|thurs|fri|satur|sun)day(?:'?s)?|20\d\d[-_.]\d\d[-_.]\d\d|"
    rf"{_MONTH} [0-3]?\d(?:st|nd|rd|th)?|[0-3]?\d(?:st|nd|rd|th)? (?:of )?{_MONTH}(?!\w)"
)
_FOOTAGE_WORDS = [
    # "from my last 3 streams", "of last night's stream", "from tuesday"
    rf"\b(?:from|of|in|on|out of|for|at)? ?(?:my |the )?(?:last|past|latest|previous|recent|newest|most recent) "
    rf"(?:(?:{NUM}|couple(?: of)?|few) )?(?:of )?(?:my )?(?:streams?|vods?|recordings?|broadcasts?)\b",
    rf"\b(?:from|of|in|on|out of|for|at)? ?(?:my |the )?(?:{_WHEN_WORDS})(?: (?:streams?|vods?|recordings?|broadcasts?|night))?\b",
    r"\b(?:from|of|in|out of) (?:this|that|the|my|these|those) (?:streams?|vods?|videos?|recordings?|footage|files?)\b",
]
_STYLE_NAMING = r"\b(?:in|with|using|use) (?:my |the |a )?(?:[\w'-]+ ){0,4}(?:style|preset|look)\b"
_LEAD = re.compile(
    r"^(?:(?:hey|hi|yo|ok|okay|so|um|and|also|now|please|pls|no+|nah|wait|actually|sorry|i mean(?:t)?|instead)[ ,]+)+"
)


def for_edit(text: str) -> str:
    """The request without the words that only pick the footage or a saved style ("from last night", "in my
    Funny short style"), so they aren't searched for as the part to edit."""
    t = _LEAD.sub("", norm(text))
    for rx in (*_FOOTAGE_WORDS, _STYLE_NAMING):
        t = re.sub(rx, " ", t)
    t = re.sub(r"\b(?:instead|please|pls|thanks|thank you|thx)\b", " ", t)
    t = re.sub(r"\s+([,.;!?])", r"\1", re.sub(r"\s+", " ", t))
    return t.strip(" ,;")
