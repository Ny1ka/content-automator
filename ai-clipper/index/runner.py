"""Resumable, content-addressed stage runner for `index/<vod_hash>/`.

Each stage declares a version and the params it reads. A stage is skipped when the manifest
records it as done with the same version and params hash and its outputs still exist, so a crash
or Ctrl-C resumes from the last completed stage (and stages may resume internally too).
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
import traceback
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

from .vod import VodInfo

log = logging.getLogger("index")

ProgressFn = Callable[[str, float, str], None]  # (stage, fraction 0..1, message)


def _noop_progress(stage: str, frac: float, msg: str) -> None:
    del stage, frac, msg


@dataclass
class StageContext:
    vod: VodInfo
    dir: Path
    params: Mapping[str, Any]
    stage: str
    _progress: ProgressFn = _noop_progress

    def progress(self, frac: float, msg: str = "") -> None:
        self._progress(self.stage, max(0.0, min(1.0, frac)), msg)

    def path(self, name: str) -> Path:
        return self.dir / name


StageFn = Callable[[StageContext], dict[str, Any]]


class StageSkipped(Exception):  # noqa: N818 - a signal, not an error
    """Raised by an optional stage that cannot run here (missing tool/model); recorded, not fatal."""


@dataclass(frozen=True)
class Stage:
    name: str
    version: int
    fn: StageFn
    deps: tuple[str, ...] = ()
    params: tuple[str, ...] = ()  # keys of the run params this stage depends on
    outputs: tuple[str, ...] = ()  # files that must exist for a cached result to count
    optional: bool = False
    # soft dependencies: run after these when they're present and re-run when they re-ran, but don't need them
    after: tuple[str, ...] = ()


@dataclass
class StageRecord:
    status: str  # done | failed | skipped
    version: int
    params_hash: str
    started: float
    finished: float
    summary: dict[str, Any] = field(default_factory=lambda: dict[str, Any]())
    error: str | None = None


def params_hash(stage: Stage, params: Mapping[str, Any]) -> str:
    sub = {k: params.get(k) for k in stage.params}
    blob = json.dumps({"v": stage.version, "p": sub}, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()[:12]


class Manifest:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.data: dict[str, Any] = json.loads(path.read_text()) if path.exists() else {"stages": {}}

    @property
    def stages(self) -> dict[str, Any]:
        stages: dict[str, Any] = self.data.setdefault("stages", {})
        return stages

    def record(self, name: str) -> StageRecord | None:
        raw = self.stages.get(name)
        return StageRecord(**cast(dict[str, Any], raw)) if isinstance(raw, dict) else None

    def put(self, name: str, rec: StageRecord) -> None:
        self.stages[name] = rec.__dict__.copy()
        self.save()

    def save(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=2, sort_keys=True, default=str))
        tmp.replace(self.path)


def topo(stages: Iterable[Stage]) -> list[Stage]:
    by_name = {s.name: s for s in stages}
    order: list[Stage] = []
    seen: set[str] = set()

    def visit(s: Stage, stack: tuple[str, ...]) -> None:
        if s.name in seen:
            return
        if s.name in stack:
            raise ValueError(f"stage cycle: {' -> '.join((*stack, s.name))}")
        for d in s.deps:
            if d not in by_name:
                raise ValueError(f"{s.name} depends on unknown stage {d}")
            visit(by_name[d], (*stack, s.name))
        for d in s.after:
            if d in by_name:
                visit(by_name[d], (*stack, s.name))
        seen.add(s.name)
        order.append(s)

    for s in by_name.values():
        visit(s, ())
    return order


def run_stages(
    vod: VodInfo,
    out_dir: Path,
    stages: Iterable[Stage],
    params: Mapping[str, Any],
    *,
    only: set[str] | None = None,
    force: set[str] | None = None,
    progress: ProgressFn = _noop_progress,
) -> dict[str, StageRecord]:
    """Run stages in dependency order. `only` limits to those stages plus their dependencies."""
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest = Manifest(out_dir / "manifest.json")
    manifest.data["vod"] = vod.to_json()
    manifest.save()
    ordered = topo(stages)
    by_name = {s.name: s for s in ordered}
    wanted = set(by_name) if only is None else _with_deps(only, by_name)
    force = force or set()
    results: dict[str, StageRecord] = {}
    for st in ordered:
        if st.name not in wanted:
            continue
        ph = params_hash(st, params)
        prev = manifest.record(st.name)
        fresh = (
            prev is not None
            and prev.status in ("done", "skipped")
            and prev.version == st.version
            and prev.params_hash == ph
            and all((out_dir / o).exists() for o in st.outputs)
            and st.name not in force
            and not _upstream_newer(st, results, prev)
        )
        if fresh and prev is not None:
            results[st.name] = prev
            progress(st.name, 1.0, "cached")
            continue
        bad_deps = [d for d in st.deps if results.get(d) is None or results[d].status != "done"]
        started = time.time()
        if bad_deps:
            rec = StageRecord("skipped", st.version, ph, started, started, error=f"deps not done: {bad_deps}")
            manifest.put(st.name, rec)
            results[st.name] = rec
            if not st.optional:
                raise RuntimeError(f"stage {st.name} cannot run: {rec.error}")
            continue
        ctx = StageContext(vod=vod, dir=out_dir, params=params, stage=st.name, _progress=progress)
        progress(st.name, 0.0, "start")
        log.info("stage start", extra={"stage": st.name, "vod": vod.hash})
        try:
            summary = st.fn(ctx)
        except StageSkipped as e:
            rec = StageRecord("skipped", st.version, ph, started, time.time(), error=str(e))
        except Exception as e:
            rec = StageRecord("failed", st.version, ph, started, time.time(), error=f"{type(e).__name__}: {e}")
            manifest.put(st.name, rec)
            results[st.name] = rec
            log.error("stage failed", extra={"stage": st.name, "error": rec.error, "tb": traceback.format_exc()})
            if st.optional:
                continue
            raise
        else:
            rec = StageRecord("done", st.version, ph, started, time.time(), summary=summary)
        manifest.put(st.name, rec)
        results[st.name] = rec
        progress(st.name, 1.0, rec.status)
        log.info("stage end", extra={"stage": st.name, "status": rec.status, "s": round(rec.finished - started, 2)})
    return results


def _upstream_newer(st: Stage, results: Mapping[str, StageRecord], prev: StageRecord | None) -> bool:
    """A soft dependency that re-ran after this stage's cached run means its inputs changed.

    Hard deps don't count: they're deterministic given their params (a re-made proxy is the same proxy),
    and re-running vision because a proxy was rebuilt would cost most of an index.
    """
    if prev is None:
        return False
    for d in st.after:
        r = results.get(d)
        if r is not None and r.status == "done" and r.finished > prev.started:
            return True
    return False


def _with_deps(names: set[str], by_name: Mapping[str, Stage]) -> set[str]:
    out: set[str] = set()
    todo = list(names)
    while todo:
        n = todo.pop()
        if n in out:
            continue
        if n not in by_name:
            raise ValueError(f"unknown stage {n}")
        out.add(n)
        todo.extend(by_name[n].deps)
    return out
