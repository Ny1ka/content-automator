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

    # -- history (polish, ADR 0033) ----------------------------------------------------------------------------
    def current(self, job: str, deliverable: str) -> int | None:
        """The version the user is on: the latest, unless they reverted to an earlier one."""
        vs = self.versions(job, deliverable)
        if not vs:
            return None
        f = self._dir(job, deliverable) / "current.json"
        if f.exists():
            v = int(json.loads(f.read_text()).get("version", 0))
            if v in vs:
                return v
        return vs[-1]

    def set_current(self, job: str, deliverable: str, version: int) -> None:
        if version not in self.versions(job, deliverable):
            raise KeyError(f"{deliverable} has no v{version}")
        d = self._dir(job, deliverable)
        (d / "current.json").write_text(json.dumps({"version": version}))
        entry = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "request": "revert", "to": version}
        with open(d / "changes.log.jsonl", "a") as f:
            f.write(json.dumps(entry, sort_keys=True) + "\n")

    def next_version(self, job: str, deliverable: str) -> int:
        return (self.versions(job, deliverable) or [0])[-1] + 1

    def changes(self, job: str, deliverable: str) -> list[dict[str, Any]]:
        f = self._dir(job, deliverable) / "changes.log.jsonl"
        if not f.exists():
            return []
        return [json.loads(line) for line in f.read_text().splitlines() if line.strip()]

    def history(self, job: str, deliverable: str) -> list[dict[str, Any]]:
        """Versions newest first, for the VersionList: id, note (what made it), time, current."""
        made: dict[int, dict[str, Any]] = {}
        for c in self.changes(job, deliverable):
            if "version" in c and c.get("request") != "revert":
                made.setdefault(int(c["version"]), c)
        cur = self.current(job, deliverable)
        out: list[dict[str, Any]] = []
        for v in reversed(self.versions(job, deliverable)):
            c = made.get(v, {})
            req = str(c.get("request", ""))
            note = f"Built with {c['preset']}" if req == "build" and c.get("preset") else (c.get("note") or req or "")
            out.append({"id": f"v{v}", "version": v, "note": note, "time": c.get("ts", ""), "current": v == cur,
                        "base": c.get("base")})  # fmt: skip
        return out


def dump(ir: EditIR) -> str:
    """Canonical JSON: stable key order so diffs and golden snapshots are meaningful."""
    return json.dumps(ir.model_dump(mode="json"), indent=2, sort_keys=True) + "\n"
