"""Item-level diff between two IR versions (feeds changes.log.jsonl and Resolve patching)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .model import EditIR


@dataclass(frozen=True)
class IrDiff:
    added: list[str] = field(default_factory=lambda: list[str]())
    removed: list[str] = field(default_factory=lambda: list[str]())
    changed: dict[str, list[str]] = field(default_factory=lambda: dict[str, list[str]]())  # id -> fields
    timeline_changed: bool = False

    @property
    def empty(self) -> bool:
        return not (self.added or self.removed or self.changed or self.timeline_changed)

    def summary(self) -> dict[str, Any]:
        return {
            "added": self.added,
            "removed": self.removed,
            "changed": self.changed,
            "timeline_changed": self.timeline_changed,
        }


def diff(old: EditIR, new: EditIR) -> IrDiff:
    a = {i.id: i for i in old.items}
    b = {i.id: i for i in new.items}
    changed: dict[str, list[str]] = {}
    for item_id in sorted(a.keys() & b.keys()):
        da, db = a[item_id].model_dump(), b[item_id].model_dump()
        fields = sorted(k for k in da.keys() | db.keys() if da.get(k) != db.get(k))
        if fields:
            changed[item_id] = fields
    return IrDiff(
        added=sorted(b.keys() - a.keys()),
        removed=sorted(a.keys() - b.keys()),
        changed=changed,
        timeline_changed=old.timeline != new.timeline or old.sources != new.sources,
    )
