"""What a change most likely means when the rules can't tell: "that boom scared me lol" → remove the sound?

A small model that runs in a millisecond on this Mac: word and letter features, one row of weights for each change.
It learned from the phrases in `chat/data/phrases_*.yaml` (`python -m eval.train_guess`). It only says how likely
each change is; `split` decides what to do with that, and the user always sees a plan before anything is made.
"""

from __future__ import annotations

import hashlib
import re
import zlib
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from polish.grammar import COLORS, parse

from .refer import norm
from .wording import in_plain_words, named

DATA = Path(__file__).parent / "data"
MODEL = DATA / "guess.npz"
NOTHING = "none none"
SIZE = 1 << 14

# Each change in the words of the change grammar.
SAYS = {
    "add sfx": "add a sound", "remove sfx": "remove the sound", "quieter sfx": "quieter sound",
    "louder sfx": "louder sound", "earlier sfx": "sound earlier", "later sfx": "sound later",
    "bigger captions": "bigger captions", "smaller captions": "smaller captions", "color captions": "{color} captions",
    "uppercase captions": "uppercase captions", "lowercase captions": "lowercase captions",
    "higher captions": "captions higher", "lower captions": "captions lower", "remove captions": "remove the captions",
    "regenerate captions": "redo the captions", "add zoom": "add a zoom", "remove zoom": "remove the zoom",
    "more zoom": "more zoom", "less zoom": "less zoom", "smooth zoom": "smooth zoom", "punch zoom": "snap zoom",
    "longer zoom": "zoom longer", "shorter zoom": "zoom shorter", "earlier zoom": "zoom earlier",
    "later zoom": "zoom later", "add media": "add a picture", "remove media": "remove the picture",
    "swap media": "swap the picture", "fit_whole media": "show the whole picture", "quieter music": "quieter music",
    "louder music": "louder music", "mute music": "mute the music", "remove music": "remove the music",
    "louder voice": "louder voice", "quieter voice": "quieter voice", "mute voice": "mute my voice",
    "cut footage": "cut the footage", "cut_pauses footage": "cut the pauses", "extend_start footage": "start earlier",
    "extend_end footage": "end later", "bw picture": "black and white", "saturate picture": "more saturation",
    "desaturate picture": "less saturation", "restore_color picture": "back to color",
}  # fmt: skip
_AMOUNT = {"quieter", "louder", "bigger", "smaller", "more", "less"}
_BIT = re.compile(r"\b(?:a (?:\w+ )?(?:bit|little|touch|tad|hair|smidge)|slightly|just a)\b")
_LOT = re.compile(r"\b(?:way|a lot|lots|much|super|really|insanely)\b")
_WEIGHT = {"word": 1.0, "pair": 0.7, "part": 0.35, "noun": 1.4, "plain": 0.7, "rules": 1.4}


@dataclass(frozen=True)
class Guess:
    label: str  # "quieter music", or NOTHING: it isn't asking for a change
    p: float


def label_of(words: str) -> str | None:
    """The one change the grammar reads in these words."""
    got = parse(words)
    return f"{got[0].action} {got[0].target}" if got and len(got) == 1 else None


def words_for(label: str, clause: str) -> str | None:
    """The change in the grammar's words, with the color or the amount that was said. None: not without a color."""
    says = SAYS.get(label)
    if says is None:
        return None
    if "{color}" in says:
        color = next((c for c in COLORS if re.search(rf"\b{c}\b", norm(clause))), None)
        return says.format(color=color) if color else None
    if label.split()[0] in _AMOUNT:
        says += " a bit" if _BIT.search(clause) else " a lot" if _LOT.search(clause) else ""
    return says


def features(clause: str) -> dict[int, float]:
    t = norm(clause)
    said = re.findall(r"[a-z0-9']+", t)
    plain = in_plain_words(t)
    line = ["<", *said, ">"]
    found: list[tuple[str, str]] = [("word", w) for w in said]
    found += [("pair", f"{a} {b}") for a, b in zip(line, line[1:], strict=False)]
    found += [("part", f"<{w}>"[i : i + n]) for w in said for n in (3, 4, 5) for i in range(len(w) + 3 - n)]
    found += [("noun", str(named(t))), ("rules", str(label_of(plain)))]
    found += [("plain", w) for w in re.findall(r"[a-z0-9']+", plain)]
    out: dict[int, float] = {}
    for kind, x in found:
        h = zlib.crc32(f"{kind}:{x}".encode()) % SIZE
        out[h] = out.get(h, 0.0) + _WEIGHT[kind]
    length = float(np.sqrt(sum(np.log1p(v) ** 2 for v in out.values()))) or 1.0
    return {h: float(np.log1p(v)) / length for h, v in out.items()}


def made_from() -> str:
    """Changes with anything the weights depend on, so stale ones are noticed (tests/test_chat_guess.py)."""
    here = Path(__file__)
    files = [*sorted(DATA.glob("phrases_*.yaml")), here, here.with_name("wording.py")]
    return hashlib.sha256(b"".join(f.read_bytes() for f in files)).hexdigest()[:16]


@cache
def _model() -> tuple[NDArray[np.float32], NDArray[np.float32], list[str]]:
    with np.load(MODEL) as f:
        return f["weights"].astype(np.float32) * f["scale"], f["bias"], [str(x) for x in f["labels"]]


def guesses(clause: str, about: str | None = None) -> list[Guess]:
    """Every change, the likeliest first. `about`: what "it" is, when the clause only says that."""
    weights, bias, labels = _model()
    return ranked(clause, weights, bias, labels, about)


def ranked(
    clause: str, weights: NDArray[np.float32], bias: NDArray[np.float32], labels: Sequence[str], about: str | None
) -> list[Guess]:
    f = features(clause)
    at = np.fromiter(f, dtype=np.int64, count=len(f))
    score = np.fromiter(f.values(), dtype=np.float32, count=len(f)) @ weights[at] + bias
    if about and any(x.endswith(f" {about}") for x in labels):
        score[[i for i, x in enumerate(labels) if x != NOTHING and not x.endswith(f" {about}")]] = -np.inf
    p = np.exp(score - score.max())
    p /= p.sum()
    return sorted((Guess(x, float(q)) for x, q in zip(labels, p, strict=True)), key=lambda g: -g.p)


def matrix(clauses: Iterable[str]) -> NDArray[np.float32]:
    rows = [features(c) for c in clauses]
    out = np.zeros((len(rows), SIZE), dtype=np.float32)
    for r, f in zip(out, rows, strict=True):
        r[list(f)] = list(f.values())
    return out
