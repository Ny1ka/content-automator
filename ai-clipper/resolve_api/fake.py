"""An in-memory Resolve that mimics the measured behaviour of Studio 21.0.3's scripting API.

Used by unit tests and CI (no Resolve there). The contract tests run the same assertions against this
fake and against the real Resolve, so whenever the two disagree, the fake is the one that's wrong.

Mimicked quirks: failure is `None`/`False` rather than an exception; timelines start at 01:00:00:00
(3600 * fps); `endFrame` and `GetEnd()` are exclusive; source frames are conformed to the timeline
rate (duration floors); mark in/out are absolute and inclusive; markers are relative; duplicating a
timeline gives items new unique ids but keeps their markers.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

_ids = itertools.count(1)

MediaInfo = Callable[[str], tuple[float, int, bool]]  # path -> (fps, frames, has_audio)

ITEM_PROPERTIES = {
    "Pan": 0.0,
    "Tilt": 0.0,
    "ZoomX": 1.0,
    "ZoomY": 1.0,
    "ZoomGang": True,
    "RotationAngle": 0.0,
    "AnchorPointX": 0.0,
    "AnchorPointY": 0.0,
    "Pitch": 0.0,
    "Yaw": 0.0,
    "FlipX": False,
    "FlipY": False,
    "CropLeft": 0.0,
    "CropRight": 0.0,
    "CropTop": 0.0,
    "CropBottom": 0.0,
    "CropSoftness": 0.0,
    "CropRetain": False,
    "DynamicZoomEase": 0,
    "CompositeMode": 0,
    "Opacity": 100.0,
    "Distortion": 0.0,
    "RetimeProcess": 0,
    "MotionEstimation": 0,
    "Scaling": 0,
    "ResizeFilter": 0,
}


def _probe_media(path: str) -> tuple[float, int, bool]:
    from index.vod import probe  # deferred: only the fake's default needs ffprobe

    info = probe(path)
    return float(info.fps), int(round(info.duration_s * float(info.fps))), info.has_audio


@dataclass
class FakeMediaPoolItem:
    path: str
    fps: float
    frames: int
    has_audio: bool

    def GetClipProperty(self, key: str | None = None) -> Any:  # noqa: N802
        props = {
            "File Path": self.path,
            "FPS": self.fps,
            "Frames": str(self.frames),
            "Clip Name": self.path.split("/")[-1],
        }
        return props if key is None else props.get(key, "")

    def GetName(self) -> str:  # noqa: N802
        return self.path.split("/")[-1]


@dataclass
class FakeFolder:
    name: str
    subfolders: list[FakeFolder] = field(default_factory=lambda: list[FakeFolder]())
    clips: list[FakeMediaPoolItem] = field(default_factory=lambda: list[FakeMediaPoolItem]())

    def GetName(self) -> str:  # noqa: N802
        return self.name

    def GetSubFolderList(self) -> list[FakeFolder]:  # noqa: N802
        return list(self.subfolders)

    def GetClipList(self) -> list[FakeMediaPoolItem]:  # noqa: N802
        return list(self.clips)


class FakeSpline:
    def __init__(self) -> None:
        self.keys: dict[int, float] = {}

    def __setitem__(self, frame: int, value: float) -> None:
        self.keys[int(frame)] = float(value)


class FakeTool:
    def __init__(self, kind: str, name: str) -> None:
        self.__dict__["kind"] = kind
        self.__dict__["name"] = name
        self.__dict__["inputs"] = {}
        self.Output = f"{name}.Output"

    def __setattr__(self, key: str, value: Any) -> None:
        self.__dict__["inputs"][key] = value

    def __getattr__(self, key: str) -> Any:
        try:
            return self.__dict__["inputs"][key]
        except KeyError:
            raise AttributeError(key) from None


class FakeComp:
    def __init__(self) -> None:
        self.tools: dict[str, FakeTool] = {
            "MediaIn1": FakeTool("MediaIn", "MediaIn1"),
            "MediaOut1": FakeTool("MediaOut", "MediaOut1"),
        }

    def FindTool(self, name: str) -> FakeTool | None:  # noqa: N802
        return self.tools.get(name)

    def AddTool(self, kind: str, x: int = 0, y: int = 0) -> FakeTool:  # noqa: N802, ARG002
        n = sum(1 for t in self.tools.values() if t.kind == kind) + 1
        tool = FakeTool(kind, f"{kind}{n}")
        self.tools[tool.name] = tool
        return tool

    def BezierSpline(self) -> FakeSpline:  # noqa: N802
        return FakeSpline()


@dataclass
class FakeTimelineItem:
    media: FakeMediaPoolItem
    start: int  # absolute
    end: int  # absolute, exclusive
    source_start: int
    source_end: int
    uid: str = field(default_factory=lambda: f"item-{next(_ids)}")
    props: dict[str, Any] = field(default_factory=lambda: dict(ITEM_PROPERTIES))
    markers: dict[int, dict[str, Any]] = field(default_factory=lambda: dict[int, dict[str, Any]]())
    comps: list[FakeComp] = field(default_factory=lambda: list[FakeComp]())
    color: str = ""
    enabled: bool = True

    def copy(self) -> FakeTimelineItem:
        return FakeTimelineItem(
            self.media, self.start, self.end, self.source_start, self.source_end,
            props=dict(self.props), markers={k: dict(v) for k, v in self.markers.items()},
        )  # fmt: skip

    def GetName(self) -> str:  # noqa: N802
        return self.media.GetName()

    def GetStart(self) -> int:  # noqa: N802
        return self.start

    def GetEnd(self) -> int:  # noqa: N802
        return self.end

    def GetDuration(self) -> int:  # noqa: N802
        return self.end - self.start

    def GetSourceStartFrame(self) -> int:  # noqa: N802
        return self.source_start

    def GetSourceEndFrame(self) -> int:  # noqa: N802
        return self.source_end

    def GetMediaPoolItem(self) -> FakeMediaPoolItem:  # noqa: N802
        return self.media

    def GetUniqueId(self) -> str:  # noqa: N802
        return self.uid

    def GetProperty(self, key: str | None = None) -> Any:  # noqa: N802
        return dict(self.props) if key is None else self.props.get(key)

    def SetProperty(self, key: str, value: Any) -> bool:  # noqa: N802
        if key not in self.props:
            return False
        self.props[key] = value
        return True

    def AddMarker(self, frame: int, color: str, name: str, note: str, duration: int, custom_data: str = "") -> bool:  # noqa: N802
        if frame in self.markers or frame < 0 or frame >= self.end - self.start:
            return False
        self.markers[frame] = {
            "color": color,
            "name": name,
            "note": note,
            "duration": duration,
            "customData": custom_data,
        }
        return True

    def GetMarkers(self) -> dict[int, dict[str, Any]]:  # noqa: N802
        return {k: dict(v) for k, v in self.markers.items()}

    def SetClipColor(self, color: str) -> bool:  # noqa: N802
        self.color = color
        return True

    def SetClipEnabled(self, enabled: bool) -> bool:  # noqa: N802
        self.enabled = enabled
        return True

    def GetClipEnabled(self) -> bool:  # noqa: N802
        return self.enabled

    def AddFusionComp(self) -> FakeComp:  # noqa: N802
        comp = FakeComp()
        self.comps.append(comp)
        return comp

    def GetFusionCompCount(self) -> int:  # noqa: N802
        return len(self.comps)

    def SetCDL(self, cdl: dict[str, str]) -> bool:  # noqa: N802
        self.props["_cdl"] = dict(cdl)
        return True

    def SetLUT(self, node: int, path: str) -> bool:  # noqa: N802
        self.props["_lut"] = (node, path)
        return True


class FakeTimeline:
    def __init__(self, name: str, project_fps: float, project: FakeProject) -> None:
        self.name = name
        self.project = project
        self.settings: dict[str, str] = {"timelineFrameRate": _fmt(project_fps), "useCustomSettings": "0"}
        self.tracks: dict[str, list[list[FakeTimelineItem]]] = {"video": [[]], "audio": [[]], "subtitle": []}
        self.track_names: dict[tuple[str, int], str] = {}
        self.markers: dict[int, dict[str, Any]] = {}
        self.mark: dict[str, dict[str, int]] = {}
        self.has_items = False

    @property
    def fps(self) -> float:
        return float(self.settings["timelineFrameRate"])

    def GetName(self) -> str:  # noqa: N802
        return self.name

    def GetStartFrame(self) -> int:  # noqa: N802
        return 3600 * round(self.fps)

    def GetEndFrame(self) -> int:  # noqa: N802
        ends = [i.end for kind in self.tracks.values() for t in kind for i in t]
        return max(ends, default=self.GetStartFrame())

    def GetSetting(self, key: str | None = None) -> Any:  # noqa: N802
        if key is None:
            return dict(self.settings)
        v = self.settings.get(key, "")
        return float(v) if key == "timelineFrameRate" else v

    def SetSetting(self, key: str, value: str) -> bool:  # noqa: N802
        if key == "timelineFrameRate" and self.has_items:
            return False  # Resolve locks the rate once the timeline has media
        self.settings[key] = str(value)
        return True

    def GetTrackCount(self, kind: str) -> int:  # noqa: N802
        return len(self.tracks.get(kind, []))

    def AddTrack(self, kind: str, sub_type: str | None = None) -> bool:  # noqa: N802, ARG002
        if kind not in self.tracks:
            return False
        self.tracks[kind].append([])
        return True

    def SetTrackName(self, kind: str, index: int, name: str) -> bool:  # noqa: N802
        if not 1 <= index <= self.GetTrackCount(kind):
            return False
        self.track_names[(kind, index)] = name
        return True

    def GetTrackName(self, kind: str, index: int) -> str:  # noqa: N802
        return self.track_names.get((kind, index), f"{kind[0].upper()}{index}")

    def GetItemListInTrack(self, kind: str, index: int) -> list[FakeTimelineItem] | None:  # noqa: N802
        if not 1 <= index <= self.GetTrackCount(kind):
            return None
        return sorted(self.tracks[kind][index - 1], key=lambda i: i.start)

    def DeleteClips(self, items: list[FakeTimelineItem], ripple: bool = False) -> bool:  # noqa: N802, ARG002
        ids = {id(i) for i in items}
        found = 0
        for kind in self.tracks.values():
            for t in kind:
                before = len(t)
                t[:] = [i for i in t if id(i) not in ids]
                found += before - len(t)
        return found == len(items)

    def SetMarkInOut(self, mark_in: int, mark_out: int, kind: str = "all") -> bool:  # noqa: N802
        if mark_out < mark_in:
            return False
        for k in ("video", "audio") if kind == "all" else (kind,):
            self.mark[k] = {"in": mark_in, "out": mark_out}
        return True

    def GetMarkInOut(self) -> dict[str, dict[str, int]]:  # noqa: N802
        return {k: dict(v) for k, v in self.mark.items()}

    def SetCurrentTimecode(self, tc: str) -> bool:  # noqa: N802
        parts = tc.split(":")
        if len(parts) != 4 or not all(p.isdigit() for p in parts):
            return False
        self.timecode = tc
        return True

    def GetCurrentTimecode(self) -> str:  # noqa: N802
        return getattr(self, "timecode", "01:00:00:00")

    def AddMarker(self, frame: int, color: str, name: str, note: str, duration: int, custom_data: str = "") -> bool:  # noqa: N802
        if frame in self.markers or frame < 0:
            return False
        self.markers[frame] = {
            "color": color,
            "name": name,
            "note": note,
            "duration": duration,
            "customData": custom_data,
        }
        return True

    def GetMarkers(self) -> dict[int, dict[str, Any]]:  # noqa: N802
        return {k: dict(v) for k, v in self.markers.items()}

    def GetMarkerByCustomData(self, custom_data: str) -> dict[int, dict[str, Any]]:  # noqa: N802
        return {k: dict(v) for k, v in self.markers.items() if v["customData"] == custom_data}

    def DeleteMarkerByCustomData(self, custom_data: str) -> bool:  # noqa: N802
        hit = [k for k, v in self.markers.items() if v["customData"] == custom_data]
        for k in hit:
            del self.markers[k]
        return bool(hit)

    def DuplicateTimeline(self, name: str) -> FakeTimeline | None:  # noqa: N802
        """Copies items with new unique ids; item markers (customData) survive (ADR 0003)."""
        if any(t.name == name for t in self.project.timelines):
            return None
        dup = FakeTimeline(name, self.fps, self.project)
        dup.settings = dict(self.settings)
        dup.markers = {k: dict(v) for k, v in self.markers.items()}
        dup.track_names = dict(self.track_names)
        dup.has_items = self.has_items
        for kind, tracks in self.tracks.items():
            dup.tracks[kind] = [[i.copy() for i in t] for t in tracks]
        self.project.timelines.append(dup)
        return dup


def _fmt(fps: float) -> str:
    return str(int(fps)) if fps == int(fps) else f"{fps:.3f}".rstrip("0")


class FakeMediaPool:
    def __init__(self, project: FakeProject, media_info: MediaInfo) -> None:
        self.project = project
        self.root = FakeFolder("Master")
        self.current = self.root
        self.media_info = media_info

    def GetRootFolder(self) -> FakeFolder:  # noqa: N802
        return self.root

    def AddSubFolder(self, parent: FakeFolder, name: str) -> FakeFolder:  # noqa: N802
        f = FakeFolder(name)
        parent.subfolders.append(f)
        return f

    def SetCurrentFolder(self, folder: FakeFolder) -> bool:  # noqa: N802
        self.current = folder
        return True

    def GetCurrentFolder(self) -> FakeFolder:  # noqa: N802
        return self.current

    def ImportMedia(self, paths: list[str]) -> list[FakeMediaPoolItem]:  # noqa: N802
        out: list[FakeMediaPoolItem] = []
        for p in paths:
            try:
                fps, frames, audio = self.media_info(p)
            except Exception:  # noqa: BLE001
                continue  # Resolve silently skips files it can't read
            item = FakeMediaPoolItem(p, fps, frames, audio)
            self.current.clips.append(item)
            out.append(item)
        return out

    def CreateEmptyTimeline(self, name: str) -> FakeTimeline | None:  # noqa: N802
        if any(t.name == name for t in self.project.timelines):
            return None
        tl = FakeTimeline(name, float(self.project.settings["timelineFrameRate"]), self.project)
        self.project.timelines.append(tl)
        self.project.current_timeline = tl
        return tl

    def DeleteTimelines(self, timelines: list[FakeTimeline]) -> bool:  # noqa: N802
        before = len(self.project.timelines)
        self.project.timelines = [t for t in self.project.timelines if t not in timelines]
        if self.project.current_timeline in timelines:
            self.project.current_timeline = self.project.timelines[0] if self.project.timelines else None
        return before - len(self.project.timelines) == len(timelines)

    def AppendToTimeline(self, infos: list[dict[str, Any]]) -> list[FakeTimelineItem] | None:  # noqa: N802
        tl = self.project.current_timeline
        if tl is None:
            return None
        placed: list[FakeTimelineItem] = []
        rec = tl.GetEndFrame()
        for info in infos:
            m: FakeMediaPoolItem = info["mediaPoolItem"]
            s, e = int(info.get("startFrame", 0)), int(info.get("endFrame", m.frames))
            ratio = tl.fps / m.fps
            dur = math.floor((e - s) * ratio + 1e-9)
            if dur <= 0 or s < 0 or e > m.frames:
                return None if not placed else placed
            start = int(info.get("recordFrame", rec))
            src_end = s + round(dur / ratio)
            kind = info.get("mediaType")
            track = int(info.get("trackIndex", 1))
            made: list[FakeTimelineItem] = []
            if kind in (None, 1):
                if track > tl.GetTrackCount("video"):
                    return None
                made.append(FakeTimelineItem(m, start, start + dur, s, src_end))
                tl.tracks["video"][track - 1].append(made[-1])
            if (kind in (None, 2)) and m.has_audio:
                a_track = track if kind == 2 else 1
                if a_track > tl.GetTrackCount("audio"):
                    return None
                tl.tracks["audio"][a_track - 1].append(FakeTimelineItem(m, start, start + dur, s, src_end))
                if kind == 2:
                    made.append(tl.tracks["audio"][a_track - 1][-1])
            if not made:
                return None
            placed.append(made[0])
            rec = start + dur
            tl.has_items = True
        return placed


class FakeProject:
    def __init__(self, name: str, media_info: MediaInfo) -> None:
        self.name = name
        self.settings: dict[str, str] = {"timelineFrameRate": "24"}
        self.timelines: list[FakeTimeline] = []
        self.current_timeline: FakeTimeline | None = None
        self.pool = FakeMediaPool(self, media_info)
        self.render_jobs: dict[str, dict[str, Any]] = {}
        self.render_settings: dict[str, Any] = {}
        self.render_format: tuple[str, str] = ("mp4", "H264")
        self.rendered: list[dict[str, Any]] = []

    def GetName(self) -> str:  # noqa: N802
        return self.name

    def GetMediaPool(self) -> FakeMediaPool:  # noqa: N802
        return self.pool

    def GetSetting(self, key: str | None = None) -> Any:  # noqa: N802
        return dict(self.settings) if key is None else self.settings.get(key, "")

    def SetSetting(self, key: str, value: str) -> bool:  # noqa: N802
        self.settings[key] = str(value)
        return True

    def GetTimelineCount(self) -> int:  # noqa: N802
        return len(self.timelines)

    def GetTimelineByIndex(self, index: int) -> FakeTimeline | None:  # noqa: N802
        return self.timelines[index - 1] if 1 <= index <= len(self.timelines) else None

    def GetCurrentTimeline(self) -> FakeTimeline | None:  # noqa: N802
        return self.current_timeline

    def SetCurrentTimeline(self, tl: FakeTimeline) -> bool:  # noqa: N802
        if tl not in self.timelines:
            return False
        self.current_timeline = tl
        return True

    def SetCurrentRenderFormatAndCodec(self, fmt: str, codec: str) -> bool:  # noqa: N802
        self.render_format = (fmt, codec)
        return True

    def SetRenderSettings(self, settings: dict[str, Any]) -> bool:  # noqa: N802
        self.render_settings.update(settings)
        return True

    def AddRenderJob(self) -> str:  # noqa: N802
        jid = f"job-{next(_ids)}"
        tl = self.current_timeline
        self.render_jobs[jid] = {
            "timeline": tl.name if tl else None,
            **self.render_settings,
            "format": self.render_format,
        }
        return jid

    def DeleteRenderJob(self, job_id: str) -> bool:  # noqa: N802
        return self.render_jobs.pop(job_id, None) is not None

    def StartRendering(self, job_ids: list[str]) -> bool:  # noqa: N802
        if not all(j in self.render_jobs for j in job_ids):
            return False
        self.rendered += [self.render_jobs[j] for j in job_ids]
        return True

    def StopRendering(self) -> bool:  # noqa: N802
        return True

    def IsRenderingInProgress(self) -> bool:  # noqa: N802
        return False

    def GetRenderJobStatus(self, job_id: str) -> dict[str, Any]:  # noqa: N802
        if job_id not in self.render_jobs:
            return {}
        return {"JobStatus": "Complete", "CompletionPercentage": 100}


class FakeProjectManager:
    def __init__(self, media_info: MediaInfo) -> None:
        self.projects: dict[str, FakeProject] = {}
        self.media_info = media_info
        self.current = self._make("Untitled Project")

    def _make(self, name: str) -> FakeProject:
        p = FakeProject(name, self.media_info)
        self.projects[name] = p
        return p

    def GetCurrentProject(self) -> FakeProject:  # noqa: N802
        return self.current

    def LoadProject(self, name: str) -> FakeProject | None:  # noqa: N802
        p = self.projects.get(name)
        if p is not None:
            self.current = p
        return p

    def CreateProject(self, name: str) -> FakeProject | None:  # noqa: N802
        if name in self.projects:
            return None
        self.current = self._make(name)
        return self.current

    def SaveProject(self) -> bool:  # noqa: N802
        return True


class FakeResolve:
    def __init__(self, media_info: MediaInfo | None = None) -> None:
        self.pm = FakeProjectManager(media_info or _probe_media)

    def GetProductName(self) -> str:  # noqa: N802
        return "DaVinci Resolve Studio"

    def GetVersionString(self) -> str:  # noqa: N802
        return "21.0.3.7 (fake)"

    def GetProjectManager(self) -> FakeProjectManager:  # noqa: N802
        return self.pm

    def Quit(self) -> None:  # noqa: N802
        return None


__all__ = ["FakeResolve", "MediaInfo"]
