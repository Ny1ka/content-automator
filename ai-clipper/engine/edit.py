"""New edit (design/proposals/NewEdit.md): a style, footage and a sentence of guidance → one finished edit.

`understand(guidance)` reads the sentence with no AI: format, length, how many, which part, and style
changes (the polish grammar, ADR 0032). It's instant, so the panel shows it back as chips while you
type. The `edit` job chains what already exists:
1. learn the style, if new references were given;
2. index the footage;
3. find the part;
4. build;
5. apply the style changes through polish;
6. render and check.
"""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from polish.essentials import Essential

from .api import eta_from_rate
from .jobs import InvalidTransition

log = logging.getLogger("engine.edit")

MAX_GUIDANCE = 500
MAX_EDITS = 5
MAX_PICKED = 12  # clips picked from a list and made in one go
MAX_FOOTAGE = 50  # videos one edit looks through (a folder): the newest first
# New edit on several videos reads each with these stages (and what they need) to find the part, then
# fully indexes only the videos it picks: proxy and vision are about 80% of an index (INDEX_STAGE_WEIGHTS).
LIGHT_STAGES = {"silences", "sounds", "twitch", "context"}
# Source seconds per output second: pass 1 trims pauses, so a 60 s short needs a bit more than 60 s of
# stream. Starting value, not fitted (the m45 builds trimmed 8–22%).
TRIM_ALLOWANCE = 1.15
LONG_S = 150.0  # and in footage longer than this, "only the part where I win" has to be found first
WHOLE_S = 90.0  # footage this short was picked already (a Twitch clip is a minute at most): all of it is the moment
SHORT_DEFAULT_S = (15.0, 60.0)  # a clip query without a length: at least / at most

_NUMBERS = {"one": 1, "a": 1, "an": 1, "two": 2, "three": 3, "four": 4, "five": 5, "a couple of": 2, "a few": 3}
_NUM = r"(\d+(?:\.\d+)?|one|two|three|four|five|a couple of|a few|an?|half an?|half a)"

FORMATS: list[tuple[str, str]] = [
    ("square", r"\b(square|1 ?[:x] ?1|instagram post)\b"),
    (
        "long",
        r"\b(long[- ]?form|long video|full video|youtube video|yt video|16 ?[:x] ?9|horizontal|landscape|widescreen|"
        r"wide(?: (?:frame|screen|format|one|version))?(?! open))\b",
    ),
    ("short", r"\b(shorts?|tik ?toks?|reels?|vertical|portrait|9 ?[:x] ?16|clips?)\b"),
]
FORMAT_PRESET = {"short": "shorts_9x16", "long": "longform_16x9", "square": "shorts_1x1"}
FORMAT_LABEL = {"short": "Short · 9:16", "long": "Long-form · 16:9", "square": "Square · 1:1"}
_SHAPE = {"short": "vertical", "long": "widescreen", "square": "square"}
ASPECT_FORMAT = {"9:16": "short", "4:5": "short", "16:9": "long", "1:1": "square"}

_WHICH = [
    r"\b(?:of|from|for|on)?\s*the (?:part|bit|section|moment|time|clip|stretch) "
    r"(?:where|when|that|about|with|of)\s+(?P<q>.+)",
    r"\b(?:where|when|whenever)\s+(?P<q>.+)",
    r"\babout\s+(?P<q>.+)",
    r"\b(?:of|from) the (?P<q>.+?) (?:part|bit|section|segment)\b",
]
_STYLE_WORDS = re.compile(
    r"\b(captions?|subtitles?|subs|text|font|zooms?|punch[- ]?ins?|music|song|bgm|sfx|sound ?effects?|sounds?|"
    r"memes?|images?|pictures?|photos?|inserts?|gifs?|stickers?|b-?roll|black and white|b ?& ?w|bw|saturat\w*|"
    r"colou?rs?|voice|audio|pauses?|silences?|dead air)\b"
)
_FILLER = re.compile(
    r"\b(make|give|create|cut|edit|turn|do|build|i want|i'?d like|please|can you|could you|me|us|it|this|that|"
    r"video|edit|one|an?|the|of|from|into|with|and|then|my|best|funniest|good|great|nice|quick|fast|"
    r"moments?|parts?|clips?|bits?|highlights?)\b"
)


@dataclass
class Chip:
    kind: str  # the panel's Chip kinds: clip, range, caption, zoom, media, sfx, music
    icon: str
    label: str


@dataclass
class Understanding:
    format: str | None = None  # short | long | square
    length_s: float | None = None
    count: int = 1
    which: str | None = None  # words to find the part by
    style: list[str] = field(default_factory=lambda: list[str]())  # clauses for polish ("captions bigger")
    unread: list[str] = field(default_factory=lambda: list[str]())  # clauses nothing understood
    asked: str = ""  # the words without the cuts: "cut the part about the music" doesn't ask for music
    notes: list[str] = field(default_factory=lambda: list[str]())  # plain-language caveats for the panel
    chips: list[Chip] = field(default_factory=lambda: list[Chip]())
    cuts: list[Essential] = field(default_factory=lambda: list[Essential]())  # done once it's made: `polish.places`
    kept: list[Essential] = field(default_factory=lambda: list[Essential]())  # parts no cut may touch

    def to_json(self) -> dict[str, Any]:
        return asdict(self)


def _num(word: str) -> float:
    w = word.strip()
    if w.startswith("half"):
        return 0.5
    return float(_NUMBERS[w]) if w in _NUMBERS else float(w)


def _clauses(text: str) -> list[str]:
    parts = re.split(
        r"[.;!?]+|,|\band (?:also|then)\b|\bbut\b|\band\b(?= (?:no|make|use|keep|add|put|more|less|big|small))", text
    )
    return [p.strip(" ,") for p in parts if p and p.strip(" ,")]


def _length(t: str) -> tuple[float | None, str]:
    """(seconds, the text without it). "60-second", "under a minute", "about 10 minutes", "1:30"."""
    if m := re.search(
        r"\b(?:under|less than|no (?:longer|more) than|max(?:imum)?|at most) "
        + _NUM
        + r"[- ]?(minutes?|mins?|seconds?|secs?|s)\b",
        t,
    ):
        unit = 60.0 if m.group(2).startswith("m") else 1.0
        return _num(m.group(1)) * unit, t.replace(m.group(0), " ")
    if m := re.search(r"\b" + _NUM + r"[- ]?(minutes?|mins?|seconds?|secs?|s)(?:[- ]long)?\b", t):
        unit = 60.0 if m.group(2).startswith("m") else 1.0
        return _num(m.group(1)) * unit, t.replace(m.group(0), " ")
    if m := re.search(r"\b(\d{1,2}):([0-5]\d)\b", t):
        return int(m.group(1)) * 60.0 + int(m.group(2)), t.replace(m.group(0), " ")
    return None, t


def _count(t: str) -> tuple[int | None, str]:
    m = re.search(
        r"\b"
        + _NUM
        + r" (?:(?:best|funniest|top|different|separate|good) )?(shorts|clips|videos|moments|edits|reels|tiktoks)\b",
        t,
    )
    if m and not m.group(1).startswith("half"):
        n = int(_num(m.group(1)))
        if n > 1:
            return min(MAX_EDITS, n), t.replace(m.group(0), " " + m.group(2) + " ")
    return None, t


_ADJ = [
    (r"\b(big|large|huge|giant)( \w+)? (captions?|subtitles?|subs|text|font|zooms?)\b", r"\3 bigger"),
    (r"\b(small|tiny|little)( \w+)? (captions?|subtitles?|subs|text|font|zooms?)\b", r"\3 smaller"),
    (r"\b(captions?|subtitles?|subs|text|font) (big|large|huge)\b", r"\1 bigger"),
    (r"\b(lots of|plenty of|loads of|tons of) (zooms?|memes?|sound effects?|sfx)\b", r"more \2"),
    (r"\b(fewer|few) (zooms?|memes?|sound effects?|sfx)\b", r"less \2"),
]


def _plain(c: str) -> str:
    """Guidance says "big captions"; the polish grammar knows "captions bigger"."""
    for pat, rep in _ADJ:
        c = re.sub(pat, rep, c)
    return c


def _style_clause(c: str) -> bool:
    """A clause the polish grammar reads as a change to captions, zooms, music, sfx, media or colour."""
    from polish.grammar import parse

    if not _STYLE_WORDS.search(c):
        return False
    intents = parse(c)
    return bool(intents) and all(i.target != "footage" or i.action == "cut_pauses" for i in intents)


def _style_chip(c: str) -> Chip:
    t = c.lower()
    for kind, icon, pat in (
        ("caption", "type", r"captions?|subtitles?|subs|text|font"),
        ("zoom", "zoom", r"zoom|punch"),
        ("music", "music", r"music|song|bgm"),
        ("sfx", "sfx", r"sfx|sound"),
        ("media", "image", r"meme|image|picture|photo|insert|gif|sticker|b-?roll"),
    ):
        if re.search(pat, t):
            return Chip(kind, icon, _sentence(c))
    return Chip("clip", "layers", _sentence(c))


def _sentence(c: str) -> str:
    c = re.sub(r"\s+", " ", c).strip()
    return (c[:1].upper() + c[1:])[:48] if c else c


def _which(t: str) -> tuple[str | None, str | None, str]:
    """(search words, chip label, the text without it)."""
    for i, pat in enumerate(_WHICH):
        if m := re.search(pat, t):
            q = m.group("q").split("|")[0]
            q = re.split(r"\b(?:in|as|for) (?:a |an )?(?:short|reel|tiktok|video|clip)\b", q)[0].strip(" ,.")
            if not re.findall(r"[a-z']{3,}", q):
                continue
            said = re.sub(r"\bi\b", "I", q)
            if i == 3:
                label = f"The {said} part"
            elif i == 2:
                label = f"About {said}"
            else:
                kw = re.search(r"\b(where|when|whenever|that|about|with|of)\b", m.group(0))
                word = kw.group(1) if kw and kw.group(1) in ("where", "when", "whenever") else "where"
                label = f"{word.capitalize()} {said}"
            return q, label[:48], t.replace(m.group(0).split("|")[0], " ")
    return None, None, t


def _to_find(asks: Sequence[Essential], rest: str) -> list[Essential]:
    """In hours of footage, "only the part where I win" says what to look for, and so does "cut the part where I win"
    when that's the whole message. In a clip, or once a part was picked, they are cuts."""
    bare = len(asks) == 1 and not rest and re.match(r"(?:(?:please|can you|pls|just) )*cut (?!out\b)", asks[0].said)
    return [e for e in asks if e.about and (e.kind == "keep" or bare and e.kind == "cut")]


def understand(guidance: str, *, style_aspect: str | None = None, long: bool = False) -> Understanding:
    """What the sentence asks for. `style_aspect`: the chosen style's, for the format chip. `long`: it's about more
    footage than an edit is long, so a part has to be found in it first."""
    from chat.wording import named
    from polish.essentials import is_look, read
    from styles.include import without_asks

    text = re.sub(r"\s+", " ", (guidance or "").strip())[:MAX_GUIDANCE]
    u = Understanding()
    lowered = text.lower().replace("’", "'")
    essential = read(lowered, named)
    find = _to_find(essential.asks, essential.rest) if long else []
    u.cuts = [e for e in essential.asks if e.kind != "add" and e not in find]
    u.kept = essential.kept
    u.style = [e.said for e in essential.asks if e.kind == "add"]
    u.asked = ", ".join(x for x in (*u.style, essential.rest) if x)
    lowered = ", ".join([*([essential.rest] if essential.rest else []), *(e.whole for e in find)])
    rest: list[str] = []
    for clause in _clauses(lowered):
        if _style_clause(_plain(clause)) or is_look(clause):
            u.style.append(_plain(clause))
            continue
        rest.append(clause)
    body = " | ".join(rest)
    u.length_s, body = _length(without_asks(body))
    n, body = _count(body)
    u.count = n or 1
    for fmt, pat in FORMATS:
        if re.search(pat, body):
            u.format = fmt
            break
    u.which, which_label, body = _which(body)
    if u.which is None:  # what's left after the known words: a description, if it has some substance
        for _fmt, pat in FORMATS:
            body = re.sub(pat, " ", body)
        left = re.sub(r"[^a-z' ]", " ", _FILLER.sub(" ", body))
        which_label = None
        words = [w for w in left.split() if len(w) > 2]
        styleish = [w for w in words if _STYLE_WORDS.search(w) or w in ("lots", "more", "less", "fewer", "plenty")]
        # one word is enough when it's plainly the part: "a short of the raid"
        named = len(words) == 1 and re.search(rf"\b(?:of|from) (?:the|my|our|that) {re.escape(words[0])}\b", lowered)
        if named and not styleish:
            u.which = words[0]
            which_label = f"The {words[0]}"
        elif len(words) >= 2 and len(styleish) * 2 < len(words):
            u.which = " ".join(words)
            which_label = _sentence(re.sub(r"\bi\b", "I", u.which))
        elif words:
            u.unread.append(" ".join(words))
    style_fmt = ASPECT_FORMAT.get(style_aspect or "", None)
    fmt = style_fmt or u.format
    if u.format and style_fmt and u.format != style_fmt:
        u.notes.append(
            f"This style makes {_SHAPE[style_fmt]} videos. "
            f"For a {_SHAPE[u.format]} one, pick another style or No style."
        )
    if fmt:
        u.chips.append(Chip("clip", "film", FORMAT_LABEL[fmt]))
    if u.count > 1:
        u.chips.append(Chip("clip", "layers", f"{u.count} edits"))
    if u.length_s:
        u.chips.append(Chip("range", "clock", _dur(u.length_s)))
    if u.which:
        u.chips.append(Chip("range", "search", which_label or _sentence(u.which)))
    elif not u.chips or (len(u.chips) == 1 and fmt):
        u.chips.append(Chip("range", "search", "The best moment"))
    u.chips += [Chip("clip", "layers", _sentence(e.said)) for e in u.cuts]
    u.chips += [_style_chip(c) for c in u.style]
    return u


def _dur(s: float) -> str:
    if s < 90:
        return f"About {round(s)} s"
    return f"About {round(s / 60)} min"


# ------------------------------------------------------------------ finding the part


@dataclass
class Moment:
    start: float
    end: float
    label: str
    candidate: int | None = None  # rank among detected candidates, when it is one
    source: int = 0  # which footage (an index into the job's videos)
    score: float = 0.0
    picked: float | None = None  # where the clip that was picked starts, when it was one

    def to_json(self) -> dict[str, Any]:
        at = {"start": round(self.start, 2), "end": round(self.end, 2), "label": self.label}
        return at if self.picked is None else {**at, "picked": self.picked}


def _clamp(a: float, b: float, length: float | None, duration: float, *, short: bool) -> tuple[float, float]:
    """Fit a window to the asked length (around its middle), or to the short defaults."""
    if length:
        want = min(duration, length * TRIM_ALLOWANCE)
    elif short:
        lo, hi = SHORT_DEFAULT_S
        want = min(max(b - a, lo), hi * TRIM_ALLOWANCE)
    else:
        return max(0.0, a), min(duration, b)
    mid = (a + b) / 2
    s = max(0.0, min(mid - want / 2, duration - want))
    return s, min(duration, s + want)


def picked_moments(
    picked: list[dict[str, Any]], readable: list[str], durations: list[float], length_s: float | None
) -> list[Moment]:
    """The clips someone picked, as they are, or around their middle when a length was asked for ("15 seconds each")."""
    out: list[Moment] = []
    for w in picked:
        if w["footage"] not in readable:
            continue
        vi = readable.index(w["footage"])
        start, end = float(w["start"]), min(float(w["end"]), durations[vi])
        a, b = _clamp(start, end, length_s, durations[vi], short=False) if length_s else (start, end)
        out.append(Moment(a, b, str(w["title"]), source=vi, picked=start))
    return out


def whole(u: Understanding, durations: Sequence[float]) -> bool:
    """Clips to edit as they are: there's nothing to look for in them."""
    return bool(durations) and max(durations) <= WHOLE_S and not u.which and not u.length_s


def find_moments(views: Any, u: Understanding, fmt: str) -> tuple[list[Moment], list[Moment]]:
    """(the moments to edit, other matches to offer), from one VOD or several (a folder). Shorts come from
    the detected candidates, steered by the description; long-form from segments. Across VODs, the
    description is matched on one shared scale (`segments.find_many`) and candidates by their score (each
    is a sum of z-scores within its own VOD, so "how much this stands out in its stream")."""
    from . import segments as seg
    from .find import find_candidates

    vs: list[Any] = list(views) if isinstance(views, list | tuple) else [views]  # pyright: ignore[reportUnknownArgumentType]
    short = fmt != "long"
    durs = [float(v.duration) for v in vs]
    from media.links import clip_title

    # each clip that was linked gets its own edit; of a folder of short videos, only as many as were asked for
    if whole(u, durs) and (len(vs) <= u.count or all(clip_title(str(v.manifest["vod"]["path"])) for v in vs)):
        return [Moment(0.0, d, "", source=vi) for vi, d in enumerate(durs)], []
    hits: list[dict[str, Any]] = []
    if u.which:
        try:
            hits = seg.find_many(vs, u.which, limit=max(3, u.count + 2) * (1 if len(vs) == 1 else 2))
        except (FileNotFoundError, ValueError) as err:
            log.info("find by description failed", extra={"error": str(err)})
    cands: dict[int, list[Any]] = {}

    def cands_of(vi: int) -> list[Any]:
        if vi not in cands:
            cands[vi] = find_candidates(vs[vi], k=30)
        return cands[vi]

    if not short:
        pool: list[tuple[int, dict[str, Any]]] = [(int(h["view"]), h) for h in hits]
        if not pool:
            for vi, v in enumerate(vs):
                found = seg.detected(v) or [{"start": 0.0, "end": durs[vi], "title": "The whole video"}]
                if len(vs) > 1:  # rank parts across VODs by how much happens in them
                    for h in found:
                        a, b = float(h["start"]), float(h["end"])
                        h["score"] = sum(c.score for c in cands_of(vi) if c.start < b and c.end > a)
                pool += [(vi, h) for h in found]
            if len(vs) > 1:
                pool.sort(key=lambda x: -float(x[1].get("score", 0.0)))
        moments = [
            Moment(*_clamp(float(h["start"]), float(h["end"]), u.length_s, durs[vi], short=False),
                   str(h.get("title") or ""), source=vi)
            for vi, h in pool
        ]  # fmt: skip
        return moments[: u.count], moments[u.count : u.count + 2]
    picked: list[Moment] = []
    if hits:
        for h in hits:  # the strongest candidate inside each found part, else a window around the hit
            vi = int(h["view"])
            a, b = float(h["start"]), float(h["end"])
            inside = [c for c in cands_of(vi) if c.start < b and c.end > a]
            if inside:
                c = max(inside, key=lambda c: c.score)
                st, en = _clamp(c.start, c.end, u.length_s, durs[vi], short=True)
                label = c.snippet[:60] or str(h.get("title") or "")
                picked.append(Moment(st, en, label, c.rank if not u.length_s else None, source=vi, score=c.score))
            else:
                t = float(h.get("hit", a))
                st, en = _clamp(t - 10, t + 20, u.length_s, durs[vi], short=True)
                picked.append(Moment(st, en, str(h.get("snippet") or h.get("title") or "")[:60], source=vi))
    else:
        every = [(vi, c) for vi in range(len(vs)) for c in cands_of(vi)]
        every.sort(key=lambda x: -float(x[1].score))  # one VOD: the candidates' own rank order
        for vi, c in every:
            st, en = _clamp(c.start, c.end, u.length_s, durs[vi], short=True)
            picked.append(Moment(st, en, c.snippet[:60], c.rank if not u.length_s else None, source=vi, score=c.score))
    distinct: list[Moment] = []
    for m in picked:
        if all(m.source != o.source or m.end <= o.start or m.start >= o.end for o in distinct):
            distinct.append(m)
    if not distinct and durs and max(durs) <= WHOLE_S:  # nothing stands out in a clip: then it's all of it
        distinct = [Moment(0.0, d, "", source=vi) for vi, d in enumerate(durs)]
    return distinct[: u.count], distinct[u.count : u.count + 2]


# ------------------------------------------------------------------ the job


class Eta:
    """Seconds left for a whole edit: reading goes at its own measured rate, and each edit after it is
    planned at `BUILD_S` until the first one shows its real rate. None until there's enough to go on."""

    BUILD_S = 45.0  # one short, found to checked: 12 s (FFmpeg) to 110 s (Resolve launched) in ADR 0015

    def __init__(self, held: Callable[[], float]) -> None:
        self._held = held  # seconds the job was paused, which say nothing about its speed
        self.edits = 1
        self._phase = ""
        self._t0 = 0.0

    def left(self, phase: str, frac: float) -> float | None:
        now = time.monotonic() - self._held()
        if phase != self._phase:
            self._phase, self._t0 = phase, now
        rest = self.edits * self.BUILD_S if phase == "index" else 0.0
        rate = eta_from_rate(now - self._t0, frac)
        if rate is None:
            return rest * (1 - frac) if phase == "build" else None
        return round(rate + rest, 1)


VIDEO_EXT = (".mp4", ".mov", ".mkv", ".flv", ".ts", ".m4v", ".webm")


def footage_info(path: str, index_root: Path) -> dict[str, Any]:
    """What the Footage step shows for a chosen file: its length, size and whether it's indexed already
    (so a second edit of the same VOD says "Indexed" and starts in a minute, not twenty)."""
    from index.vod import probe, vod_hash

    f = Path(path).expanduser()
    if not f.is_file() or f.suffix.lower() not in VIDEO_EXT:
        raise ValueError("choose a video file for the footage")
    out: dict[str, Any] = {"path": str(f.resolve()), "name": f.name, "duration_s": None, "height": None}
    try:
        info = probe(f)
        out |= {"duration_s": round(info.duration_s, 2), "height": info.height}
        h = info.hash
    except Exception as e:  # unreadable or no video stream: the job will say so; the step just shows less
        log.info("footage probe failed", extra={"path": str(f), "error": str(e)})
        h = vod_hash(f)
    out["indexed"] = (index_root / h / "manifest.json").is_file()
    return out


def footage_list(path: str, index_root: Path, *, exclude: Sequence[Path] = ()) -> dict[str, Any]:
    """The Footage step's list for a chosen file or folder. A folder gives its videos and those one level
    down (OBS and Twitch downloads keep them flat or by date), newest first, at most MAX_FOOTAGE; never
    this app's own folders (renders, the library, styles, the data folder), so picking ~/Movies is safe."""
    f = Path(path).expanduser()
    if not f.is_dir():
        return {"folder": None, "videos": [footage_info(str(f), index_root)], "more": 0}
    skip = [x.expanduser().resolve() for x in exclude]

    def ours(d: Path) -> bool:
        r = d.resolve()
        return any(r == x or x in r.parents for x in skip)

    found: list[Path] = []
    for d in [f, *sorted(x for x in f.iterdir() if x.is_dir() and not x.name.startswith("."))]:
        if ours(d):
            continue
        found += [
            v
            for v in d.iterdir()
            if v.is_file()
            and v.suffix.lower() in VIDEO_EXT
            and not v.name.startswith(".")
            and not (v.is_symlink() and ours(v))  # a link to one of this app's own videos
        ]
    found.sort(key=lambda v: v.stat().st_mtime, reverse=True)
    return {
        "folder": str(f.resolve()),
        "videos": [footage_info(str(v), index_root) for v in found[:MAX_FOOTAGE]],
        "more": max(0, len(found) - MAX_FOOTAGE),
    }


def validate(p: dict[str, Any], known_styles: Sequence[str]) -> dict[str, Any]:
    raw_footage: Any = p.get("footage")
    given: list[Any] = list(raw_footage) if isinstance(raw_footage, list) else [raw_footage]  # pyright: ignore[reportUnknownArgumentType]
    footage: list[str] = []
    for x in given:
        f = Path(str(x or "")).expanduser()
        if not f.is_file() or f.suffix.lower() not in VIDEO_EXT:
            raise ValueError(f"choose video files for the footage ({f.name or 'nothing chosen'} isn't one)")
        footage.append(str(f.resolve()))
    footage = list(dict.fromkeys(footage))
    if len(footage) > MAX_FOOTAGE:
        raise ValueError(f"an edit looks through at most {MAX_FOOTAGE} videos at once")
    out: dict[str, Any] = {"footage": footage, "guidance": str(p.get("guidance") or "")[:MAX_GUIDANCE]}
    raw: list[Any] = list(p.get("refs") or [])
    from styles.store import PresetStore

    # checked here, not in the job: a bad link fails now, before a half-made style exists
    refs = list(dict.fromkeys(PresetStore.check_ref(str(x))["value"] for x in raw if str(x).strip()))
    if refs:
        if len(refs) > 50:
            raise ValueError("a style learns from at most 50 references")
        name = str(p.get("style_name") or "").strip()
        if not name:
            raise ValueError("name the new style")
        out |= {"refs": refs, "style_name": name[:60]}
    elif p.get("style"):
        if str(p["style"]) not in known_styles:
            raise ValueError("there's no style with that id")
        out["style"] = str(p["style"])
    else:
        out["style"] = None  # "No style": the words decide, on top of the format's built-in defaults
    if p.get("twitch_vod"):
        from twitch.helix import parse_vod_id

        if len(footage) != 1:
            raise ValueError("a Twitch link belongs to one video")
        out["twitch_vod"] = parse_vod_id(str(p["twitch_vod"]))
    if p.get("chat_path"):
        if len(footage) != 1:
            raise ValueError("a saved chat belongs to one video")
        out["chat_path"] = str(p["chat_path"])
    if p.get("window") is not None:
        w = p["window"]
        if not (isinstance(w, list) and len(w) == 2 and all(isinstance(x, int | float) for x in w) and w[0] < w[1]):  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
            raise ValueError("window must be [start_s, end_s]")
        out["window"] = [float(w[0]), float(w[1])]  # pyright: ignore[reportUnknownArgumentType]
        if len(footage) != 1:
            raise ValueError("a picked part needs exactly one video")
        out["fit"] = bool(p.get("fit"))
    if p.get("windows") is not None:
        out["windows"] = _picked(p["windows"], footage)
    target = str(p.get("target") or "auto")
    if target not in ("auto", "resolve", "ffmpeg"):
        raise ValueError("target must be auto, resolve or ffmpeg")
    out["target"] = target
    return out


def _picked(raw: Any, footage: list[str]) -> list[dict[str, Any]]:
    """Clips picked from a list: each one's video, its part and its title."""
    if not isinstance(raw, list) or not raw or len(raw) > MAX_PICKED:  # pyright: ignore[reportUnknownArgumentType]
        raise ValueError(f"pick between 1 and {MAX_PICKED} clips")
    out: list[dict[str, Any]] = []
    rows: list[Any] = list(raw)  # pyright: ignore[reportUnknownArgumentType]
    for w in rows:
        path = str(Path(str(w.get("footage") or "")).expanduser().resolve())
        a, b = float(w["start"]), float(w["end"])
        if path not in footage or not 0 <= a < b:
            raise ValueError("a picked clip needs its video, a start and an end")
        out.append({"footage": path, "start": a, "end": b, "title": str(w.get("title") or "")[:80]})
    return out


def read_videos(
    paths: list[str], *, root: Path, light: bool, about: Mapping[str, Any], report: Callable[[int, str, float], None]
) -> tuple[list[str], list[dict[str, str]]]:
    """Read each video, or the part of it that's enough to find moments (`light`). (those that could be read,
    those that couldn't and why). `about`: the job's params, for the stream's page and its saved chat.
    `report`: (which video, stage, how far)."""
    from .api import index_params, run_index
    from .worker import Cancelled

    readable: list[str] = []
    unreadable: list[dict[str, str]] = []
    for k, f in enumerate(paths):
        try:
            run_index(
                index_params(f, twitch_vod=about.get("twitch_vod"), chat_path=about.get("chat_path"), root=root),
                lambda s, fr, _eta=None, k=k: report(k, s, fr),
                root=root / "index",
                only=LIGHT_STAGES if light else None,
            )
            readable.append(f)
        except (InvalidTransition, Cancelled):  # the job itself is gone, not the file
            raise
        except Exception as err:  # one bad file in a folder doesn't stop the rest
            if len(paths) == 1:
                raise
            log.warning("footage unreadable", extra={"path": f, "error": str(err)})
            unreadable.append({"path": f, "why": str(err)[:200]})
    if not readable:
        raise ValueError("couldn't read any of those videos")
    return readable, unreadable


def run_edit(
    ctx: Any,
    *,
    engine: Any,
    settings: Any,
    polish: Callable[[], Any],
    resolve_running: Callable[[], bool],
) -> dict[str, Any]:
    """The `edit` job. `polish`: () -> PolishService, for style changes."""
    from ai.router import Router
    from styles.learn import learn
    from styles.store import PresetStore

    from .api import index_params, run_index
    from .build import build, plan_target
    from .media_api import make_finder
    from .settings import ai_config
    from .worker import Cancelled

    p = ctx.job.params

    def held() -> float:
        return float(getattr(ctx, "held_s", 0.0))

    began = time.monotonic()  # doesn't count the Mac's sleep
    eta = Eta(held)
    store = PresetStore(settings.folder("styles"))
    router = Router(ai_config(engine.root))
    refs: list[str] = list(p.get("refs") or [])
    span_learn = 0.3 if refs else 0.0

    def stage(name: str, a: float, b: float) -> Callable[[str, float], None]:
        # "edit:build:check": the panel's Stages read the part after "edit:" (and "check" for the last step)
        def report(sub: str, f: float) -> None:
            f = max(0.0, min(1.0, f))
            overall = min(0.99, a + (b - a) * f)
            lo, hi = phases.get(name, (a, b))
            ctx.progress(
                f"edit:{name}:{sub}" if sub else f"edit:{name}",
                overall,
                eta.left(name, (overall - lo) / max(0.01, hi - lo)),
            )

        return report

    phases = {"index": (span_learn, span_learn + 0.45), "build": (span_learn + 0.5, 0.99)}

    # 1. the style
    if refs:
        pre = understand(str(p.get("guidance") or ""))
        base = FORMAT_PRESET.get(pre.format or "", "shorts_9x16")
        slug = str(store.create(str(p["style_name"]), base=base)["slug"])
        for r in refs:
            store.add_ref(slug, r)
        report = stage("learn", 0.0, span_learn)
        learn(store, slug, engine.root / "references", progress=lambda s, f: report(s, f), router=router)
    elif p.get("style"):
        slug = str(p["style"])
    else:
        slug = FORMAT_PRESET[understand(str(p.get("guidance") or "")).format or "short"]
    plain = not refs and not p.get("style")
    pack = store.pack(slug)
    aspect = str(pack.format.aspect)
    u = understand(str(p.get("guidance") or ""), style_aspect=None if plain else aspect)
    picked: list[dict[str, Any]] = list(p.get("windows") or [])
    eta.edits = len(picked) or u.count

    # 2. the footage: one video is indexed fully; several get a light read first (enough to find the part)
    raw_footage: Any = p["footage"]
    paths: list[str] = list(raw_footage) if isinstance(raw_footage, list) else [str(raw_footage)]  # pyright: ignore[reportUnknownArgumentType]
    light = len(paths) > 1
    a_idx, b_idx = span_learn, span_learn + 0.45

    def reading(k: int, s: str, fr: float) -> None:
        step = (b_idx - a_idx) / len(paths)
        stage("index", a_idx + step * k, a_idx + step * (k + 1))(f"{k + 1}/{len(paths)}:{s}", fr)

    readable, unreadable = read_videos(paths, root=engine.root, light=light, about=p, report=reading)
    views = [engine.view(f) for f in readable]
    if not p.get("window") and not picked and max((float(v.duration) for v in views), default=0.0) > LONG_S:
        u = understand(str(p.get("guidance") or ""), style_aspect=None if plain else aspect, long=True)

    # 3. the part
    ctx.progress("edit:find", span_learn + 0.46)
    fmt = ASPECT_FORMAT.get(aspect or "", u.format or "short")
    if p.get("window"):
        w = p["window"]
        a, b = float(w[0]), float(w[1])
        if p.get("fit") and u.length_s:  # "make it 30 seconds": the same moment, in another length
            a, b = _clamp(a, b, u.length_s, float(views[0].duration), short=False)
        moments, others = [Moment(a, b, "the part you picked")], []
    elif picked:
        moments = picked_moments(picked, readable, [float(v.duration) for v in views], u.length_s)
        others: list[Moment] = []
    else:
        moments, others = find_moments(views, u, fmt)
    if not moments:
        raise ValueError("couldn't find a moment to edit in " + ("those videos" if light else "that video"))

    # 4–6. finish indexing the videos picked, then build, style changes, render and check
    running = resolve_running()
    target = where_to_build(str(p.get("target", "auto")), settings.get()["resolve"], running)
    resolve, render_with = plan_target(target, running)

    adjust = includes(settings, store, u.asked)
    deliverables: list[dict[str, Any]] = []
    a0 = span_learn + 0.5
    ready: set[int] = set() if light else set(range(len(views)))

    def make(k: int, m: Moment) -> None:
        lo = a0 + (0.99 - a0) * k / len(moments)
        hi = a0 + (0.99 - a0) * (k + 1) / len(moments)
        report = stage("build", lo, hi)
        base = 0.0
        if m.source not in ready:
            base = 0.4
            run_index(
                index_params(readable[m.source], root=engine.root),
                lambda s, fr, _eta=None, report=report: report("prepare", 0.4 * fr),
                root=engine.root / "index",
            )
            views[m.source] = engine.view(readable[m.source])
            ready.add(m.source)
        view = views[m.source]
        restyle = bool(u.style or u.cuts)
        results = build(
            view,
            presets=[slug],
            label=None if m.candidate else {"title": m.label if picked and m.label else title_for(view, m)},
            window=None if m.candidate else (m.start, m.end),
            tag="" if m.picked is None else f"{m.picked:.0f}s",  # two clips can have the same title
            candidate=m.candidate,
            styles_dir=settings.folder("styles"),
            library=settings.folder("library"),
            use_ai=True,
            edits_root=engine.root / "edits",
            renders_root=settings.folder("renders"),
            job=f"edit_{str(view.manifest['vod']['hash'])[:8]}",
            render=not restyle,
            resolve=resolve and not restyle,
            render_with=render_with,
            launch=target == "resolve",
            router=router,
            progress=lambda s, f, report=report, base=base, scale=(1 - base) * (0.6 if restyle else 1.0): report(
                s, base + f * scale
            ),
            check=True,
            media=lambda: make_finder(settings, engine.root),
            adjust=adjust,
        )
        for r in results:
            d = _deliverable(r)
            if restyle:
                report("restyle", base + (1 - base) * 0.65)
                d |= restyle_and_render(polish(), r, u, settings, store, slug, adjust)
                if resolve:
                    report("resolve", base + (1 - base) * 0.9)
                    d |= timeline_of(polish(), d, settings, launch=target == "resolve")
            if plain and d.get("style"):  # nothing was picked, so there's nothing to match or score
                d["style"] = {k: v for k, v in d["style"].items() if k in ("measured", "issues", "warnings")}
            d["moment"] = m.to_json()
            d["footage"] = readable[m.source]
            deliverables.append(d)

    failed: list[dict[str, str]] = []
    for k, m in enumerate(moments):
        try:
            make(k, m)
        except (InvalidTransition, Cancelled):
            raise
        except Exception as err:  # one of several picked clips doesn't take the others with it
            if len(picked) < 2 or (k == len(moments) - 1 and not deliverables):
                raise
            log.warning("picked clip failed", extra={"error": str(err)})
            failed.append({"title": m.label, "why": str(err)[:200]})
    return {
        "took_s": round(time.monotonic() - began - held(), 1),
        "style": None if plain else slug,
        "style_name": None if plain else pack.name,
        "understood": u.to_json(),
        "deliverables": deliverables,
        "alternatives": [o.to_json() | {"footage": readable[o.source]} for o in others],
        "target": "resolve" if resolve else "ffmpeg",
        "searched": len(readable),
        "unreadable": unreadable,
        "failed": failed,
    }


def open_in_resolve(ctx: Any, *, svc: Any, renders: Path, app: Any = None) -> dict[str, Any]:
    """The `edit.resolve` job: put an edit rendered to a file into the project open in Resolve (Resolve must
    be open: "Open in Resolve" is for watching it there, so it never launches Resolve headless). A timeline
    already in the project is switched to, not built twice. `version`: which one; the current one without it."""
    from compile.resolve import compile_resolve

    job, deliv = str(ctx.job.params["job"]), str(ctx.job.params["deliverable"])
    version = int(ctx.job.params.get("version") or svc.store.current(job, deliv) or 0)
    if version not in svc.store.versions(job, deliv):
        raise ValueError("there's no edit with that id")
    ir = svc.store.load(job, deliv, version)
    if app is None:
        from resolve_api import ResolveApp, try_connect

        raw = try_connect()
        if raw is None:
            raise RuntimeError("open DaVinci Resolve first, then try again")
        app = ResolveApp(raw)
    proj = app.current_project()
    if proj is None:
        raise RuntimeError("open a project in DaVinci Resolve first")
    tl = proj.timeline(ir.timeline.name)
    if tl is None:
        ctx.progress("edit:resolve", 0.1)
        map_path = svc.store.root / job / deliv / f"v{version}.map.json"
        work = renders / job / ".work" / f"{ir.timeline.name}_resolve"
        compile_resolve(ir, proj, work_dir=work, map_path=map_path,
                        progress=lambda _s, f: ctx.progress("edit:resolve", 0.1 + 0.85 * f))  # fmt: skip
        tl = proj.timeline(ir.timeline.name)
    if tl is not None:
        proj.set_current(tl)
    app.save_project()
    return {"job": job, "deliverable": deliv, "version": version, "timeline": ir.timeline.name}


def render_version(ctx: Any, *, svc: Any, renders: Path) -> dict[str, Any]:
    """The `edit.render` job: a video of a version that has none (a change made in Resolve only has a timeline)."""
    from compile.ffmpeg import compile_ffmpeg

    from .build import write_credits

    job, deliv, version = (ctx.job.params[k] for k in ("job", "deliverable", "version"))
    ir = svc.store.load(job, deliv, int(version))
    video = renders / ir.job / f"{ir.timeline.name}.mp4"
    if not video.is_file():
        ctx.progress("render", 0.1)
        compile_ffmpeg(ir, video, work_dir=renders / job / ".work" / f"{deliv}_render" / ir.timeline.name)
    write_credits(ir, video)  # also for a video that was there: stopped right after it, there's no file yet
    ctx.progress("render", 1.0)
    return {"job": job, "deliverable": deliv, "version": int(version), "video": str(video)}


def title_for(view: Any, m: Moment) -> str:
    """A title when the on-device labeller didn't run (a window, not a candidate): the moment's first full
    sentence, short. A Twitch clip has a title already. The panel lets you rename it."""
    from media.links import clip_title

    if named := clip_title(str(view.manifest["vod"]["path"])):
        return named
    segs: list[Any] = view.read_json("transcript.json")["segments"]
    for a, b, text in segs:
        t = re.sub(r"\s+", " ", str(text)).strip()
        if float(b) > m.start and float(a) < m.end and len(t.split()) >= 3:
            t = re.split(r"(?<=[.!?])\s", t)[0].rstrip(".!?,")
            t = t[:1].upper() + t[1:]
            return t if len(t) <= 60 else t[:60].rsplit(" ", 1)[0].rstrip(",;:") + "…"
    return m.label[:60] or "Edit"


def where_to_build(target: str, how: Mapping[str, bool], running: bool) -> str:
    """ "auto" means what Settings says: whether edits open in Resolve when it's running, and whether it's started for
    them when it isn't. Anything else was asked for."""
    if target != "auto":
        return target
    if running:
        return "auto" if how["open_edits"] else "ffmpeg"
    return "resolve" if how["build_anyway"] else "auto"


def includes(settings: Any, store: Any, guidance: str = "") -> Any:
    """What an edit includes: what the words ask for, then the style. A built-in style follows Settings, and a style of
    their own has the same switches inside it."""
    from styles.include import with_include

    def adjust(style: Any) -> Any:
        return with_include(style, settings.get()["include"] if store.is_builtin(style.slug) else {}, guidance)

    return adjust


def _deliverable(r: Any) -> dict[str, Any]:
    from .panel_api import style_summary

    rs: dict[str, Any] = r.summary.get("resolve") or {}
    meta: dict[str, Any] = r.summary.get("label") or {}
    pictures: dict[str, Any] = r.summary.get("inserts") or {}
    return {
        "name": r.deliverable,
        "job": r.ir_path.parent.parent.name,
        "video": str(r.video) if r.video else None,
        "ir": str(r.ir_path),
        "timeline": rs.get("timeline"),
        "duration_s": r.summary.get("duration_s"),
        "resolve_closed": bool(r.summary.get("resolve_closed")),
        "title": meta.get("title"),
        "window": [round(r.window[0], 2), round(r.window[1], 2)],
        "style": style_summary(r.summary.get("check")),
        # places a picture was needed and none was found: {id, query, line, start_s}
        "slots": pictures.get("slots") or [],
        "credits": pictures.get("credits") or [],  # who made them, where they have to be named
    }


def timeline_of(svc: Any, d: Mapping[str, Any], settings: Any, *, launch: bool) -> dict[str, Any]:
    """The finished version as a timeline too, when edits open in Resolve. Its video is there already, so nothing is
    lost if Resolve closes."""
    from .build import resolve_gone, to_resolve
    from .worker import Cancelled

    ir = svc.store.load(d["job"], d["name"], d["version"])
    map_path = svc.store.root / ir.job / str(d["name"]) / f"v{ir.version}.map.json"
    work = settings.folder("renders") / ir.job / ".work" / f"{ir.timeline.name}_resolve"
    try:
        built, _launched = to_resolve(ir, None, work, map_path, None, launch=launch)
    except (Cancelled, InvalidTransition):
        raise
    except Exception as err:
        if not resolve_gone(err):
            raise
        log.warning("resolve closed during a build", extra={"error": str(err)})
        return {"resolve_closed": True}
    return {"timeline": built.to_json().get("timeline")}


def restyle_and_render(
    svc: Any, r: Any, u: Understanding, settings: Any, store: Any, slug: str, adjust: Any = None
) -> dict[str, Any]:
    """Make the cuts the guidance asks for, and its style changes to the whole edit, through polish. Then render and
    check that version. A change that can't be made is reported, not fatal: the edit renders as built."""
    from compile.ffmpeg import compile_ffmpeg
    from edit_ir import Span
    from styles.check import check_output, learning_for
    from styles.include import in_edit, only_asks

    from .build import credits, open_slots, write_credits
    from .polish import Selection

    job = r.ir_path.parent.parent.name
    ir = svc.store.load(job, r.deliverable, svc.store.current(job, r.deliverable) or 1)
    sel = Selection(ir.job, r.deliverable, ir.version, Span(0, ir.duration))
    applied: list[str] = []
    skipped: list[dict[str, str]] = []
    if u.cuts:
        applied, skipped = svc.make_cuts(sel, u.cuts, u.kept)
        ir = svc.store.load(job, r.deliverable, svc.store.current(job, r.deliverable) or sel.version)
        sel = Selection(ir.job, r.deliverable, ir.version, Span(0, ir.duration))
    for clause in u.style:
        out = svc.request(sel, clause)
        if out.get("kind") == "plan" and out.get("plan_id"):
            _, ir, _path = svc.save(svc.take(str(out["plan_id"])))
            sel = Selection(ir.job, r.deliverable, ir.version, Span(0, ir.duration))
            applied.append(clause)
        elif (kinds := only_asks(clause)) and kinds <= in_edit(ir):  # "put memes in it": it was built with them
            applied.append(clause)
        else:  # polish's own words: "There's no music in this range." (already so) or a question
            skipped.append({"ask": clause, "why": str(out.get("text") or out.get("question") or "")})
    renders: Path = settings.folder("renders")
    video = renders / ir.job / f"{ir.timeline.name}.mp4"
    compile_ffmpeg(ir, video, work_dir=renders / ir.job / ".work" / ir.timeline.name)
    write_credits(ir, video)
    style = adjust(store.pack(slug)) if adjust else store.pack(slug)
    check = check_output(video, ir, style, learning_for(store.folder(slug)), renders / ".checks")
    from .panel_api import style_summary

    return {
        "video": str(video),
        "version": ir.version,
        "style": style_summary({"output": check, "score": check.get("score")}),
        "applied": applied,
        "skipped": skipped,
        "slots": open_slots(ir),  # those of the version that's shown: a change can remove or move one
        "credits": credits(ir),
    }
