"""How well the edits people ask for most are read and placed (`polish.essentials`, `polish.places`).

    uv run python -m eval.essential_eval [--heldout] [--show] [--finder rules|MODEL|FILE.jsonl] [--jobs FILE.jsonl]

- right: every edit asked for and nothing else, with cuts taking out the same words (within half a second of speech).
- wrong: something would be done that nobody asked for. That's what matters most here.
- `--finder`: what decides which lines "the part about food" is: the words alone, a model on this Mac (`mlx-community/…`), or answers
  another model gave to `--jobs`, which writes its questions.

The held-out file is for reporting only: it prints totals, never the messages.
"""

from __future__ import annotations

import argparse
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from polish.essentials import Finder, Line, Span, read
from polish.places import Said, joined, places

HERE = Path(__file__).parent
FILES = {False: HERE / "essential_cases.yaml", True: HERE / "essential_cases_heldout.yaml"}
SPEECH_S = 0.6  # how much speech a cut may take too much or too little
_NAMES = {"sfx": "sound", "media": "picture", "mute music": "remove music"}


@dataclass
class Got:
    cuts: list[Span] = field(default_factory=lambda: list[Span]())
    does: set[str] = field(default_factory=lambda: set[str]())
    missing: list[str] = field(default_factory=lambda: list[str]())


def words_of(rows: Sequence[Sequence[Any]]) -> list[Said]:
    """The words of each line, spread over its time by their length."""
    out: list[Said] = []
    for a, b, text in rows:
        ws = str(text).split()
        size = sum(len(w) + 1 for w in ws)
        at = float(a)
        for w in ws:
            took = (float(b) - float(a)) * (len(w) + 1) / size
            out.append(Said(w, at, at + took * 0.98))
            at += took
    return out


def wanted(case: dict[str, Any], end: float) -> Got:
    out = Got()
    for d in case["do"]:
        if m := re.fullmatch(r"(cut|keep) ([\d.]+)-([\d.]+)", d):
            a, b = float(m.group(2)), float(m.group(3))
            out.cuts += [(a, b)] if m.group(1) == "cut" else [(0.0, a), (b, end)]
        elif re.fullmatch(r"cut word: (?:u+[hm]+|er+m*)", d):
            out.does.add("cut fillers")
        elif d != "nothing":
            out.does.add(re.sub(r" at .*", "", d).replace("find:", "find").strip())
    return out


def _changes(text: str, end: float, cuts: list[Span]) -> set[str]:
    """What the other readers make of the rest."""
    from chat.split import split
    from polish.grammar import parse

    out: set[str] = set()
    for a in split(text, end) if text else []:
        for i in parse(a.text) or []:
            if i.target == "footage" and i.action in ("cut", "remove") and a.span:
                cuts.append(a.span)
                continue
            if i.action in ("cut", "cut_pauses", "extend_start", "extend_end"):
                out.add({"cut": "CUT ALL", "cut_pauses": "cut silence"}.get(i.action, i.action))
                continue
            label = f"{i.action} {_NAMES.get(i.target, i.target)}"
            out.add(_NAMES.get(label, label))
    return out


def got(case: dict[str, Any], words: list[Said], end: float, find: Finder | None) -> Got:
    from chat.edits import understand
    from chat.wording import named

    out = Got()
    r = read(str(case["text"]), named)
    for e in r.asks:
        if e.kind == "add":
            out.does.add(f"add {e.about}")
        elif e.kind == "silence":
            out.does.add("cut silence")
        elif e.kind in ("fillers", "swearing"):
            out.does.add(f"cut {e.kind}")
        elif e.kind == "word":
            out.does.add("cut fillers" if re.fullmatch(r"u+[hm]+|er+m*", e.about) else f"cut word: {e.about}")
        else:
            p = places(e, words, end, find)
            out.cuts += p.cuts
            if p.missing:
                out.missing.append(p.missing)
    u = understand(r.rest)
    if u.length_s:
        out.does.add(f"length {u.length_s:g}")
    if u.format:
        said = {"short": "vertical", "long": "wide", "square": "square"}[u.format]
        if re.search(r"vertical|portrait|9 ?[:x] ?16|wide|landscape|horizontal|16 ?[:x] ?9|square|1 ?[:x] ?1|long|tik ?tok|reel|youtube", r.rest):  # fmt: skip
            out.does.add(f"shape {said}")
    if case["where"] == "new" and u.which:
        out.does.add("find")
    out.does |= _changes(", ".join(u.style) if case["where"] == "new" else r.rest, end, out.cuts)
    return out


def _speech(cuts: Sequence[Span], words: Sequence[Said]) -> set[int]:
    """The tenths of a second of speech these cuts take."""
    out: set[int] = set()
    for a, b in joined(cuts, 0.0):
        for w in words:
            out |= {t for t in range(round(w.start * 10), round(w.end * 10)) if a <= t / 10 < b}
    return out


def same_cuts(want: Sequence[Span], have: Sequence[Span], words: Sequence[Said]) -> bool:
    a, b = _speech(want, words), _speech(have, words)
    if not a and not b:
        return bool(want) == bool(have)
    return len(a ^ b) <= SPEECH_S * 10


def _rules(rows: Sequence[Line], about: str) -> list[tuple[int, int]] | None:
    del rows, about
    return None


def question(rows: Sequence[Line], about: str) -> str:
    said = "\n".join(f"{i}: {r.text}" for i, r in enumerate(rows, 1))
    return f"{said}\n\n{about}"


@dataclass
class Score:
    cases: int = 0
    right: int = 0
    wrong: int = 0
    cuts: int = 0
    placed: int = 0
    plain: int = 0  # needed no guess about what a part is about
    plain_right: int = 0
    plain_wrong: int = 0

    def __str__(self) -> str:
        return (f"right {self.right}/{self.cases} ({self.right / self.cases:.0%}), wrong {self.wrong}, "
                f"cuts placed {self.placed}/{self.cuts} ({self.placed / max(1, self.cuts):.0%}); "
                f"without the ones about a topic: right {self.plain_right}/{self.plain}, wrong {self.plain_wrong}")  # fmt: skip


def score(*, heldout: bool, find: Finder | None = None, show: bool = False) -> Score:
    doc = yaml.safe_load(FILES[heldout].read_text())
    s = Score()
    topics: list[str] = []

    def noted(rows: Sequence[Line], about: str) -> list[tuple[int, int]] | None:
        topics.append(about)
        return (find or _rules)(rows, about)

    for c in doc["cases"]:
        rows = doc["transcripts"][c["t"]]
        words, end = words_of(rows), float(rows[-1][1])
        topics.clear()
        want, have = wanted(c, end), got(c, words, end, noted)
        does = {re.sub(r"^find.*", "find", d) for d in want.does}
        placed = same_cuts(want.cuts, have.cuts, words)
        extra = have.does - does
        was = (s.right, s.wrong)
        s.cases += 1
        s.right += placed and does == have.does
        s.wrong += bool(extra) or bool(_speech(have.cuts, words) - _speech([(a - 0.3, b + 0.3) for a, b in want.cuts], words)) and not placed  # fmt: skip
        if not topics:
            s.plain += 1
            s.plain_right += s.right - was[0]
            s.plain_wrong += s.wrong - was[1]
        s.cuts += bool(want.cuts)
        s.placed += bool(want.cuts) and placed
        if show and not heldout and not (placed and does == have.does):
            print(f"{c['id']} [{c['where']}] {c['text']}\n    want {c['do']}\n    got  {sorted(have.does)} "
                  f"{[(round(a, 1), round(b, 1)) for a, b in have.cuts]} missing {have.missing}")  # fmt: skip
    return s


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--heldout", action="store_true")
    ap.add_argument("--show", action="store_true")
    ap.add_argument("--finder", default="rules")
    ap.add_argument("--jobs")
    a = ap.parse_args()
    find: Finder | None = None
    asked: dict[str, str] = {}
    if a.finder.startswith("mlx-community/"):
        from polish.find import finder

        find = finder(_on_this_mac(a.finder))
    elif a.finder != "rules":
        rows = [json.loads(x) for x in Path(a.finder).read_text().splitlines()]
        answers = {str(x["id"]): str(x["text"]) for x in rows}

        def from_file(lines: Sequence[Line], about: str) -> list[tuple[int, int]] | None:
            from polish.find import runs

            said = re.findall(r'"(\d+)"\s*:\s*"(yes|no)"', answers.get(question(lines, about), ""))
            return runs(dict(said)) if said else None

        find = from_file
    if a.jobs:

        def note(lines: Sequence[Line], about: str) -> list[tuple[int, int]] | None:
            q = question(lines, about)
            asked[q] = q
            return None

        find = note
    print(f"{'held-out' if a.heldout else 'practice'}: {score(heldout=a.heldout, find=find, show=a.show)}")
    if a.jobs:
        Path(a.jobs).write_text("".join(json.dumps({"id": q, "lines": q.rsplit("\n\n", 1)[0], "about": q.rsplit("\n\n", 1)[1]}) + "\n" for q in asked))


def _on_this_mac(model: str) -> Any:
    from ai.router import AIConfig, Router

    return Router(AIConfig(order=("tier2",), tier2_model=model))


if __name__ == "__main__":
    main()
