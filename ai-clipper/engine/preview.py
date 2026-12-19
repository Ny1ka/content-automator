"""Preview a detected clip in the open Resolve project: a review timeline of the whole VOD, In/Out on the clip.

The VOD goes into a "Content Automator/VODs" bin once; the timeline "CA review · <VOD name>" is reused.
Only runs when Resolve is already open (a preview is for watching), never headless.
"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path
from typing import Any

REVIEW_BIN = "Content Automator/VODs"


def review_timeline_name(vod: Path) -> str:
    return f"CA review · {vod.stem}"[:80]


def preview(vod: Path, start: float, end: float, *, raw: Any = None) -> dict[str, Any]:
    from resolve_api import ResolveApp
    from resolve_api.connect import try_connect
    from resolve_api.objects import AppendSpec

    resolve = raw if raw is not None else try_connect()
    if resolve is None:
        raise RuntimeError("Open DaVinci Resolve to preview clips")
    app = ResolveApp(resolve)
    project = app.current_project()
    if project is None:
        raise RuntimeError("Open a project in Resolve to preview clips")
    name = review_timeline_name(vod)
    tl = project.timeline(name)
    if tl is None:
        pool = project.media_pool
        media = pool.import_media([vod], pool.folder(REVIEW_BIN))[0]
        fps = Fraction(media.fps).limit_denominator(1001)
        w, h = (int(x) for x in str(media.prop("Resolution") or "1920x1080").split("x"))
        tl = pool.create_timeline(name, fps=fps, width=w, height=h)
        pool.append(tl, [AppendSpec(media=media, source_in=None, source_out=None, record=0)])
    project.set_current(tl)
    fps = tl.fps
    a, b = int(round(start * fps)), max(int(round(start * fps)) + 1, int(round(end * fps)))
    tl.set_mark_in_out(a, b)
    tl.set_playhead(a)
    return {"project": project.name, "timeline": tl.name, "in": a, "out": b}
