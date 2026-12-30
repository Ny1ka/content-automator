"""The edits people ask for most, read from everyday words: cut something out, remove the silence, trim an end, keep only
one part, filler words, captions or music on. The same for new footage and for an edit that's open.

This only reads. `places` finds where in the video each of them is, from the words that are said in it. "The part where
I talk about food" may not say "food" anywhere, so what's looked for can also be handed to a language model (`Finder`);
without one, the words themselves are searched.

Everything that isn't one of these is left in `Reading.rest`, for the readers that know the rest (`polish.grammar`,
`chat.split`, `engine.edit.understand`).
"""

# ruff: noqa: E501  (one pattern per line reads better than wrapped ones)
from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from typing import Literal

Kind = Literal["cut", "keep", "silence", "fillers", "swearing", "word", "add"]
Span = tuple[float, float]

EDGE_S = 3.0  # "trim the start", with nothing said about how much
JOIN_S = 1.2  # two cuts closer than this leave a scrap between them
AIR_S = 0.12  # left around a word that's cut out, so its neighbours aren't clipped


@dataclass(frozen=True)
class Edge:
    """Where a cut starts or stops: "the first 5 seconds", "before I say hello"."""

    side: Literal["first", "last", "before", "after", "range"]
    seconds: float | None = None
    until: float | None = None  # for a range
    phrase: str = ""
    through: bool = False  # what's said at that point goes too
    whole: str = ""


@dataclass(frozen=True)
class Essential:
    kind: Kind
    said: str
    about: str = ""  # what the part is about, or the word to take out; for "add": captions, music
    edge: Edge | None = None
    whole: str = ""  # the same in the user's own words: a language model gets more out of those


@dataclass
class Reading:
    asks: list[Essential] = field(default_factory=lambda: list[Essential]())
    rest: str = ""  # what isn't an essential edit, in the order it was said
    kept: list[Essential] = field(default_factory=lambda: list[Essential]())  # "don't cut the part where I scream"


@dataclass(frozen=True)
class Line:
    """A stretch of speech between two breaths."""

    start: float
    end: float
    text: str


Finder = Callable[
    [Sequence[Line], str], "list[tuple[int, int]] | None"
]  # (the lines, what's looked for) -> (first, last) lines about it. None: can't say


# ------------------------------------------------------------------ words

_OUT = (
    r"(?:cut(?:ting)?(?: out| off| away)?|take(?: out| off| away)?|get rid of|lose|trim(?: out| off| down)?|remove|delete|erase|skip(?: over| past)?|"
    r"chop(?: out| off)?|drop(?! in\b)|ditch|leave out|edit out|snip(?: out| off)?|scrap|kill|nuke|axe|yeet|bin|strip(?: out)?|clip (?:out|off)|pull out|rip out|"
    r"toss(?: out)?|omit|exclude|crop out|shave(?: off)?|lop off|hack off|throw out|clean (?:up|out)|tighten(?: up)?|close(?: up)?|shorten|minus|without|no|zero|not? want|dont want|don't want|don't need|dont need)"
)
_POLITE = (
    r"^(?:(?:hey|hi|yo|ok|okay|so|and|then|also|but|now|just|pls|plz|please|maybe|actually|first|next|oh|bro|dude|kindly|ideally|"
    r"can (?:you|u|we)|could (?:you|u|we)|would you(?: mind)?|will you|i(?:'d| would)? (?:want|need|like|love)(?: you)? to|i wanna|i want|i need|we need to|you should|make sure (?:to|you)|"
    r"be sure to|go ahead and|try to|let'?s|lets|help me|to)\b[ ,]*)+"
)
_TAIL = r"(?:[ ,]+(?:please|pls|plz|thanks|thank you|thx|ty|for me|if (?:you|u) can|from (?:it|this|the (?:video|clip|edit))|in (?:it|this|the (?:video|clip|edit))|too|as well|tho|though|entirely|completely|altogether|everywhere|throughout|every ?where|bro|lol))+$"
_NUMBER = {"a": 1, "an": 1, "one": 1, "two": 2, "couple": 2, "couple of": 2, "a couple": 2, "a couple of": 2, "three": 3, "few": 3, "a few": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
           "eight": 8, "nine": 9, "ten": 10, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30}  # fmt: skip
_N = rf"(\d+(?:\.\d+)?|{'|'.join(sorted(_NUMBER, key=len, reverse=True))})"
_SEC = r"(?:s|secs?|seconds?|sek|seconds'? worth)"
_CLOCK = r"(\d{1,2}):([0-5]\d(?:\.\d+)?)"
_T = rf"(?:{_CLOCK}|(\d+(?:\.\d+)?) ?{_SEC}?)"

_SILENCE = (
    r"(?:(?:awkward |silent |long |big |dead |quiet |empty |boring |weird |extra |unnecessary )*(?:silen(?:ce|ces|t parts?|t bits?|t spots?|t sections?|t moments?)|slience|silance|silense|pauses?|pausing|dead ?(?:air|space|spots?|time|zones?)|gaps?|"
    r"quiet (?:parts?|bits?|spots?|sections?|moments?|stretch(?:es)?)|empty (?:space|parts?|bits?|spots?|air)|(?:parts?|bits?|time) (?:where|when) (?:no ?(?:one|body)(?:'?s| is)?|nothing(?:'?s| is)?|i'?m not|im not|i don'?t|i am not) (?:talk\w*|say\w*|speak\w*|said|being said|happening)(?: anything)?|breaths?))"
)
_FILLERS = r"(?:(?:filler|fill|crutch) ?words?|fillers?|u+m+s?|u+h+s?|u+h+m+s?|e+r+m+s?|e+h+s?|u+m+'?s|u+h+'?s|you knows|stutter(?:s|ing)?|stammer(?:s|ing)?|verbal tics?|hesitations?)"
_LIKES = r"\blikes\b|[\"“']like[\"”']s?"
_SWEARS = r"(?:swear(?:s|ing)?(?: ?words?)?|curs(?:e|es|ing)(?: ?words?)?|cuss(?:es|ing)?(?: ?words?)?|profanit(?:y|ies)|bad (?:words?|language)|f[- ]?bombs?|foul language|naughty words?|expletives?)"
_NOUNS = {  # what the other readers know how to change; not something that's said in the video
    "captions": r"(?:captions?|captoins?|captons?|subtitles?|subtitels|subs|on-?screen text|text)",
    "music": r"(?:(?:background |bg |backing )?(?:music|muisc|musci|song|songs|track|tune|soundtrack|bgm|beat))",
}
_OTHER = (
    r"(?:(?:auto(?:matic)? |snap |slow )?zoom(?:s|ing)?(?: ?ins?)?|punch[- ]?ins?|sound ?(?:effects?|fx)?|sounds|sfx|effects?|memes?|pictures?|pics?|images?|photos?|gifs?|stickers?|b-?roll|overlays?|inserts?|"
    r"transitions?|fades?|filters?|colou?rs?|black and white|bw|emojis?|borders?|blur|facecam|webcam|voice|mic|audio|volume|watermark|animations?|caps|uppercase)"
)
_ANY_NOUN = rf"(?:{_NOUNS['captions']}|{_NOUNS['music']}|{_OTHER})"
_THE = r"(?:(?:all|any|every|each|both|some|more|most|of|the|my|those|these|that|this|your|our|unnecessary|random|annoying|a|an|single|bit of|bits of) )*"

_PART = r"(?:parts?|bits?|sections?|segments?|moments?|scenes?|pieces?|portions?|stretch(?:es)?|chunks?|stuff|things?|times?|place|spot|clips?|story|convo|conversation|rant|talk|tangent|discussion|rambling?|ramble|mention)"
_START = r"(?:start|beginning|begining|beggining|front|intro|opening|top)"
_END = r"(?:end|ending|outro|back|tail(?: end)?|close|finish)"
_STOPPING = (
    r"(?:start|begin|open|kick (?:it )?off|kick things off|have it start|starts?|begins?|starting|beginning|enter)"
)
_ENDING = r"(?:end|stop|finish|close|wrap(?: it)?(?: up)?|cut it(?: off)?|cut off|cut out|cut|ends?|stops?|ending|stopping|have it end|fade out)"
_SAY = r"(?:i|he|she|they|we|you|someone|somebody|chat|it|the \w+|my \w+)(?:'?s|'?m| am| is| are)? (?:(?:first|finally|actually|just|start|starts|begin|begins|started|starting) (?:to )?)?(?:say|says|said|saying|(?:go|goes|went)(?= like\b)|yell|yells|yelled|scream|screams|shout|shouts|ask|asks|tell|tells)(?: the words?| that| like)?"

_BREAK = re.compile(
    r"\s*(?:[.;!?\n]+(?=\s|$)|,(?!\d)|(?<=\s)[-–—+/](?=\s))\s*(?:(?:and|then|also|but|plus|oh|so)\b\s*)*"
    rf"|(?<!part)(?<!bit)(?<!moment)(?<!clip)(?<!scene)(?<!one)\s+(?=with (?:no |some |the )?(?:{_NOUNS['captions']}|{_NOUNS['music']})(?:$|\s(?:and|on|in|please|pls|plz)\b))"
    r"|\s+(?:and then|then|and also|and please|but also|plus|also)\s+(?=\w)"
)
# "and" starts a new request only when a request comes after it: "about food and drinks" doesn't
_ASKING = (
    rf"(?:(?:please |pls |just |then |also |maybe |can you |could you |i want |i need )*(?:{_OUT}|{_STOPPING}|add|put|make|keep|only|turn|give|use|include|have|set|get|crank|raise|lower|boost|mute|bump|bleep|bring|show|throw|speed|slow|zoom|swap|replace|change|fix|do|don'?t|leave|switch|disable|hide|"
    rf"bigger|smaller|louder|quieter|softer|more|less|fewer|higher|with|end it|end (?:when|on|at|after|before|right)|stop (?:it|at|when|after)|finish|normalize|render|export|vertical|square|horizontal|widescreen)\b"
    rf"|(?:the |my |all the |all |any )?(?:{_ANY_NOUN}|{_SILENCE}|{_FILLERS})\b(?! (?:i|he|she|they|we|you)\b))"
)
_AND = re.compile(rf"\s+(?:and|but|&|n)\s+(?={_ASKING})")
_ONE_THING = re.compile(rf"^(?:{_OUT}|{_THE}|{_SILENCE}|{_FILLERS}|{_SWEARS}|{_ANY_NOUN}|both|and|or|nor|,|&| )+$")

_NOT_CUT = re.compile(rf"^(?:do not|don'?t|dont|never|without|not) (?:ever )?(?:{_OUT[3:-1]})(?:ting|ing|ping|ming)?\b")
_LEAVE_IN = re.compile(
    r"^(?:(?:but |and )?(?:keep|leave)) (?P<it>.+?)(?: in| there| alone| as is| the way it is| how it is| untouched)?$"
)
_ONLY = re.compile(
    rf"^(?:(?:only|just) (?:keep|use|include|show|leave|have|want|give me|the)|(?:keep|use|leave|include|show|have)(?: it)? (?:only|just|nothing but)|nothing but|i only want|(?:{_OUT}) (?:everything|all|all of it|the rest|it all)(?: else)? ?(?:but|except(?: for)?|besides|apart from|other than|that (?:isn'?t|is not)|outside(?: of)?))\b ?(?P<it>.+)$"
)
_KEEP_CUT_REST = re.compile(
    rf"^(?:keep|leave|use) (?P<it>.+?)(?:,| and| but)? (?:and |then )?(?:{_OUT}) (?:out )?(?:the rest|everything else|all the rest|the other \w+|all else|what'?s left)(?: out)?$"
)


# The words these edits turn on, one slip away: "silnce", "captoins", "secnds"
_KNOWN = (
    "captions subtitles silence silences silent pauses pause seconds second music quieter louder smaller bigger remove vertical swearing "
    "filler fillers voice switch background everything zooms sound sounds first square vertical"
).split()
_FINE = frozenset(
    "silenced captioned caption subtitle paused pausing soured louden removed removes moving mosaic musics voices voiced viced choice zoomed "
    "fist thirst firsts firs fires fuller killer tiller filled finer switched stitch swatch twitch swish pulses passes causes paints clauses "
    "reconds records quitter quieten larger digger bugger bidder rigger smelled spaller mounds rounds bounds hounds pounds founds wounds "
    "zones rooms booms blooms violence silents sirens swearings wearing sweating steering filter filters remote remotes cautions loader".split()
)


def _slip(a: str, b: str) -> bool:
    """One letter missing, extra or wrong, or two swapped."""
    if abs(len(a) - len(b)) > 1 or a == b:
        return a == b
    i = next((i for i, (x, y) in enumerate(zip(a, b, strict=False)) if x != y), min(len(a), len(b)))
    if len(a) == len(b):
        return a[i + 1 :] == b[i + 1 :] or a[i : i + 2] == b[i : i + 2][::-1] and a[i + 2 :] == b[i + 2 :]
    return a[i + 1 :] == b[i:] if len(a) > len(b) else a[i:] == b[i + 1 :]


def _spelled(m: re.Match[str]) -> str:
    w = m.group(0)
    if len(w) < 5 or w in _KNOWN or w in _FINE:
        return {"gpas": "gaps", "gasp": w}.get(w, w)
    return next((k for k in _KNOWN if w[0] == k[0] and _slip(w, k)), w)


def spelled(text: str) -> str:
    """Slips in the words that matter put right. What's quoted stays as it is."""
    text = re.sub(r"\b(less|more|fewer) zooming\b", r"\1 zoom", text)
    return "".join(x if x.startswith('"') else re.sub(r"[a-z]+", _spelled, x) for x in re.split(r"(\"[^\"]*\")", text))


def _norm(text: str) -> str:
    t = text.lower().replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"[ \t]+", " ", t).strip()


def number(x: str) -> float:
    return float(_NUMBER[x]) if x in _NUMBER else float(x)


def _clock(minutes: str | None, seconds: str | None, plain: str | None) -> float:
    return float(plain) if plain else int(minutes or 0) * 60 + float(seconds or 0)


def clauses(text: str) -> list[str]:
    """One request each. "Where I talk about food and drinks" stays whole; "no music and trim the end" doesn't."""
    quoted: list[str] = []

    def hide(m: re.Match[str]) -> str:
        quoted.append(m.group(0))
        return f"⟪{len(quoted) - 1}⟫"

    t = re.sub(r"\"[^\"]{1,80}\"", hide, spelled(_norm(text)))
    out: list[str] = []
    for sentence in (x for x in _BREAK.split(t) if x and x.strip()):
        out += [x.strip() for x in _AND.split(sentence) if x.strip()]
    joined: list[str] = []
    for c in out:
        # "remove the ums, uhs and pauses": one verb for all of them
        if joined and _ONE_THING.match(c) and not re.match(rf"(?:{_OUT})\b", c) and re.match(rf"(?:{_OUT})\b", joined[-1]) and _ONE_THING.match(joined[-1]):  # fmt: skip
            verb = re.match(rf"(?:{_OUT})\b", joined[-1])
            joined.append(f"{verb.group(0) if verb else 'remove'} {c}")
        else:
            joined.append(c)
    return [re.sub(r"⟪(\d+)⟫", lambda m: quoted[int(m.group(1))], c) for c in joined]


# ------------------------------------------------------------------ reading


Named = Callable[[str], "str | None"]  # "the lobby ping" → sfx: what in an edit goes by that name
_TIMED = re.compile(rf"\b(?:\d+:\d\d|(?:first|last|opening|final) (?:{_N} )?{_SEC}|{_N} ?{_SEC} in)\b")


def read(text: str, named: Named | None = None) -> Reading:
    """`named`: the names of what's in an edit besides footage. "Ditch the lobby ping" is about a sound, and a clause with
    a time in it ("the zoom at 0:08") says where it is: the readers of those know better."""
    out = Reading()
    rest: list[str] = []
    for said in clauses(text):
        c = re.sub(_TAIL, "", re.sub(_POLITE, "", said)).strip(" ,.!?")
        if not c:
            continue
        full = re.sub(_TAIL, "", re.sub(_POLITE.replace("|now|just|", "|now|"), "", said)).strip(" ,.!?")
        got = _only(full, said) or _clause(c, said, out)
        if got:
            mine = [x for e in got if (x := _ours(e, named, rest)) is not None]
            got = mine if len(mine) == len(got) else None
        if got is None:
            rest.append(_plainly(c, said))
        else:
            out.asks += got
    out.rest = ", ".join(rest)
    return out


_THERE = ("captions", "zoom", "sfx", "media", "music")
_FROM_TO = re.compile(rf"\b(?:from |between )?{_T} ?(?:-|–|to|and|until|till|through|thru) ?{_T}(?: {_SEC})?(?!\w)")


def _ours(e: Essential, named: Named | None, before: Sequence[str]) -> Essential | None:
    """The edit as it's meant, or None when it's for the readers after this one."""
    if e.kind == "silence":  # "from 0:12 to 0:18 I take forever, just tighten the pauses": only there
        return None if any(_TIMED.search(x) for x in before[-1:]) else e
    if e.kind not in ("cut", "keep") or e.edge is not None or e.about.startswith('"'):
        return e
    there = named is not None and named(e.whole) in _THERE
    if _TIMED.search(e.whole):  # "the menu bit between 0:22 and 0:26" is that time
        m = None if there else _FROM_TO.search(e.whole)
        edge = _time(m.group(0).strip()) if m else None
        return replace(e, about="", whole="", edge=edge) if edge else None
    part = re.search(rf"\b(?:{_PART}|where|when|about|talking)\b", e.whole)
    return e if part or not there else None


def _plainly(c: str, said: str) -> str:
    """ "skip the zooms", "switch off the sound effects": the readers after this one know "remove"."""
    if m := re.fullmatch(
        rf"(?:skip|ditch|lose|drop|kill|nuke|axe|yeet|scrap|bin|strip(?: out)?|omit|leave out|(?:switch|shut|turn) off|disable|hide|get rid of) (?P<it>{_THE}{_ANY_NOUN})",
        c,
    ):
        return f"remove {m.group('it')}"
    if m := re.fullmatch(rf"(?:punch|zoom)(?: in)? (?P<at>(?:at|around) {_T}.*)", c):
        return f"add a zoom {m.group('at')}"
    if m := re.fullmatch(rf"(?:switch|shut) (?P<it>{_THE}{_ANY_NOUN}) off", c):
        return f"remove {m.group('it')}"
    return said


def _clause(c: str, said: str, out: Reading) -> list[Essential] | None:  # noqa: C901, PLR0911, PLR0912
    """The essential edits in one clause. None: it isn't one. []: it's one that asks to do nothing."""
    if m := _NOT_CUT.match(c):
        it = re.sub(r"^ ?(?:out|off|away)\b", "", c[m.end() :]).strip()
        if not it or re.match(rf"^{_THE}(?:{_ANY_NOUN}|{_SILENCE}|{_FILLERS}|{_SWEARS})\b", it):
            return None
        out.kept.append(Essential("keep", said, _about(it), whole=it))
        return []
    if edge := _edge(c):
        return [Essential("cut", said, edge=edge)]
    if a := _adds(c):
        return [Essential("add", said, a)]
    obj = _object(c)
    if obj is None:
        if m := _LEAVE_IN.match(c):
            it = m.group("it")
            if re.search(rf"\b(?:{_PART}|{_SILENCE})\b", it) and not re.search(rf"\b{_ANY_NOUN}\b", it):
                out.kept.append(Essential("keep", said, _about(it), whole=it))
                return []
        return None
    return _taken_out(obj, said)


def _only(c: str, said: str) -> list[Essential] | None:
    m = _KEEP_CUT_REST.match(c) or _ONLY.match(c)
    if m is None or re.fullmatch(rf"{_THE}{_ANY_NOUN}(?: .*)?", m.group("it")):
        return None
    return _keep(m.group("it"), said)


# Nothing to look for in these: "it", "the boring parts", "the best bit", "this part"
_VAGUE = re.compile(
    r"(?:(?:it|this|that|them|these|those|here|there|clips?|videos?|footage|everything|anything|things?|stuff|up|down|off|out|all|whole|edit|short|"
    r"best|good|great|funny|funniest|boring|bad|worst|slow|dull|lame|useless|unnecessary|important|interesting|exciting|cool|coolest|main|key|"
    r"highlights?|really|most|very|a|an|the|and|bit|little|lot|part|parts|bits|moments?|middle|rest|section)\b ?)+"
)


def _keep(it: str, said: str) -> list[Essential] | None:
    if edge := _time(it):
        return [Essential("keep", said, edge=edge)]
    about = _about(it)
    return [Essential("keep", said, about, whole=it)] if about and not _VAGUE.fullmatch(about) else None


def _object(c: str) -> str | None:
    """What a clause wants gone: "take the taco part out" → "the taco part"."""
    if re.match(r"^take\b(?! (?:out|off|away)\b)", c) and not re.search(r" (?:out|off|away)$", c):
        return None
    if _MAKING.match(c):
        return None
    if m := re.match(rf"^(?:{_OUT})\b(?: out| off| away)? ?(?P<it>.*?)(?: out| off| away)?$", c):
        return m.group("it").strip() or None
    if m := re.match(
        r"^(?P<it>(?:the|that|my|all|every|any)\b.+?) (?:needs? to|has to|have to|gotta|can|should|must|could) (?:go|be (?:cut|gone|removed|deleted|taken out)|come out|get cut|disappear)$",
        c,
    ):
        return m.group("it")
    return None


_UM_WORD = re.compile(r"(?:u+[hm]+|er+m*|a+h+|h+m+)$")


def _taken_out(obj: str, said: str) -> list[Essential] | None:
    t = re.sub(rf"^{_THE}", "", obj + " ").strip()
    out: list[Essential] = []
    # one time in the edit goes with what's there ("the pause at 0:12"): the reader of times does those
    timed = re.search(rf"\b(?:at|around|near|from|between|after|before) (?:the )?{_T}|\b\d+:\d\d\b", t)
    if timed and re.search(rf"\b(?:{_SILENCE}|{_ANY_NOUN})\b", t):
        return None
    if (
        (word := _a_word(t))
        and re.match(r"(?:words?|phrases?|expression|term)\b|[\"']", t)
        and not _UM_WORD.match(word)
    ):
        return [Essential("word", said, word)]  # the word "like" is that one, not every filler word
    left = t
    for kind, rx in (("silence", _SILENCE), ("fillers", rf"{_FILLERS}|{_LIKES}"), ("swearing", _SWEARS)):
        if m := re.search(rf"\b(?:{rx})(?!\w)" if kind != "fillers" else rf"(?<!\w)(?:{rx})(?!\w)", left):
            rest = (left[: m.start()] + left[m.end() :]).strip()
            here = re.sub(rf"\b(?:{_THE.strip()}|and|or|nor|between .*|in between.*|where i|parts?|bits?|out|up|words?|sounds?|like|noises?|in there|here|there|i (?:do|make|say|have|leave|take)|when (?:i|we|he|she|they) .*|of|the|my|all|any|those|these|every|so|really|too)\b", " ", rest)  # fmt: skip
            others = rf"(?:{_SILENCE}|{_FILLERS}|{_SWEARS}|{_LIKES}|{_ANY_NOUN})"
            if re.sub(rf"{others}|[\W_]+", "", here):  # "the silence after I say X" isn't all of it
                continue
            out.append(Essential(kind, said))  # type: ignore[arg-type]
            left = rest
    if out:
        return out
    if m := re.fullmatch(r"(?:every|every single|all the|all of the|each) [\"']?([\w'-]+)[\"']?", obj):
        one = m.group(1)
        if not re.fullmatch(rf"{_ANY_NOUN}|{_PART}|time|thing", one):
            return [Essential("word", said, one)]
    if word := _a_word(t):
        return [Essential("word", said, word)]
    if re.match(rf"^(?:{_ANY_NOUN})\b(?! (?:where|when|i|about|part|bit|he|she|they)\b)", t) or re.fullmatch(rf"{_THE}{_ANY_NOUN}(?: \w+)?", t):  # fmt: skip
        return None
    if edge := _time(t):
        return [Essential("cut", said, edge=edge)]
    about = _about(obj)
    if not about or _VAGUE.fullmatch(about):
        return None
    return [Essential("cut", said, about, whole=obj)]


def _a_word(t: str) -> str:
    """ "every time I say basically", "the word literally", "all the basicallys"."""
    for rx in (
        rf"^(?:every ?time|each time|all the times?|whenever|when(?:ever)?|times?|everytime|any ?time)(?: (?:that|where))? {_SAY} [\"']?(?P<w>[\w' -]+?)[\"']?$",
        r"^(?:words?|phrases?|expression|term) [\"']?(?P<w>[\w' -]+?)[\"']?(?: every ?time.*)?$",
        r"^(?P<w>\w{3,}ly)s$",
        r"^[\"'](?P<w>[\w' -]+)[\"']s?$",
    ):
        if m := re.match(rx, t):
            return m.group("w").strip(" '\"")
    return ""


def _adds(c: str) -> str:
    """Captions or music, when they're asked to be there. How they look or sound is for the other readers."""
    how = r"(?:some |a |the |on |up |auto |automatic |back |nice |chill |cool |good |fun |hype |lofi |lo-fi |background |upbeat )*"
    for name, noun in _NOUNS.items():
        if re.fullmatch(
            rf"(?:(?:add|put|include|use|with|want|need|give (?:it|me|this)|throw|slap|stick|have|get|show|enable|turn on|switch on|bring|play|do|generate|make)(?: in| on| up)? )+{how}{noun}(?: (?:please|pls|back|(?:on|in|to|under|over|behind|for|at)(?: (?:it|this|that|there|here|the|my|all|of|clip|video|edit|short|whole|entire|thing|background|end|start|top|bottom|screen|everything))*))?",
            c,
        ) or re.fullmatch(rf"(?:turn |switch |with |put )?(?:the )?{noun} (?:on|back on|back|back in)", c):
            if name == "music" and re.search(r"\b(?:quiet\w*|loud\w*|low\w*|soft\w*)\b", c):
                return ""
            return name
    return ""


# ------------------------------------------------------------------ where an end is


def _edge(c: str) -> Edge | None:  # noqa: C901, PLR0911, PLR0912
    """A cut at the start or the end: "trim 3 seconds off the start", "start it when I say hello"."""
    if m := re.fullmatch(rf"(?:cut|trim|chop|end|stop)(?: (?:it|this|the (?:clip|video|edit|short)))?(?: off)? at (?:the )?{_T}(?: mark)?", c):  # fmt: skip
        if ":" in c or re.search(rf"\d ?{_SEC}\b", c):
            return Edge("after", _clock(*m.group(1, 2, 3)))
    if re.match(rf"^(?:{_OUT})\b", c) or re.match(r"^(?:shorten|shave|trim)\b", c):
        obj = re.sub(rf"^(?:{_OUT})\b ?(?:out |off )?", "", c)
        ends: tuple[tuple[Literal["first", "last"], str], ...] = (("first", _START), ("last", _END))
        for side, where in ends:
            if m := re.search(rf"\b{_N} ?{_SEC}\b(?: \w+)? (?:off|from|at|of|out of|on)(?: of)? (?:the )?(?:very )?{where}\b", c):  # fmt: skip
                return Edge(side, number(m.group(1)))
            if m := re.search(rf"\b(?:the )?(?:very )?{where}\b (?:by|for) (?:about |like |around )?{_N} ?{_SEC}\b", c):
                return Edge(side, number(m.group(1)))
            if re.fullmatch(rf"(?:(?:a )?(?:little |bit |tiny bit |some )*(?:off |of |from |at )*)?(?:the |my )?(?:very )?{where}(?: (?:part|bit|a bit|a little|down|up|off))?(?: (?:off|down|a bit|a little))?", obj):  # fmt: skip
                return Edge(side)
        if m := re.fullmatch(
            rf"(?:everything|all(?: of it| the stuff| that)?|anything|stuff|it|(?:the |all the )?{_PART}|whatever(?:'s)?)(?: that(?:'s| is)?| comes?)?(?: right)? (?P<side>before|after|past|until|up to|till|following|leading up to) (?P<p>.+)",
            obj,
        ):
            side = "after" if m.group("side") in ("after", "past", "following") else "before"
            return _point(side, m.group("p"))
        return (
            _time(obj) if re.match(rf"^(?:the )?(?:very )?(?:first|last|opening|final) {_N}? ?{_SEC}\b", obj) else None
        )
    if m := re.match(rf"^(?:make it |have it |have the \w+ |let it |it should |should |the (?:video|clip|short|edit) should )?{_STOPPING}(?: (?:it|this|the (?:clip|video|edit|short)|things|off|out))*(?: (?:right|only|just|exactly|straight))* (?:when(?:ever)?|at|where|from|with|on|after|once|as soon as|right as|the moment)(?: the (?:part|bit|point|moment|line|time|word|words))?(?: (?:where|when|that|with))? (?P<p>.+)$", c):  # fmt: skip
        after = bool(re.search(r"\b(?:after|once)\b", c[: m.start("p")]))
        if edge := _point("before", m.group("p")):
            return replace(edge, through=after and bool(edge.phrase))
        return None
    if m := re.match(rf"^(?:make it |have it |have the \w+ |let it |it should |should |the (?:video|clip|short|edit) should )?{_ENDING}(?: (?:it|this|the (?:clip|video|edit|short)|things|off|out|there))*(?: (?:right|only|just|exactly|straight))* (?P<how>when(?:ever)?|at|where|with|on|after|once|as soon as|right as|before|the moment|by)(?: the (?:part|bit|point|moment|line|time|word|words))?(?: (?:where|when|that|with))? (?P<p>.+)$", c):  # fmt: skip
        if edge := _point("after", m.group("p")):
            before = m.group("how") == "before"
            return replace(edge, through=before and bool(edge.phrase))
    return None


def _point(side: Literal["before", "after"], p: str) -> Edge | None:
    p = p.strip(" .,")
    if m := re.fullmatch(rf"(?:the )?{_T}(?: mark)?(?: in)?", p):
        at = _clock(m.group(1), m.group(2), m.group(3))
        return Edge(side, at)
    if m := re.fullmatch(rf"(?:the )?(?:first|last) {_N} ?{_SEC}", p):
        return Edge(side, number(m.group(1))) if side == "before" else None
    if re.fullmatch(rf"(?:the )?(?:{_START}|{_END}|there|here|that|this|it)", p):
        return None
    return Edge(side, phrase=_about(p), whole=p)


def _time(t: str) -> Edge | None:
    """ "the first 5 seconds", "from 0:05 to 0:10", "0:20 onwards"."""
    t = re.sub(r"^(?:the |very |my )*", "", t.strip())
    if m := re.match(
        rf"^(first|last|opening|final|starting|ending) (?:{_N} )?(?:or so )?{_SEC}\b(?! (?:game|half|round))", t
    ):
        return Edge("first" if m.group(1) in ("first", "opening", "starting") else "last", number(m.group(2) or "one"))
    if m := re.match(rf"^(?:{_PART} )?(?:from |between |at |on )?(?:about )?{_T} ?(?:-|–|to|and|until|till|through|thru) ?(?:about )?{_T}(?: {_SEC})?$", t):  # fmt: skip
        a, b = _clock(*m.group(1, 2, 3)), _clock(*m.group(4, 5, 6))
        if ":" in t or re.search(rf"\d ?{_SEC}\b", t):
            return Edge("range", min(a, b), max(a, b))
        return None
    if m := re.match(rf"^(?:everything |all |{_PART} )?(after|before|past|from|until|up to) (?:the )?{_T}(?: mark)?(?: (?:on|onwards?|to the end))?$", t):  # fmt: skip
        if ":" not in t and not re.search(rf"\d ?{_SEC}\b", t):
            return None
        return Edge("before" if m.group(1) in ("before", "until", "up to") else "after", _clock(*m.group(2, 3, 4)))
    return None


_LEAD = re.compile(
    rf"^(?:(?:the|that|this|just|my|all|all of|of|any|whole|entire|everything|anything|stuff|every|a|an|little|random|weird|boring|stupid|dumb|long|part|only) )*(?:{_PART} )?(?:(?:in|of|from) (?:it|this|the (?:video|clip|edit)) )?"
    r"(?:(?:where|when|with|about|of|that'?s|thats|which|while|during|that|on|to do with|related to|involving|regarding|me|us|him|her|them|is|are) )*"
)
_TALKS = re.compile(
    r"^(?:(?:i'?m|i|we'?re|we|he'?s|he|she'?s|she|they'?re|they|me|us|you|chat|someone|my \w+) )?(?:(?:am|is|are|was|were|be|keep|keeps|kept|start|starts|started|just|go|goes|going|went|on|only|really|literally|kinda|kind of) )*"
    r"(?:talk(?:s|ed|ing)?|ramble?(?:s|d|ing)?|rambling|rant(?:s|ed|ing)?|chat(?:ting|s|ted)?|yap(?:s|ped|ping)?|speak(?:s|ing)?|spoke|mention(?:s|ed|ing)?|discuss(?:es|ed|ing)?|bring(?:s|ing)? up|brought up|go(?:es|ing)? on|went on|complain(?:s|ed|ing)?|explain(?:s|ed|ing)?|tell(?:s|ing)?|told)"
    r"(?: (?:chat|people|them|him|her|everyone|you|y'?all))?(?: (?:a lot|on and on|forever|a bit))?(?: (?:about|of|on|over|the story (?:of|about)|a story about|that))*\b ?"
)
_SAID = re.compile(rf"^{_SAY}\b ?")
_AFTER_IT = re.compile(rf" (?:{_PART}|thing|topic|stuff)$")


def _about(obj: str) -> str:
    """What to look for: "the part where I talk about the taco place" → "the taco place"; what's quoted, as it is."""
    if m := re.search(r"\"([^\"]+)\"", obj):
        return f'"{m.group(1).strip()}"'
    t = re.sub(_TAIL, "", obj.strip(" .,"))
    t = _LEAD.sub("", t + " ").strip()
    if (m := _SAID.match(t)) and (words := t[m.end() :].strip(" '")):
        return f'"{words}"'
    t2 = _TALKS.sub("", t).strip()
    t = t2 if t2 else t
    t = _AFTER_IT.sub("", t)
    return re.sub(r"^(?:the|my|a|an|all|that|this) (?=\w)", "", t).strip()


_MAKES = re.compile(
    r"\b(?:an?|one|\d+|two|three|four|five) (?:[\w:'-]+ ){0,4}?(?:shorts?|tik ?toks?|reels?|clips?|edits?|videos?|montages?)\b|\b(?:part|bit|moment) (?:where|when|with|about)\b"
)


_MAKING = re.compile(  # "cut me a 30 second short", "cut it into three clips", "cut this for tiktok"
    r"^(?:cut|trim|chop|strip|clip|shorten|tighten|close|clean)\b(?: (?:up|out|down))? (?:me|us|together|to\b|it (?:to|into|down|for|like|as|at|in)\b|this (?:to|into|down|for)\b|into|between"
    r"|(?:an?|one|\d+|two|three|four|five|a few|a couple(?: of)?|some|my best|the best) (?:[\w:'-]+ ){0,4}?(?:shorts?|tik ?toks?|reels?|clips?|edits?|videos?|montages?|highlights?|moments?|versions?)\b)"
)


def is_look(clause: str) -> bool:
    """A request about how it looks or sounds ("mute the background track", "zoom at 0:10"), and not one to make something."""
    c = re.sub(_POLITE, "", clause).strip()
    return bool(re.match(_ASKING, c)) and bool(re.search(rf"\b{_ANY_NOUN}\b", c)) and not _MAKES.search(c)
