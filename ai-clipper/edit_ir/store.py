"""Versioned IR storage: edits/<job>/<deliverable>/v{n}.ir.json + changes.log.jsonl (§6)."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

from .model import EditIR

_V = re.compile(r"^v(\d+)\.ir\.json$")


class VersionStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    def _dir(self, job: str, deliverable: str) -> Path:
        return self.root / job / deliverable

    def versions(self, job: str, deliverable: str) -> list[int]:
        d = self._dir(job, deliverable)
        if not d.exists():
            return []
        return sorted(int(m.group(1)) for p in d.iterdir() if (m := _V.match(p.name)))

    def latest(self, job: str, deliverable: str) -> EditIR | None:
        vs = self.versions(job, deliverable)
        return self.load(job, deliverable, vs[-1]) if vs else None

    def load(self, job: str, deliverable: str, version: int) -> EditIR:
        path = self._dir(job, deliverable) / f"v{version}.ir.json"
        return EditIR.model_validate_json(path.read_text())

    def save(self, ir: EditIR, change: dict[str, Any] | None = None) -> Path:
        """Write `ir` as its own version. Versions are immutable: never overwrite."""
        d = self._dir(ir.job, ir.deliverable)
        d.mkdir(parents=True, exist_ok=True)
        path = d / f"v{ir.version}.ir.json"
        if path.exists():
            raise FileExistsError(f"{path} exists; IR versions are immutable, bump `version`")
        tmp = path.with_suffix(".tmp")
        tmp.write_text(dump(ir))
        tmp.replace(path)
        entry = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "version": ir.version, **(change or {})}
        with open(d / "changes.log.jsonl", "a") as f:
            f.write(json.dumps(entry, sort_keys=True) + "\n")
        return path


def dump(ir: EditIR) -> str:
    """Canonical JSON: stable key order so diffs and golden snapshots are meaningful."""
    return json.dumps(ir.model_dump(mode="json"), indent=2, sort_keys=True) + "\n"
