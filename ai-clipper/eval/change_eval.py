"""How well a change request is split into parts and read (docs/CHAT_UI_SPEC.md §5).

    uv run python -m eval.change_eval [--set dev|dev2|heldout|heldout2] [--show] [--rules]

- right: every part and what to do in it, and nothing else.
- found: asks read as meant, at the right place, of all the asks.
- wrong: asks the plan would show that nobody made. Unread ones aren't wrong: the chat says it left them out.
- offered: asks that weren't read as meant, but are one of the buttons under the reply.
- `--rules` leaves `chat/guess.py` out, to see what it adds.

The held-out sets are for reporting only: they print totals, never the messages.
"""

from __future__ import annotations

import argparse
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from chat import split as reading
from chat.split import split
from polish.grammar import parse

HERE = Path(__file__).parent
FILES = {"dev": HERE / "change_cases.yaml", "dev2": HERE / "change_cases_dev2.yaml", "heldout": HERE / "change_cases_heldout.yaml",
         "heldout2": HERE / "change_cases_heldout2.yaml", "dev3": HERE / "change_cases_dev3.yaml",
         "heldout3": HERE / "change_cases_heldout3.yaml"}  # fmt: skip
LENGTH_S = 40.0
NEAR_S = 1.0
_SAME = {"remove footage": "cut footage", "cut any": "cut footage"}
_PICTURE = {"bw", "saturate", "desaturate", "restore_color"}

Got = tuple[tuple[float, float], str]


def _plain(action: str, target: str) -> str:
    if action in _PICTURE:
        return action
    return _SAME.get(f"{action} {target}", f"{action} {target}")


def wanted(case: dict[str, Any]) -> list[Got]:
    out: list[Got] = []
    for p in case["parts"]:
        at = (0.0, LENGTH_S) if p["at"] == "all" else (float(p["at"][0]), float(p["at"][1]))
        out += [(at, _plain(*str(d).split())) for d in p["do"]]
    return out


def read(text: str) -> tuple[list[Got], list[list[Got]]]:
    """(what was read, what's offered for each ask that wasn't)."""

    def got(words: str, span: tuple[float, float] | None) -> list[Got]:
        return [(span or (0.0, LENGTH_S), _plain(i.action, i.target)) for i in parse(words) or []]

    asks = split(text, LENGTH_S)
    unread = [[g for m in a.maybe[:3] for g in got(m, a.span)] for a in asks if parse(a.text) is None]
    return [g for a in asks for g in got(a.text, a.span)], unread


@dataclass
class Score:
    cases: int = 0
    right: int = 0
    asked: int = 0
    found: int = 0
    wrong: int = 0
    unread: int = 0
    offered: int = 0

    def __str__(self) -> str:
        return (f"right {self.right}/{self.cases} ({self.right / self.cases:.0%}), found {self.found}/{self.asked} "
                f"({self.found / self.asked:.0%}), wrong {self.wrong}, unread {self.unread}, offered {self.offered}")  # fmt: skip


def score(name: str, *, show: bool = False) -> Score:
    s = Score()
    for c in yaml.safe_load(FILES[name].read_text()):
        want = wanted(c)
        got, unread = read(c["text"])
        lost, extra = _missing(want, got), _missing(got, want)
        s.cases, s.right = s.cases + 1, s.right + (not lost and not extra)
        s.asked, s.found, s.wrong = s.asked + len(want), s.found + len(want) - len(lost), s.wrong + len(extra)
        s.unread += len(unread)
        s.offered += len(lost) - len(_missing(lost, [g for one in unread for g in one]))
        if show and not name.startswith("heldout") and (lost or extra):
            print(f"{c['id']}: {c['text']}\n   missing {lost}\n   extra {extra}\n   {split(c['text'], LENGTH_S)}")
    return s


def _near(a: Got, b: Got) -> bool:
    return a[1] == b[1] and all(abs(x - y) <= NEAR_S for x, y in zip(a[0], b[0], strict=True))


def _missing(want: Iterable[Got], have: Iterable[Got]) -> list[Got]:
    left, out = list(have), []
    for w in want:
        hit = next((h for h in left if _near(w, h)), None)
        if hit is None:
            out.append(w)
        else:
            left.remove(hit)
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--set", choices=sorted(FILES), default="dev")
    ap.add_argument("--show", action="store_true")
    ap.add_argument("--rules", action="store_true")
    a = ap.parse_args()
    if a.rules:
        reading.SURE = reading.OVERRULE = reading.CHATTER = reading.MAYBE = 2.0
    print(f"{a.set}: {score(a.set, show=a.show)}")


if __name__ == "__main__":
    main()
