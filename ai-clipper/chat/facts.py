"""What's on disk about the user's recordings and edits, for the chat to talk about and show.

Read-only, and cached by what a file looks like (size and time), so opening a long chat doesn't read a
recording again. The service gets everything it says from here, from the jobs or from the index.
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from edit_ir import EditIR, VersionStore

from .answer import clock
from .refer import EVENING, Recording, recording, stream_day

log = logging.getLogger("chat.facts")

MATCHES = 80  # a style check of this or more says "Matches …"; the style page's score is green from here too


@dataclass(frozen=True)
class Video:
    """One recording or video file."""

    path: str
    when: Recording
    duration_s: float | None
    read: bool  # fully read already, so questions and edits are quick
    vod_hash: str
    skimmed: bool = False  # read enough to find moments in, without the pictures

    @property
    def name(self) -> str:
        return Path(self.path).name


class Facts:
    def __init__(
        self,
        root: Path,
        folder: Callable[[str], Path],
        *,
        thumbnail: Callable[[Path, float], str | None] | None = None,
        probe: Callable[[str], float] | None = None,
    ) -> None:
        self.root = root
        self.folder = folder
        self.store = VersionStore(root / "edits")
        self._thumbnail = thumbnail or _thumbnail
        self._probe = probe or _probe
        self._lock = threading.Lock()
        self._seen: dict[tuple[str, int, float], tuple[str, float | None]] = {}

    # ------------------------------------------------------------- recordings

    def video(self, path: str, *, measure: bool = False) -> Video:
        """`measure`: look inside the file for its length when it hasn't been read yet (about 50 ms)."""
        f = Path(path)
        st = f.stat()
        key = (str(f), st.st_size, st.st_mtime)
        with self._lock:
            known = self._seen.get(key)
        if known is None:
            from index.vod import vod_hash

            known = (vod_hash(f), None)
        h, length = known
        manifest = self._manifest(h)
        if length is None and manifest is not None:
            length = float(manifest["vod"].get("duration_s") or 0) or None
        if length is None and measure:
            try:
                length = self._probe(str(f))
            except Exception as err:  # noqa: BLE001 - an unreadable file: the job says so
                log.info("couldn't measure a video", extra={"error": type(err).__name__})
        with self._lock:
            self._seen[key] = (h, length)
        when = recording(str(f), st.st_mtime, length)
        skimmed = self._stages(manifest, "context")
        return Video(str(f), when, length, skimmed and self._stages(manifest, "vision"), h, skimmed)

    def recordings(self, limit: int = 50) -> list[Video]:
        """The recordings folder, newest first."""
        from engine.panel_api import list_vods

        out: list[Video] = []
        for v in list_vods(self.folder("vods"), limit):
            try:
                out.append(self.video(str(v["path"])))
            except OSError:  # being written, or gone since the listing
                continue
        return sorted(out, key=lambda v: v.when.start, reverse=True)

    def _manifest(self, vod_hash: str) -> dict[str, Any] | None:
        try:
            return json.loads((self.root / "index" / vod_hash / "manifest.json").read_text())
        except (OSError, ValueError):
            return None

    @staticmethod
    def _stages(manifest: dict[str, Any] | None, *need: str) -> bool:
        stages: dict[str, Any] = (manifest or {}).get("stages") or {}
        return all(s in stages for s in need)

    # ------------------------------------------------------------- edits

    def load(self, job: str, deliverable: str, version: int) -> EditIR | None:
        try:
            return self.store.load(job, deliverable, version)
        except (OSError, ValueError, KeyError):
            return None

    def versions(self, job: str, deliverable: str) -> list[dict[str, Any]]:
        """Newest first, in the user's words: "Version 2", what was asked, and which one is open."""
        out: list[dict[str, Any]] = []
        for h in self.store.history(job, deliverable):
            note = "" if str(h["note"]).startswith("Built with") else str(h["note"])
            out.append({"version": h["version"], "note": note or "The first edit", "time": h["time"],
                        "current": h["current"]})  # fmt: skip
        return out

    def video_of(self, ir: EditIR, hint: str | None = None) -> Path | None:
        """The rendered file of a version, if there is one (a change made in Resolve has only a timeline)."""
        name = f"{ir.timeline.name}.mp4"
        for f in (self.folder("renders") / ir.job / name, Path(hint) if hint else None):
            if f is not None and f.is_file():
                return f
        return None

    def edit(self, part: dict[str, Any]) -> dict[str, Any] | None:
        """A finished edit, live: what EditResult shows and what "how long is it?" is answered from.
        `part`: {job, deliverable, version, style, style_name, title?, video?}."""
        job, deliv, version = str(part["job"]), str(part["deliverable"]), int(part["version"])
        ir = self.load(job, deliv, version)
        if ir is None:
            return None
        made = [c for c in self.store.changes(job, deliv) if c.get("request") == "build"]
        built: dict[str, Any] = made[0] if made else {}
        label: dict[str, Any] = built.get("label") or {}
        ends: list[Any] = built.get("window") or []
        window = [float(x) for x in ends]
        seconds = round(ir.duration / float(ir.timeline.fps), 2)
        video = self.video_of(ir, part.get("video"))
        source = next((s.path for s in ir.sources.values() if s.vod_hash), None)
        score = self._score(job, deliv, version)
        style = part.get("style_name") if part.get("style") else None
        return {
            "title": str(part.get("title") or label.get("title") or "Your edit"),
            "range": f"{clock(window[0])}–{clock(window[1])}" if len(window) == 2 else "",
            "window": window,
            "source": Path(source).name if source else "",
            "duration": clock(seconds),
            "duration_s": seconds,
            "aspect": f"{ir.timeline.width} / {ir.timeline.height}",
            "width": ir.timeline.width,
            "height": ir.timeline.height,
            "thumbnail": self._poster(ir, video),
            "video": str(video) if video else None,
            "timeline": ir.timeline.name,
            "version": version,
            "current": self.store.current(job, deliv),
            "match": f"Matches {style}" if style and score is not None and score >= MATCHES else None,
        }

    def _score(self, job: str, deliverable: str, version: int) -> float | None:
        for v in range(version, 0, -1):  # a change keeps the last check until it's checked itself
            f = self.store.root / job / deliverable / f"v{v}.check.json"
            try:
                got = json.loads(f.read_text()).get("score")
            except (OSError, ValueError):
                continue
            return float(got) if got is not None else None
        return None

    def _poster(self, ir: EditIR, video: Path | None) -> str | None:
        """A picture of the edit, kept next to it once made."""
        f = self.store.root / ir.job / ir.deliverable / f"v{ir.version}.poster.txt"
        try:
            return f.read_text() or None
        except OSError:
            pass
        if video is None:
            return None
        made = self._thumbnail(video, min(2.0, ir.duration / float(ir.timeline.fps) / 3))
        if made:
            tmp = f.with_suffix(".tmp")
            tmp.write_text(made)
            tmp.replace(f)
        return made


def source_label(videos: list[Video], *, added: bool = False, now: datetime | None = None, day: str = "") -> str:
    """How to say which footage: "your last 3 streams", "last night's stream", "the stream you added"."""
    n = len(videos)
    if added:
        return "the video you added" if n == 1 else f"the {n} videos you added"
    if day:
        if day.startswith("your last"):
            return day if n > 1 else "your last stream"
        plural = "" if n == 1 else "s"
        return f"your {day} stream{plural}" if any(c.isdigit() for c in day) else f"{day}'s stream{plural}"
    if n == 1:
        if now is not None and videos[0].when.start.hour >= EVENING:
            back = (stream_day(now) - stream_day(videos[0].when.start)).days
            if back == 1:
                return "last night's stream"
        return "your last stream"
    return f"your last {n} streams"


def _probe(path: str) -> float:
    from index.vod import probe

    return probe(path).duration_s


def _thumbnail(video: Path, t: float) -> str | None:
    from engine.detect import thumbnail

    return thumbnail(video, t, width=320)
