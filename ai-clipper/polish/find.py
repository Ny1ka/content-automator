"""Which lines "the part where I talk about food" is, asked of the language model on this Mac.

The model says yes or no for every line, so it can't invent anything, and it's much better at that than at naming a
range (ADR 0049). When there's no model, or it doesn't answer properly, `finder` says so with None and `places` goes by
the words.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING

from .essentials import Finder, Line

if TYPE_CHECKING:
    from ai.router import Router

MAX_LINES = 40  # asked about at once; a longer edit is looked through in stretches
MOST_LINES = 200  # about ten minutes of talking: more would keep the user waiting


def numbered(rows: Sequence[Line]) -> str:
    return "\n".join(f"{i}: {r.text}" for i, r in enumerate(rows, 1))


def runs(answers: Mapping[str, str]) -> list[tuple[int, int]]:
    """{"1": "no", "2": "yes", "3": "yes"} → [(1, 2)], counted from 0."""
    out: list[tuple[int, int]] = []
    for i in sorted(int(k) - 1 for k, v in answers.items() if v == "yes"):
        if out and i == out[-1][1] + 1:
            out[-1] = (out[-1][0], i)
        else:
            out.append((i, i))
    return out


def finder(router: Router) -> Finder:
    from ai.tasks import FIND_LINES

    def find(rows: Sequence[Line], about: str) -> list[tuple[int, int]] | None:
        if len(rows) > MOST_LINES:
            return None
        out: list[tuple[int, int]] = []
        for at in range(0, len(rows), MAX_LINES):
            some = rows[at : at + MAX_LINES]
            r = router.run(FIND_LINES, {"lines": numbered(some), "about": about, "count": len(some)})
            if r.is_fallback:
                return None
            out += [(a + at, b + at) for a, b in runs(r.value.root)]
        return out

    return find
