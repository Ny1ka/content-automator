"""Assemble a short: run the Phase 1 passes in order over an empty IR (§7.5)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from edit_ir import EditIR, Source, TimelineSpec
from index.view import IndexView
from styles.pack import StylePack

from .captions import captions
from .context import SOURCE_ID, PassContext
from .finish import color_loudness
from .inserts import inserts
from .layout import layout
from .music import music
from .sfx import sfx
from .structure import structure
from .trim import trim
from .zoom import zoom

Pass = Callable[[EditIR, PassContext], EditIR]
PASSES: tuple[tuple[str, Pass], ...] = (
    ("trim", trim),
    ("structure", structure),
    ("layout", layout),
    ("zoom", zoom),
    ("captions", captions),
    ("inserts", inserts),
    ("sfx", sfx),
    ("music", music),
    ("color_loudness", color_loudness),
)
PHASE1_PASSES = PASSES  # the old name; Phase 3 added structure (2) and music (8)


def empty_ir(ctx: PassContext, *, job: str, deliverable: str, version: int = 1) -> EditIR:
    fmt = ctx.style.format
    src_w, src_h = ctx.src_size
    vod = ctx.vod
    return EditIR(
        job=job,
        deliverable=deliverable,
        version=version,
        timeline=TimelineSpec(
            name=f"{deliverable}_v{version}", fps=ctx.timeline_fps, width=fmt.width, height=fmt.height
        ),
        sources={
            SOURCE_ID: Source(
                id=SOURCE_ID,
                path=ctx.vod_path,
                vod_hash=str(vod["hash"]),
                fps=ctx.src_fps,
                duration_frames=int(float(str(vod["duration_s"])) * float(ctx.src_fps) + 1e-6),  # 959.9999… is 960
                width=src_w,
                height=src_h,
                has_audio=bool(vod.get("has_audio", True)),
            )
        },
        style=ctx.style.slug,
    )


def build_short(
    view: IndexView,
    style: StylePack,
    style_dir: Path,
    window: tuple[float, float],
    *,
    job: str,
    deliverable: str,
    version: int = 1,
    hook: str | None = None,
    kind: str | None = None,
    library: Path | None = None,
    media: Any = None,
    router: Any = None,
    report: dict[str, Any] | None = None,
) -> EditIR:
    ctx = PassContext(
        view=view, style=style, style_dir=style_dir, window=window, hook=hook, kind=kind, library=library,
        media=media, router=router, report=report if report is not None else {},
    )  # fmt: skip
    ir = empty_ir(ctx, job=job, deliverable=deliverable, version=version)
    for _, fn in PASSES:
        ir = fn(ir, ctx)
    return ir
