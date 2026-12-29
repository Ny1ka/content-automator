"""Teach `chat/guess.py` its phrases, and measure it on wording it hasn't seen.

    uv run python -m eval.train_guess            # every bank → chat/data/guess.npz
    uv run python -m eval.train_guess --check    # leave each bank out in turn, and test on it

The banks were written separately, so each is unseen wording for the others. Same phrases in, same weights out.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import yaml
from numpy.typing import NDArray

from chat import guess

L2 = 5e-5
STEPS = 250
RATE = 0.1

Bank = dict[str, list[str]]
F32 = NDArray[np.float32]


def bank(name: str) -> Bank:
    raw = yaml.safe_load((guess.DATA / f"phrases_{name}.yaml").read_text())
    return {label: [str(p) for p in phrases] for label, phrases in raw.items() if label in {*guess.SAYS, guess.NOTHING}}


def rows(banks: Sequence[Bank], labels: Sequence[str]) -> tuple[list[str], NDArray[np.int64]]:
    said = [(p, i) for b in banks for i, label in enumerate(labels) for p in b[label]]
    return [p for p, _ in said], np.array([i for _, i in said])


def learn(x: F32, y: NDArray[np.int64], n: int) -> tuple[F32, F32]:
    """Softmax regression with Adam. Every change counts the same, however many phrases it has."""
    used = np.flatnonzero(x.any(axis=0))
    z = x[:, used]
    w, b = np.zeros((len(used), n), np.float32), np.zeros(n, np.float32)
    want = np.eye(n, dtype=np.float32)[y]
    each = (len(y) / n / want.sum(axis=0))[y][:, None] / len(y)
    m, v, mb, vb = np.zeros_like(w), np.zeros_like(w), np.zeros_like(b), np.zeros_like(b)
    for s in range(1, STEPS + 1):
        p = z @ w + b
        p = np.exp(p - p.max(axis=1, keepdims=True))
        off = (p / p.sum(axis=1, keepdims=True) - want) * each
        g, gb = z.T @ off + L2 * w, off.sum(axis=0)
        m, v = 0.9 * m + 0.1 * g, 0.999 * v + 0.001 * g * g
        mb, vb = 0.9 * mb + 0.1 * gb, 0.999 * vb + 0.001 * gb * gb
        up, down = 1 - 0.9**s, 1 - 0.999**s
        w = w - RATE * (m / up) / (np.sqrt(v / down) + 1e-8)
        b = b - RATE * (mb / up) / (np.sqrt(vb / down) + 1e-8)
    full = np.zeros((x.shape[1], n), np.float32)
    full[used] = w
    return full, b.astype(np.float32)


def train(banks: Sequence[Bank]) -> tuple[F32, F32, list[str]]:
    labels = sorted(set.intersection(*(set(b) for b in banks)))
    said, y = rows(banks, labels)
    return *learn(guess.matrix(said), y, len(labels)), labels


def save(weights: F32, bias: F32, labels: list[str]) -> None:
    scale = np.float32(np.abs(weights).max() / 127)
    small = np.round(weights / scale).astype(np.int8)
    np.savez_compressed(guess.MODEL, weights=small, scale=scale, bias=bias, labels=labels, made_from=guess.made_from())


def banks() -> list[str]:
    return [f.stem.removeprefix("phrases_") for f in sorted(guess.DATA.glob("phrases_*.yaml"))]


def _check(out: str) -> str:
    weights, bias, labels = train([bank(b) for b in banks() if b != out])
    said, y = rows([bank(out)], labels)
    p = guess.matrix(said) @ weights + bias
    p = np.exp(p - p.max(axis=1, keepdims=True))
    p /= p.sum(axis=1, keepdims=True)
    order, top = np.argsort(-p, axis=1), p.max(axis=1)
    right = order[:, 0] == y
    three = (order[:, :3] == y[:, None]).any(axis=1)
    sure = "; ".join(
        f"over {t:.0%} sure: {(top > t).mean():.0%} of them, {right[top > t].mean():.0%} right" for t in (0.5, 0.7)
    )
    talk = y == labels.index(guess.NOTHING)
    return (f"without {out}, tested on it: {right.mean():.1%} right, {three.mean():.1%} in the top 3; {sure}; "
            f"{1 - right[talk].mean():.0%} of its remarks taken for a change")  # fmt: skip


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true")
    if ap.parse_args().check:
        with ProcessPoolExecutor(3) as pool:
            print("\n".join(pool.map(_check, banks())))
        return
    save(*train([bank(b) for b in banks()]))
    print(f"{guess.MODEL} {guess.MODEL.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
