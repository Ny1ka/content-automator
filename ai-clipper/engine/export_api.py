"""Register OpenTimelineIO exports with the daemon and its job engine."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from compile.otio import compile_otio
from edit_ir import VersionStore

from .daemon import _job  # pyright: ignore[reportPrivateUsage]
from .worker import JobContext


def register_export(daemon: Any, engine: Any, settings: Any) -> None:
    root: Path = engine.root
    store = VersionStore(root / "edits")
    kind = "export.timeline"

    def export_job(ctx: JobContext) -> dict[str, Any]:
        params = ctx.job.params
        version = int(params["version"])
        ir = store.load(params["job"], params["deliverable"], version)
        renders: Path = settings.folder("renders")
        name = ir.timeline.name
        folder = renders / ir.job / f"{name}_otio"
        out = folder / f"{name}.otio"
        ctx.progress("export:timeline", 0.0)
        result = compile_otio(ir, out, work_dir=renders / ir.job / ".work" / f"{name}_otio", media="copy")
        ctx.progress("export:timeline", 1.0)
        return {
            "job": ir.job,
            "deliverable": ir.deliverable,
            "version": version,
            "path": str(out),
            "folder": str(folder),
            "manual": result.manual,
        }

    def submit_export(params: dict[str, Any]) -> dict[str, Any]:
        job = str(params.get("job") or "")
        deliverable = str(params.get("deliverable") or "")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", job) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", deliverable):
            raise ValueError("job and deliverable are ids")
        requested = params.get("version")
        if requested is None:
            version = store.current(job, deliverable)
        elif type(requested) is int and requested > 0:
            version = requested
        else:
            raise ValueError("version must be a positive integer")
        if version is None or version not in store.versions(job, deliverable):
            raise ValueError(f"no such edit: {job}/{deliverable}")
        return _job(
            engine.queue.submit(
                kind,
                {"job": job, "deliverable": deliverable, "version": version},
                dedupe_key=f"{kind}:{job}:{deliverable}:{version}",
            )
        )

    engine.register(kind, export_job)
    daemon.add_method(kind, submit_export)
