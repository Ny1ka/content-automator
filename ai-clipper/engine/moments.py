"""Clips to pick from, for the chat: read one or more videos, rank the moments that stand out across all of
them, and describe the best ones (docs/adr/0047). The same measures as Detect clips (`find`, `detect`), which
looks at one video at a time.
"""

from __future__ import annotations

import logging
import subprocess
import uuid
from pathlib import Path
from typing import Any

from index.view import IndexView

from .detect import clip_id, dedupe, describe, keep, results_dir
from .edit import MAX_FOOTAGE, VIDEO_EXT, read_videos
from .find import Candidate, find_candidates, per_second_signals
from .segments import find_many, where_said

log = logging.getLogger("engine.moments")

SHOW = 12  # moments described in one go: three rounds of four
READ_SHARE = 0.75  # of the whole job, when there's something to read
PREVIEW_HEIGHT = 540


def validate(p: dict[str, Any]) -> dict[str, Any]:
    footage: list[str] = []
    for x in list(p.get("footage") or []):
        f = Path(str(x)).expanduser()
        if not f.is_file() or f.suffix.lower() not in VIDEO_EXT:
            raise ValueError(f"choose video files to look through ({f.name or 'nothing chosen'} isn't one)")
        footage.append(str(f.resolve()))
    footage = list(dict.fromkeys(footage))
    if not 1 <= len(footage) <= MAX_FOOTAGE:
        raise ValueError(f"I can look through 1 to {MAX_FOOTAGE} videos at once")
    out: dict[str, Any] = {"footage": footage, "what": str(p.get("what") or "").strip()[:200]}
    if p.get("twitch_vod"):
        from twitch.helix import parse_vod_id

        if len(footage) != 1:
            raise ValueError("a Twitch link belongs to one video")
        out["twitch_vod"] = parse_vod_id(str(p["twitch_vod"]))
    if p.get("chat_path"):
        if len(footage) != 1:
            raise ValueError("a saved chat belongs to one video")
        out["chat_path"] = str(p["chat_path"])
    return out


def rank(views: list[IndexView], what: str, *, limit: int = SHOW) -> list[tuple[int, Candidate]]:
    """The moments worth showing, best first: (which video, the moment). With `what`, only where most of it is
    said or on screen, so the list can be empty."""
    every = [(vi, find_candidates(v, k=30)) for vi, v in enumerate(views)]
    if not what:
        flat = [(vi, c) for vi, cands in every for c in cands[:limit] if c.score > 0]  # above that stream's average
        flat.sort(key=lambda x: -x[1].score)
        return flat[:limit]
    try:
        hits = find_many(views, what, limit=limit, strict=True)
    except (FileNotFoundError, ValueError) as err:
        log.info("find by description failed", extra={"error": type(err).__name__})
        return []
    out: list[tuple[int, Candidate]] = []
    for h in hits:
        vi, t = int(h["view"]), float(h["hit"])
        if (i := where_said(views[vi], t, what)) is not None:
            t = views[vi].words[i].start
        near = [c for c in every[vi][1] if c.start - 15 <= t <= c.end + 15]
        if near:  # something stands out right there
            c = max(near, key=lambda c: c.score)
        else:  # else the place itself, whether or not anything else happened
            a, b = max(0.0, t - 8), min(float(views[vi].duration), t + 27)
            c = Candidate(len(out) + 1, round(a, 2), round(b, 2), 0.0, {}, [], str(h["snippet"])[:400])
        if all(o != vi or c.end <= k.start or c.start >= k.end for o, k in out):
            out.append((vi, c))
    return out


def find_clips(ctx: Any, *, engine: Any, router: Any) -> dict[str, Any]:
    """The `chat.clips` job."""
    p = ctx.job.params
    paths: list[str] = list(p["footage"])
    n = len(paths)
    readable, unreadable = read_videos(
        paths,
        root=engine.root,
        light=n > 1,
        about=p,
        report=lambda k, s, f: ctx.progress(f"clips:read:{k + 1}/{n}:{s}", READ_SHARE * (k + f) / n),
    )
    views: list[IndexView] = [engine.view(f) for f in readable]
    ctx.progress("clips:find", READ_SHARE)
    found = rank(views, str(p.get("what") or ""))
    signals = {vi: per_second_signals(views[vi])[0] for vi in {vi for vi, _ in found}}
    rows: list[dict[str, Any]] = []
    for i, (vi, cand) in enumerate(found):
        clip = describe(views[vi], cand, signals[vi], router, picture=_picture(views[vi], readable[vi]))
        rows.append({"source": vi, **clip})
        ctx.progress("clips:find:describe", READ_SHARE + (0.99 - READ_SHARE) * (i + 1) / len(found))
    out: list[dict[str, Any]] = []
    kept = {vi: dedupe([{k: v for k, v in r.items() if k != "source"} for r in rows if r["source"] == vi])
            for vi in signals}  # fmt: skip
    for vi, clips in kept.items():
        keep(views[vi].dir, views[vi], clips)
    for r in rows:
        if any(c["id"] == r["id"] for c in kept[r["source"]]):
            vi = int(r["source"])
            row: dict[str, Any] = {"vod": views[vi].manifest["vod"]["hash"], "footage": readable[vi]}
            out.append(row | {k: r[k] for k in ("id", "start", "end", "title", "type")})
    return {"clips": out, "searched": len(readable), "unreadable": unreadable}


def _picture(view: IndexView, video: str) -> Path:
    small = view.dir / "proxy.mp4"
    return small if small.exists() else Path(video)


def clip_file(view: IndexView, clip: dict[str, Any], *, timeout_s: float = 60.0) -> Path:
    """The clip as a small video of its own, to play in the panel: recordings are often in a format or a size
    it can't play, and hours long. Made once, next to the stream's other data."""
    out = results_dir(view.dir) / f"{clip_id(float(clip['start']), float(clip['end']))}.mp4"
    if out.is_file():
        return out
    video = Path(str(view.manifest["vod"]["path"]))
    if not video.is_file():
        raise FileNotFoundError("that recording moved or was deleted")
    out.parent.mkdir(exist_ok=True)
    tmp = out.with_name(f"{out.stem}.{uuid.uuid4().hex[:8]}.part.mp4")  # two windows can ask at once
    start, length = float(clip["start"]), float(clip["end"]) - float(clip["start"])
    cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-y", "-ss", f"{start:.2f}", "-i", str(video)]
    cmd += ["-t", f"{length:.2f}", "-map", "0:v:0", "-map", "0:a:0?", "-vf", f"scale=-2:{PREVIEW_HEIGHT}"]
    cmd += ["-c:v", "h264_videotoolbox", "-b:v", "2M", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ac", "2"]
    cmd += ["-movflags", "+faststart", str(tmp)]
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=timeout_s, check=False)
        if r.returncode != 0 or not tmp.is_file():
            log.warning("clip preview failed", extra={"stderr": r.stderr.decode(errors="replace")[-300:]})
            raise RuntimeError("couldn't make a preview of that clip")
        tmp.replace(out)
    finally:
        tmp.unlink(missing_ok=True)
    return out
