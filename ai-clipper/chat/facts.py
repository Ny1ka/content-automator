"""What's on disk about the user's recordings and edits, for the chat to talk about and show.

Read-only, and cached by what a file looks like (size and time), so opening a long chat doesn't read a
recording again. The service gets everything it says from here, from the jobs or from the index.
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from edit_ir import EditIR, VersionStore
from index.recorded import EVENING, Recording, recording, stream_day
from index.view import IndexView

from .answer import clock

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
        self._clips: dict[str, tuple[int, dict[str, dict[str, Any]]]] = {}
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

    def day(self, path: str) -> str:
        """ "Dec 18": which stream a time is in, when there are several."""
        try:
            d = stream_day(self.video(path).when.start)
        except OSError:  # moved or deleted since
            return ""
        return f"{d:%b} {d.day}"

    def stream(self, v: Video) -> IndexView:
        return IndexView(self.root / "index" / v.vod_hash)

    def clip(self, vod_hash: str, clip_id: str) -> dict[str, Any] | None:
        """What's known about a moment that was found: its title, why it stood out and its picture."""
        f = self.root / "index" / vod_hash / "clips" / "detect.json"
        try:
            at = f.stat().st_mtime_ns
            with self._lock:
                known = self._clips.get(vod_hash)
            if known is None or known[0] != at:
                rows: list[dict[str, Any]] = json.loads(f.read_text())["clips"]
                known = (at, {str(c["id"]): c for c in rows})
                with self._lock:
                    self._clips[vod_hash] = known
        except (OSError, ValueError, KeyError):
            return None
        return known[1].get(clip_id)

    # ------------------------------------------------------------- edits

    def source_of(self, cur: dict[str, Any], at: float) -> tuple[str, float] | None:
        """Where a time in an edit comes from: (the video, the time in it)."""
        ir = self.load(str(cur["job"]), str(cur["deliverable"]), int(cur["version"]))
        if ir is None:
            return None
        frame = at * float(ir.timeline.fps)
        for i in ir.items:
            if i.kind == "clip" and i.track == "V1" and i.record.start <= frame < i.record.end:
                src = ir.sources[i.source_id]
                return src.path, i.source_in / float(src.fps) + (frame - i.record.start) / float(ir.timeline.fps)
        return None

    def load(self, job: str, deliverable: str, version: int) -> EditIR | None:
        try:
            return self.store.load(job, deliverable, version)
        except (OSError, ValueError, KeyError):
            return None

    def versions(self, cur: dict[str, Any]) -> list[dict[str, Any]]:
        """Newest first, in the user's words: its number, what was asked, and which one is open."""
        job, deliv, first = str(cur["job"]), str(cur["deliverable"]), self.first_of(cur)
        said = {
            int(c["version"]): str(c.get("request") or "") for c in self.store.changes(job, deliv) if "version" in c
        }
        out: list[dict[str, Any]] = []
        for h in self.store.history(job, deliv):
            v = int(h["version"])
            if v < first:
                continue
            note = "What you changed in Resolve" if said.get(v) == "reconcile" else said.get(v, "")
            out.append({"version": v, "n": v - first + 1, "note": "The first edit" if v == first else note,
                        "time": h["time"], "current": h["current"]})  # fmt: skip
        return out

    def fps(self, cur: dict[str, Any]) -> float:
        ir = self.load(str(cur["job"]), str(cur["deliverable"]), int(cur["version"]))
        return float(ir.timeline.fps) if ir else 60.0

    def whole_items(self, cur: dict[str, Any], a: float, b: float, kinds: set[str]) -> tuple[float, float]:
        """`a` to `b`, widened to take in all of what it touches: a zoom that starts at 0:15 is still the zoom
        "at 0:15" when it ends at 0:17."""
        ir = self.load(str(cur["job"]), str(cur["deliverable"]), int(cur["version"]))
        if ir is None:
            return a, b
        fps = float(ir.timeline.fps)
        hit = [i.record for i in ir.items if i.kind in kinds and i.record.start < b * fps and i.record.end > a * fps]
        lo = min([a, *(r.start / fps for r in hit)])
        return lo, max([b, *(r.end / fps for r in hit)])

    def built_with(self, cur: Mapping[str, Any]) -> str | None:
        """The style an edit was built from: a built-in one when no style was picked."""
        built = [c for c in self.store.changes(str(cur["job"]), str(cur["deliverable"])) if c.get("request") == "build"]
        return str(built[-1]["preset"]) if built and built[-1].get("preset") else None

    def first_of(self, cur: dict[str, Any]) -> int:
        """The version the chat first showed. Style words in the first message are changes too, made before anyone
        saw the edit: to the user, what came out of that is version 1."""
        if cur.get("first"):
            return int(cur["first"])
        made = [c for c in self.store.changes(str(cur["job"]), str(cur["deliverable"])) if c.get("request") == "build"]
        return int(made[-1]["version"]) if made else 1

    def base_of(self, job: str, deliverable: str, version: int) -> int | None:
        """The version this one was made from. None: it was built from the stream."""
        base = next((h["base"] for h in self.store.history(job, deliverable) if h["version"] == version), None)
        return int(base) if base is not None else None

    def line_of(self, job: str, deliverable: str, version: int | None) -> list[int]:
        """This version and every one it was made from."""
        bases = {h["version"]: h["base"] for h in self.store.history(job, deliverable)}
        out: list[int] = []
        v = version
        while v is not None and v not in out:
            out.append(int(v))
            v = bases.get(v)
        return out

    def made(self, job: str, deliverable: str, plan_id: str) -> int | None:
        """The version a plan became, once it was applied."""
        found = [c for c in self.store.changes(job, deliverable) if plan_id and c.get("plan") == plan_id]
        return int(found[-1]["version"]) if found else None

    def planned(self, job: str, deliverable: str, plan_id: str) -> bool:
        return (self.store.root / job / deliverable / "plans" / f"{plan_id}.json").is_file()

    def about(self, cur: dict[str, Any]) -> dict[str, Any]:
        """What questions about an edit are answered from, next to `edit`."""
        job, deliv, version = str(cur["job"]), str(cur["deliverable"]), int(cur["version"])
        ir = self.load(job, deliv, version)
        if ir is None:
            return {}
        builds = [c for c in self.store.changes(job, deliv) if c.get("request") == "build"]
        built: dict[str, Any] = builds[-1] if builds else {}
        candidate: dict[str, Any] = built.get("candidate") or {}
        kinds = [i.kind for i in ir.items]
        music = next((i.asset for i in ir.items if i.kind == "music"), None)
        font = next((i.style.font for i in ir.items if i.kind == "caption"), None)
        line = self.line_of(job, deliv, version)
        notes = {h["version"]: str(h["note"]) for h in self.store.history(job, deliv)}
        return {
            "signals": candidate.get("signals") or {},
            "strongest": str(candidate.get("reason") or "").rpartition(": ")[2],
            "counts": {
                "zoom": kinds.count("zoom"),
                "sound": kinds.count("sfx"),
                "picture": kinds.count("media"),
                "caption": kinds.count("caption"),
                "cut": max(0, sum(1 for i in ir.items if i.kind == "clip" and i.track == "V1") - 1),
            },
            "music": Path(music).stem.replace("_", " ") if music else None,
            "font": font,
            "changes": [notes[v] for v in line if v > self.first_of(cur)],
            "style_name": cur.get("style_name") if cur.get("style") else None,
        }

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
            "version": version - self.first_of(part) + 1,
            "current": self.store.current(job, deliv) == version,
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
    if all("twitch_clips" in Path(v.path).parts for v in videos):
        return "that clip" if n == 1 else f"those {n} clips"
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
