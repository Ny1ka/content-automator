"""Typed handles over the Resolve scripting objects.

Conventions (measured on Studio 21.0.3; contract tests pin them):
- Record frames in and out of this layer are **relative to the timeline start** and spans are
  **half-open** like the IR (`AppendToTimeline`'s `endFrame` and `TimelineItem.GetEnd()` are exclusive).
- Source frames are in the media's own frame rate; Resolve conforms them to the timeline rate.
- Every call goes through `_call.call`, so a `None`/`False` from Resolve raises `ResolveCallFailed`.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any, Literal

from ._call import anything, as_dict, as_list, call, non_empty, ok
from .errors import ProjectGuardError, ResolveCallFailed

TrackKind = Literal["video", "audio", "subtitle"]
MediaType = Literal["both", "video", "audio"]
_MEDIA_TYPE = {"video": 1, "audio": 2}


def fps_setting(fps: Fraction) -> str:
    """Resolve's `timelineFrameRate` string: '30', '29.97', '23.976', '59.94'."""
    if fps.denominator == 1:
        return str(fps.numerator)
    if fps.denominator == 1001:
        return f"{fps.numerator / 1001:.3f}".rstrip("0").rstrip(".")
    return f"{float(fps):.3f}".rstrip("0").rstrip(".")


def frames_to_tc(frame: int, fps: float) -> str:
    """Absolute frame → non-drop-frame timecode HH:MM:SS:FF."""
    rate = max(1, round(fps))
    f, s = frame % rate, frame // rate
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}:{f:02d}"


class ResolveApp:
    def __init__(self, raw: Any) -> None:
        self.raw = raw

    @property
    def product(self) -> str:
        return str(call(self.raw, "GetProductName"))

    @property
    def version(self) -> str:
        return str(call(self.raw, "GetVersionString"))

    @property
    def is_studio(self) -> bool:
        return "Studio" in self.product

    def _pm(self) -> Any:
        return call(self.raw, "GetProjectManager")

    def current_project(self) -> Project | None:
        raw = call(self._pm(), "GetCurrentProject", accept=anything)
        return Project(raw) if raw else None

    def open_project(self, name: str, *, create: bool = True, allow: Callable[[str], bool] | None = None) -> Project:
        """Make `name` the current project (loading or creating it). `allow` guards which names may be touched."""
        if allow is not None and not allow(name):
            raise ProjectGuardError(f"project {name!r} is outside the allowed set")
        cur = self.current_project()
        if cur is not None and cur.name == name:
            return cur
        pm = self._pm()
        raw = call(pm, "LoadProject", name, accept=anything)
        if not raw:
            if not create:
                raise ResolveCallFailed("LoadProject", (name,), raw)
            raw = call(pm, "CreateProject", name)
        return Project(raw)

    def save_project(self) -> None:
        call(self._pm(), "SaveProject")


class Project:
    def __init__(self, raw: Any) -> None:
        self.raw = raw

    @property
    def name(self) -> str:
        return str(call(self.raw, "GetName"))

    @property
    def media_pool(self) -> MediaPool:
        return MediaPool(call(self.raw, "GetMediaPool"), self)

    def setting(self, key: str) -> Any:
        return call(self.raw, "GetSetting", key, accept=anything)

    def timelines(self) -> list[Timeline]:
        n = int(call(self.raw, "GetTimelineCount", accept=anything) or 0)
        return [Timeline(call(self.raw, "GetTimelineByIndex", i)) for i in range(1, n + 1)]

    def timeline(self, name: str) -> Timeline | None:
        return next((t for t in self.timelines() if t.name == name), None)

    def current_timeline(self) -> Timeline | None:
        raw = call(self.raw, "GetCurrentTimeline", accept=anything)
        return Timeline(raw) if raw else None

    def set_current(self, tl: Timeline) -> None:
        call(self.raw, "SetCurrentTimeline", tl.raw)

    # ------------------------------------------------------------ render
    def queue_render(
        self,
        tl: Timeline,
        out_dir: Path,
        name: str,
        *,
        fmt: str = "mp4",
        codec: str = "H264",
        settings: dict[str, Any] | None = None,
    ) -> str:
        self.set_current(tl)
        call(self.raw, "SetCurrentRenderFormatAndCodec", fmt, codec)
        out_dir.mkdir(parents=True, exist_ok=True)
        merged: dict[str, Any] = {"SelectAllFrames": True, "TargetDir": str(out_dir), "CustomName": name}
        merged.update(settings or {})
        call(self.raw, "SetRenderSettings", merged)
        return str(call(self.raw, "AddRenderJob"))

    def render(
        self, job_id: str, *, timeout_s: float = 3600, progress: Callable[[float], None] | None = None
    ) -> dict[str, Any]:
        """Start one queued job and block until it finishes. Returns Resolve's final job status."""
        call(self.raw, "StartRendering", [job_id])
        deadline = time.monotonic() + timeout_s
        while call(self.raw, "IsRenderingInProgress", accept=anything):
            if time.monotonic() > deadline:
                call(self.raw, "StopRendering", accept=anything)
                raise ResolveCallFailed("StartRendering", (job_id,), "timeout")
            if progress is not None:
                st = as_dict(call(self.raw, "GetRenderJobStatus", job_id, accept=anything))
                progress(float(st.get("CompletionPercentage", 0)) / 100)
            time.sleep(0.5)
        status = as_dict(call(self.raw, "GetRenderJobStatus", job_id))
        if status.get("JobStatus") != "Complete":
            raise ResolveCallFailed("render", (job_id,), status)
        return status

    def delete_render_job(self, job_id: str) -> None:
        call(self.raw, "DeleteRenderJob", job_id, accept=anything)


class Folder:
    def __init__(self, raw: Any) -> None:
        self.raw = raw

    @property
    def name(self) -> str:
        return str(call(self.raw, "GetName"))

    def subfolders(self) -> list[Folder]:
        return [Folder(r) for r in as_list(call(self.raw, "GetSubFolderList", accept=anything))]

    def clips(self) -> list[MediaItem]:
        return [MediaItem(r) for r in as_list(call(self.raw, "GetClipList", accept=anything))]


class MediaItem:
    def __init__(self, raw: Any) -> None:
        self.raw = raw

    def prop(self, key: str) -> str:
        return str(call(self.raw, "GetClipProperty", key, accept=anything) or "")

    @property
    def path(self) -> str:
        return self.prop("File Path")

    @property
    def fps(self) -> float:
        return float(self.prop("FPS") or 0)

    @property
    def frames(self) -> int:
        return int(self.prop("Frames") or 0)


@dataclass(frozen=True)
class AppendSpec:
    """One `AppendToTimeline` clip: source [source_in, source_out) placed at relative `record` on `track`.

    Leave the source range as None to place the whole clip (audio files, stills).
    """

    media: MediaItem
    source_in: int | None
    source_out: int | None
    track: int = 1
    record: int = 0
    media_type: MediaType = "both"


class MediaPool:
    def __init__(self, raw: Any, project: Project) -> None:
        self.raw = raw
        self.project = project

    def root(self) -> Folder:
        return Folder(call(self.raw, "GetRootFolder"))

    def folder(self, path: str) -> Folder:
        """Find or create a bin by slash path under the root, e.g. 'CA/Source'."""
        cur = self.root()
        for part in (p for p in path.split("/") if p):
            found = next((f for f in cur.subfolders() if f.name == part), None)
            cur = found or Folder(call(self.raw, "AddSubFolder", cur.raw, part))
        return cur

    def import_media(self, paths: Sequence[str | Path], folder: Folder) -> list[MediaItem]:
        """Import into `folder`, reusing clips already there (matched by file path). Order follows `paths`."""
        want = [str(Path(p).resolve()) for p in paths]
        have = {c.path: c for c in folder.clips()}
        missing = [p for p in dict.fromkeys(want) if p not in have]
        if missing:
            call(self.raw, "SetCurrentFolder", folder.raw)
            got = [MediaItem(r) for r in call(self.raw, "ImportMedia", missing, accept=non_empty)]
            if len(got) != len(missing):
                raise ResolveCallFailed("ImportMedia", (missing,), f"{len(got)} of {len(missing)} imported")
            have.update({c.path: c for c in got})
        return [have[p] for p in want]

    def create_timeline(self, name: str, *, fps: Fraction, width: int, height: int) -> Timeline:
        """Empty timeline with its own frame rate and resolution (ADR 0002: never inherit the project's)."""
        tl = Timeline(call(self.raw, "CreateEmptyTimeline", name))
        for key, value in (
            ("useCustomSettings", "1"),
            ("timelineFrameRate", fps_setting(fps)),
            ("timelineResolutionWidth", str(width)),
            ("timelineResolutionHeight", str(height)),
        ):
            call(tl.raw, "SetSetting", key, value)
        got = float(tl.setting("timelineFrameRate") or 0)
        if abs(got - float(fps)) > 0.01:
            raise ResolveCallFailed("SetSetting", ("timelineFrameRate", fps_setting(fps)), got)
        return tl

    def import_timeline_file(self, path: str | Path, *, name: str, media: Sequence[str | Path]) -> Timeline:
        """Import an interchange file (OTIO, FCPXML, EDL, AAF) as a new timeline, linked to `media`.

        The files go into a bin named after the timeline first, and the importer links to that bin.
        Resolve's own `importSourceClips` looks only in the file's folder and blocks the call while it
        walks it (ADR 0037), so it stays off."""
        bin_ = self.folder(f"CA/Imported/{name}")
        self.import_media(media, bin_)
        opts = {"timelineName": name, "importSourceClips": False, "sourceClipsFolders": [bin_.raw]}
        return Timeline(call(self.raw, "ImportTimelineFromFile", str(Path(path).resolve()), opts))

    def delete_timelines(self, timelines: Iterable[Timeline]) -> None:
        raws = [t.raw for t in timelines]
        if raws:
            call(self.raw, "DeleteTimelines", raws)

    def append(self, tl: Timeline, specs: Sequence[AppendSpec]) -> list[TimelineItem]:
        """Place clips at explicit record frames. Returns one item per spec (the video item when both)."""
        if not specs:
            return []
        self.project.set_current(tl)
        start = tl.start_frame
        infos: list[dict[str, Any]] = []
        for s in specs:
            info: dict[str, Any] = {
                "mediaPoolItem": s.media.raw,
                "trackIndex": s.track,
                "recordFrame": start + s.record,
            }
            if s.source_in is not None or s.source_out is not None:
                if s.source_in is None or s.source_out is None or s.source_out <= s.source_in:
                    raise ResolveCallFailed("AppendToTimeline", (s.source_in, s.source_out), "empty source range")
                info["startFrame"] = s.source_in
                info["endFrame"] = s.source_out
            if s.media_type != "both":
                info["mediaType"] = _MEDIA_TYPE[s.media_type]
            infos.append(info)
        raws = call(self.raw, "AppendToTimeline", infos, accept=non_empty)
        items = [TimelineItem(r, start) for r in raws if r]
        if len(items) != len(specs):
            raise ResolveCallFailed("AppendToTimeline", (infos,), f"{len(items)} of {len(specs)} placed")
        return items


class Timeline:
    def __init__(self, raw: Any) -> None:
        self.raw = raw
        self._start: int | None = None

    @property
    def name(self) -> str:
        return str(call(self.raw, "GetName"))

    @property
    def start_frame(self) -> int:
        if self._start is None:
            self._start = int(call(self.raw, "GetStartFrame", accept=lambda r: r is not None))
        return self._start

    @property
    def end_frame(self) -> int:
        """Relative, exclusive."""
        return int(call(self.raw, "GetEndFrame", accept=lambda r: r is not None)) - self.start_frame

    def setting(self, key: str) -> Any:
        return call(self.raw, "GetSetting", key, accept=anything)

    @property
    def fps(self) -> float:
        return float(self.setting("timelineFrameRate") or 0)

    def track_count(self, kind: TrackKind) -> int:
        return int(call(self.raw, "GetTrackCount", kind, accept=lambda r: r is not None))

    def ensure_tracks(self, kind: TrackKind, n: int, *, audio_type: str = "stereo") -> None:
        while self.track_count(kind) < n:
            if kind == "audio":
                call(self.raw, "AddTrack", kind, audio_type)
            else:
                call(self.raw, "AddTrack", kind)

    def set_track_name(self, kind: TrackKind, index: int, name: str) -> None:
        call(self.raw, "SetTrackName", kind, index, name)

    def items(self, kind: TrackKind, index: int) -> list[TimelineItem]:
        start = self.start_frame
        return [
            TimelineItem(r, start) for r in as_list(call(self.raw, "GetItemListInTrack", kind, index, accept=anything))
        ]

    def delete_items(self, items: Sequence[TimelineItem], *, ripple: bool = False) -> None:
        if items:
            call(self.raw, "DeleteClips", [i.raw for i in items], ripple)

    def mark_in_out(self) -> tuple[int, int] | None:
        """Video In/Out as a relative half-open span, or None when unset (ADR 0003: Resolve gives absolute)."""
        got = as_dict(call(self.raw, "GetMarkInOut", accept=anything))
        v = as_dict(got.get("video"))
        if "in" not in v or "out" not in v:
            return None
        return int(v["in"]) - self.start_frame, int(v["out"]) - self.start_frame + 1

    def set_mark_in_out(self, start: int, end: int) -> None:
        """Set In/Out from a relative half-open span (Resolve's Out mark is inclusive)."""
        call(self.raw, "SetMarkInOut", self.start_frame + start, self.start_frame + end - 1)

    def set_playhead(self, frame: int) -> None:
        """Move the playhead to a relative frame (non-drop timecode; OBS records whole-number rates)."""
        call(self.raw, "SetCurrentTimecode", frames_to_tc(self.start_frame + frame, self.fps))

    def playhead_tc(self) -> str:
        return str(call(self.raw, "GetCurrentTimecode", accept=non_empty))

    def markers(self) -> dict[int, dict[str, Any]]:
        """Timeline markers keyed by relative frame (Resolve already reports them relative)."""
        got = as_dict(call(self.raw, "GetMarkers", accept=anything))
        return {int(k): dict(v) for k, v in got.items()}

    def add_marker(
        self,
        frame: int,
        *,
        color: str = "Blue",
        name: str = "",
        note: str = "",
        duration: int = 1,
        custom_data: str = "",
    ) -> None:
        call(self.raw, "AddMarker", frame, color, name, note, duration, custom_data)

    def delete_marker(self, custom_data: str) -> bool:
        """Delete the timeline markers carrying `custom_data`. False when there were none (not an error)."""
        return bool(call(self.raw, "DeleteMarkerByCustomData", custom_data, accept=anything))

    def duplicate(self, name: str) -> Timeline:
        return Timeline(call(self.raw, "DuplicateTimeline", name))


class TimelineItem:
    def __init__(self, raw: Any, timeline_start: int) -> None:
        self.raw = raw
        self._t0 = timeline_start

    @property
    def name(self) -> str:
        return str(call(self.raw, "GetName", accept=anything) or "")

    @property
    def start(self) -> int:
        return int(call(self.raw, "GetStart", accept=lambda r: r is not None)) - self._t0

    @property
    def end(self) -> int:
        return int(call(self.raw, "GetEnd", accept=lambda r: r is not None)) - self._t0

    @property
    def source_start(self) -> int:
        return int(call(self.raw, "GetSourceStartFrame", accept=lambda r: r is not None))

    @property
    def source_end(self) -> int:
        return int(call(self.raw, "GetSourceEndFrame", accept=lambda r: r is not None))

    @property
    def media(self) -> MediaItem | None:
        raw = call(self.raw, "GetMediaPoolItem", accept=anything)
        return MediaItem(raw) if raw else None

    def prop(self, key: str) -> Any:
        return call(self.raw, "GetProperty", key, accept=anything)

    def set_props(self, props: dict[str, Any]) -> None:
        for k, v in props.items():
            call(self.raw, "SetProperty", k, v)

    def add_marker(
        self, frame: int, *, custom_data: str, color: str = "Blue", name: str = "ca", note: str = ""
    ) -> None:
        call(self.raw, "AddMarker", frame, color, name, note, 1, custom_data)

    def custom_data(self) -> list[str]:
        got = as_dict(call(self.raw, "GetMarkers", accept=anything))
        return [str(v.get("customData", "")) for _, v in sorted(got.items()) if v.get("customData")]

    def set_clip_color(self, color: str) -> None:
        call(self.raw, "SetClipColor", color, accept=anything)

    def set_enabled(self, enabled: bool) -> None:
        """Enable or disable the item (a disabled item never renders). Raises if Resolve refuses."""
        call(self.raw, "SetClipEnabled", enabled)

    def add_fusion_zoom(self, size: Sequence[tuple[int, float]], pivot: tuple[float, float] = (0.5, 0.5)) -> Any:
        """MediaIn -> Transform -> MediaOut scaling about `pivot` (normalized, y down, like the IR).

        `size` keys are (comp frame, scale). Comp frames count **source** frames from the item's first frame
        (ADR 0012). A single distinct value is set statically. ADR 0004: key with `Input[frame] = v`, never
        `comp.Lock()`.
        """
        comp = call(self.raw, "AddFusionComp")
        mi = call(comp, "FindTool", "MediaIn1")
        mo = call(comp, "FindTool", "MediaOut1")
        xf = call(comp, "AddTool", "Transform", -32768, -32768)
        xf.Input = mi.Output
        mo.Input = xf.Output
        xf.Pivot = [pivot[0], 1.0 - pivot[1]]  # Fusion's y axis points up
        if len({v for _, v in size}) == 1:
            xf.Size = size[0][1]
        else:
            xf.Size = comp.BezierSpline()
            for frame, value in size:
                xf.Size[frame] = value
        return comp

    def add_fusion_blur(self, blur: float, gain: float) -> Any:
        """MediaIn -> Blur -> BrightnessContrast(Gain) -> MediaOut: the blurred fill behind a contained layer."""
        comp = call(self.raw, "AddFusionComp")
        mi = call(comp, "FindTool", "MediaIn1")
        mo = call(comp, "FindTool", "MediaOut1")
        bl = call(comp, "AddTool", "Blur", -32768, -32768)
        bc = call(comp, "AddTool", "BrightnessContrast", -32768, -32768)
        bl.Input = mi.Output
        bc.Input = bl.Output
        mo.Input = bc.Output
        bl.XBlurSize = blur
        bc.Gain = gain
        return comp

    def set_cdl(self, *, saturation: float = 1.0, node: int = 1) -> None:
        call(
            self.raw,
            "SetCDL",
            {
                "NodeIndex": str(node),
                "Slope": "1 1 1",
                "Offset": "0 0 0",
                "Power": "1 1 1",
                "Saturation": f"{saturation:g}",
            },
        )

    def set_lut(self, path: str, *, node: int = 1) -> None:
        call(self.raw, "SetLUT", node, path)

    def fusion_comp_count(self) -> int:
        return int(call(self.raw, "GetFusionCompCount", accept=lambda r: r is not None))


__all__ = [
    "AppendSpec",
    "Folder",
    "MediaItem",
    "MediaPool",
    "MediaType",
    "Project",
    "ResolveApp",
    "Timeline",
    "TimelineItem",
    "TrackKind",
    "fps_setting",
    "ok",
]
