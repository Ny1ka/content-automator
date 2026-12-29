"""How well a change request is split into parts and read (docs/CHAT_UI_SPEC.md §5).

    uv run python -m eval.change_eval [--set dev|dev2|heldout] [--show]

- right: every part and what to do in it, and nothing else.
- found: asks read as meant, at the right place, of all the asks.
- wrong: asks the plan would show that nobody made. Unread ones aren't wrong: the chat says it left them out.
  No model reads them: see eval/results/chat_changes.md.

The held-out set is for reporting only: it prints totals, never the messages.
"""

from __future__ import annotations

import argparse
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import yaml

from chat.split import split
from polish.grammar import parse

HERE = Path(__file__).parent
FILES = {"dev": HERE / "change_cases.yaml", "dev2": HERE / "change_cases_dev2.yaml", "heldout": HERE / "change_cases_heldout.yaml"}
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


def read(text: str) -> tuple[list[Got], int]:
    """(what was read, how many asks weren't)."""
    out: list[Got] = []
    unread = 0
    for a in split(text, LENGTH_S):
        intents = parse(a.text)
        if intents is None:
            unread += 1
            continue
        out += [(a.span or (0.0, LENGTH_S), _plain(i.action, i.target)) for i in intents]
    return out, unread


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
    a = ap.parse_args()
    cases: list[dict[str, Any]] = yaml.safe_load(FILES[a.set].read_text())
    right = asked = found = wrong = unread = 0
    for c in cases:
        want = wanted(c)
        got, n = read(c["text"])
        lost, extra = _missing(want, got), _missing(got, want)
        asked, found, wrong, unread = asked + len(want), found + len(want) - len(lost), wrong + len(extra), unread + n
        right += not lost and not extra
        if a.show and a.set != "heldout" and (lost or extra):
            print(f"{c['id']}: {c['text']}\n   missing {lost}\n   extra {extra}\n   {split(c['text'], LENGTH_S)}")
    print(f"{a.set}: right {right}/{len(cases)} ({right / len(cases):.0%}), found {found}/{asked} "
          f"({found / asked:.0%}), wrong {wrong}, unread {unread}")  # fmt: skip


if __name__ == "__main__":
    main()
