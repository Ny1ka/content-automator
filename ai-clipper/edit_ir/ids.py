"""Stable, readable item ids (`clip_0001`, `cap_0042`, ...)."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable

from .model import ID_PREFIX


class IdAllocator:
    """Hands out the next free id per kind, never reusing one already present.

    Polish relies on ids being stable across versions: an item that survives
    keeps its id, and new items never collide with ids from older versions.
    """

    def __init__(self, existing: Iterable[str] = ()) -> None:
        self._next: dict[str, int] = defaultdict(lambda: 1)
        for item_id in existing:
            prefix, _, num = item_id.rpartition("_")
            if num.isdigit():
                self._next[prefix + "_"] = max(self._next[prefix + "_"], int(num) + 1)

    def new(self, kind: str) -> str:
        prefix = ID_PREFIX[kind]
        n = self._next[prefix]
        self._next[prefix] = n + 1
        return f"{prefix}{n:04d}"
