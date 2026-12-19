"""Resolve spikes (a), (b), (c-native), (d-import), and item mapping (§6.2-3).

Every step is independent: a failure is recorded and the next step runs.
Output is one JSON report (stdout and --out). Nothing outside a dedicated
'content-automator-spike…' project is touched.

    # Resolve Studio open, External scripting = Local (Preferences › System › General)
    DYLD_LIBRARY_PATH=/opt/homebrew/Cellar/x265/4.2/lib \\
      uv run python spikes/resolve_probe.py --create-project \\
        --captions /path/to/rendered/caption/cards --out spikes/results/resolve_probe.json

    # (b), human part: set In/Out and drop a duration marker with a note on any
    # timeline in the spike project, then:
    uv run python spikes/resolve_probe.py --read-current

Flags: --run-ai also invokes DetectSceneCuts / CreateSubtitlesFromAudio /
SmartReframe on the spike timeline (slow; Studio + downloaded Extras).
"""

from __future__ import annotations

import argparse
import json
import shutil
import statistics
import subprocess
import sys
import time
import traceback
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _resolve_conn import connect, has, require_spike_project  # noqa: E402

REPORT: dict[str, Any] = {"steps": {}}
MEDIA_DIR = Path.home() / "Library" / "Application Support" / "content-automator" / "spike-media"


def step(name: str):
    def deco(fn):
        def run(*a, **kw):
            t0 = time.perf_counter()
            try:
                res = fn(*a, **kw)
                REPORT["steps"][name] = {"ok": True, "s": round(time.perf_counter() - t0, 3), **(res or {})}
                return res
            except Exception as e:  # noqa: BLE001
                REPORT["steps"][name] = {
                    "ok": False,
                    "s": round(time.perf_counter() - t0, 3),
                    "error": repr(e),
                    "trace": traceback.format_exc(limit=3),
                }
                return None

        return run

    return deco


def make_media(tmp: Path) -> Path:
    ff = shutil.which("ffmpeg")
    assert ff, "ffmpeg not found"
    out = tmp / "ca_spike_src.mov"
    subprocess.run(
        [
            ff,
            "-y",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=s=1920x1080:r=60:d=20",
            "-f",
            "lavfi",
            "-i",
            "sine=f=440:d=20",
            "-c:v",
            "prores_ks",
            "-profile:v",
            "1",
            "-c:a",
            "pcm_s16le",
            "-shortest",
            str(out),
        ],
        check=True,
    )
    return out


@step("a_identity")
def s_identity(resolve) -> dict:
    name = resolve.GetProductName()
    return {
        "product": name,
        "version": resolve.GetVersionString(),
        "studio": "Studio" in (name or ""),
        "page": resolve.GetCurrentPage(),
    }


@step("a_call_latency")
def s_latency(resolve) -> dict:
    pm = resolve.GetProjectManager()
    lat = []
    for _ in range(200):
        t0 = time.perf_counter()
        pm.GetCurrentProject()
        lat.append((time.perf_counter() - t0) * 1000)
    return {"ms_median": round(statistics.median(lat), 3), "ms_p95": round(sorted(lat)[189], 3)}


@step("build_timeline")
def s_build(project, media: Path, ctx: dict) -> dict:
    mp = project.GetMediaPool()
    root = mp.GetRootFolder()
    bin_ = mp.AddSubFolder(root, "CA_spike")
    mp.SetCurrentFolder(bin_)
    items = mp.ImportMedia([str(media)])
    assert items, f"ImportMedia returned {items!r}"
    mpi = items[0]
    fps = float(mpi.GetClipProperty("FPS"))
    name = f"CA_spike_{time.strftime('%H%M%S')}"
    tl = mp.CreateEmptyTimeline(name)
    assert tl, "CreateEmptyTimeline failed"
    project.SetCurrentTimeline(tl)
    # three cuts of the source, like Pass 1 output
    infos = [{"mediaPoolItem": mpi, "startFrame": s, "endFrame": e} for s, e in ((0, 299), (360, 659), (720, 1019))]
    appended = mp.AppendToTimeline(infos)
    for kind in ("video",) * 4:  # up to V5 per the IR track map
        tl.AddTrack(kind)
    ctx.update(mp=mp, mpi=mpi, tl=tl, bin=bin_, fps=fps)
    return {
        "timeline": name,
        "fps": fps,
        "appended": len(appended or []),
        "video_tracks": tl.GetTrackCount("video"),
        "start_frame": tl.GetStartFrame(),
    }


@step("b_mark_in_out_and_markers")
def s_marks(ctx: dict) -> dict:
    tl = ctx["tl"]
    start = tl.GetStartFrame()
    set_ok = tl.SetMarkInOut(start + 120, start + 300)
    got = tl.GetMarkInOut()
    m_ok = tl.AddMarker(200, "Yellow", "polish request", "captions bigger and yellow", 90, "req_001")
    markers = tl.GetMarkers()
    by_cd = tl.GetMarkerByCustomData("req_001")
    return {
        "SetMarkInOut": set_ok,
        "GetMarkInOut": got,
        "AddMarker": m_ok,
        "GetMarkers": {str(k): v for k, v in (markers or {}).items()},
        "GetMarkerByCustomData": by_cd,
        "note": "marker frameId is relative to timeline start; mark in/out compared against start_frame",
    }


@step("mapping_item_ids")
def s_mapping(project, ctx: dict) -> dict:
    tl = ctx["tl"]
    items = tl.GetItemListInTrack("video", 1) or []
    rows = []
    for i, it in enumerate(items):
        cd = f"clip_{i:04d}"
        ok = it.AddMarker(0, "Blue", "ir", "", 1, cd)
        rows.append(
            {
                "uid": it.GetUniqueId(),
                "start": it.GetStart(),
                "end": it.GetEnd(),
                "src_start": it.GetSourceStartFrame(),
                "src_end": it.GetSourceEndFrame(),
                "marker_ok": ok,
                "customData": it.GetMarkerCustomData(0),
            }
        )
    dup = tl.DuplicateTimeline(f"{tl.GetName()}_v2")
    dup_rows = []
    if dup:
        for it in dup.GetItemListInTrack("video", 1) or []:
            mk = it.GetMarkers() or {}
            dup_rows.append(
                {
                    "uid": it.GetUniqueId(),
                    "start": it.GetStart(),
                    "customData": [v.get("customData") for v in mk.values()],
                }
            )
        project.SetCurrentTimeline(tl)
    return {
        "items": rows,
        "duplicate": bool(dup),
        "duplicate_items": dup_rows,
        "uids_survive_duplicate": [r["uid"] for r in rows] == [r["uid"] for r in dup_rows],
        "customData_survives_duplicate": [[r["customData"]] for r in rows] == [r["customData"] for r in dup_rows],
    }


@step("c_static_zoom_property")
def s_zoom_static(ctx: dict) -> dict:
    it = (ctx["tl"].GetItemListInTrack("video", 1) or [])[1]
    before = {k: it.GetProperty(k) for k in ("ZoomX", "ZoomY", "Pan", "Tilt")}
    ok = [
        it.SetProperty("ZoomX", 1.25),
        it.SetProperty("ZoomY", 1.25),
        it.SetProperty("Pan", 200.0),
        it.SetProperty("DynamicZoomEase", 3),
    ]
    after = {k: it.GetProperty(k) for k in ("ZoomX", "ZoomY", "Pan", "DynamicZoomEase")}
    return {"set_ok": ok, "before": before, "after": after}


@step("c_fusion_keyframed_zoom")
def s_zoom_fusion(ctx: dict) -> dict:
    it = (ctx["tl"].GetItemListInTrack("video", 1) or [])[2]
    t0 = time.perf_counter()
    comp = it.AddFusionComp()
    assert comp, "AddFusionComp returned None"
    t_add = time.perf_counter() - t0
    tools = list((comp.GetToolList(False) or {}).values())
    names = [t.GetAttrs().get("TOOLS_Name") for t in tools]
    mi, mo = comp.FindTool("MediaIn1"), comp.FindTool("MediaOut1")
    xf = comp.AddTool("Transform", -32768, -32768)
    xf.Input = mi.Output
    mo.Input = xf.Output
    # Working recipe (verified by headless render, ADR 0004): attach a
    # BezierSpline and key it with Input[frame] = value, *without*
    # comp.Lock(). Lock()+SetInput(name, value, time) reads back correctly
    # but renders unzoomed.
    xf.Size = comp.BezierSpline()
    for frame, val in ((0, 1.0), (15, 1.25), (165, 1.25), (180, 1.0)):
        xf.Size[frame] = val
    keys = xf.Size.GetConnectedOutput().GetTool().GetKeyFrames() if xf.Size.GetConnectedOutput() else None
    return {
        "add_comp_s": round(t_add, 3),
        "default_tools": names,
        "size_at": {f: xf.GetInput("Size", f) for f in (0, 8, 15, 100, 180)},
        "keyframes": keys,
        "fusion_comp_count": it.GetFusionCompCount(),
    }


@step("d_caption_cards_import")
def s_captions(ctx: dict, cards_dir: Path) -> dict:
    files = sorted(str(p) for p in cards_dir.glob("cap_*.mov"))[:40]
    assert files, f"no cap_*.mov in {cards_dir}"
    mp, tl = ctx["mp"], ctx["tl"]
    t0 = time.perf_counter()
    imported = mp.ImportMedia(files) or []
    t_import = time.perf_counter() - t0
    start = tl.GetStartFrame()
    infos, rec = [], start
    for mpi in imported:
        n = int(mpi.GetClipProperty("Frames") or 72)
        infos.append({"mediaPoolItem": mpi, "startFrame": 0, "endFrame": n - 1, "trackIndex": 4, "recordFrame": rec})
        rec += n + 6
    t1 = time.perf_counter()
    placed = mp.AppendToTimeline(infos) or []
    t_place = time.perf_counter() - t1
    tilt_ok = [p.SetProperty("Tilt", -380.0) for p in placed[:3]]
    on_v4 = tl.GetItemListInTrack("video", 4) or []
    return {
        "files": len(files),
        "imported": len(imported),
        "import_s": round(t_import, 3),
        "placed": len(placed),
        "append_s": round(t_place, 3),
        "on_V4": len(on_v4),
        "first_record_frames": [p.GetStart() for p in placed[:3]],
        "tilt_ok": tilt_ok,
        "alpha_note": "verify visually that cards composite over V1 (alpha honoured)",
    }


@step("ai_api_presence")
def s_ai_presence(resolve, ctx: dict) -> dict:
    tl, mpi = ctx["tl"], ctx["mpi"]
    it = (tl.GetItemListInTrack("video", 1) or [None])[0]
    folder = ctx["bin"]
    return {
        "Timeline.DetectSceneCuts": has(tl, "DetectSceneCuts"),
        "Timeline.CreateSubtitlesFromAudio": has(tl, "CreateSubtitlesFromAudio"),
        "TimelineItem.SmartReframe": has(it, "SmartReframe"),
        "MediaPoolItem.TranscribeAudio": has(mpi, "TranscribeAudio"),
        "Folder.PerformAudioClassification": has(folder, "PerformAudioClassification"),
        "MediaPoolItem.AnalyzeForIntellisearch": has(mpi, "AnalyzeForIntellisearch"),
        "Resolve.DisableBackgroundTasksForCurrentResolveSession": has(
            resolve, "DisableBackgroundTasksForCurrentResolveSession"
        ),
    }


@step("ai_api_invoke")
def s_ai_invoke(ctx: dict) -> dict:
    tl = ctx["tl"]
    out = {}
    for label, fn in (
        ("DetectSceneCuts", tl.DetectSceneCuts),
        ("CreateSubtitlesFromAudio", tl.CreateSubtitlesFromAudio),
    ):
        t0 = time.perf_counter()
        out[label] = {"ret": fn(), "s": round(time.perf_counter() - t0, 2)}
    it = (tl.GetItemListInTrack("video", 1) or [None])[0]
    t0 = time.perf_counter()
    out["SmartReframe"] = {"ret": it.SmartReframe(), "s": round(time.perf_counter() - t0, 2)}
    out["subtitle_items"] = len(tl.GetItemListInTrack("subtitle", 1) or [])
    return out


def read_current(resolve) -> dict:
    project = resolve.GetProjectManager().GetCurrentProject()
    tl = project.GetCurrentTimeline()
    return {
        "project": project.GetName(),
        "timeline": tl.GetName(),
        "start_frame": tl.GetStartFrame(),
        "fps": tl.GetSetting("timelineFrameRate"),
        "mark_in_out": tl.GetMarkInOut(),
        "markers": {str(k): v for k, v in (tl.GetMarkers() or {}).items()},
        "playhead": tl.GetCurrentTimecode(),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--create-project", action="store_true")
    ap.add_argument("--captions", type=Path)
    ap.add_argument("--run-ai", action="store_true")
    ap.add_argument("--read-current", action="store_true")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()

    resolve, t_conn = connect()
    REPORT["connect"] = {"ok": resolve is not None, "s": round(t_conn, 3)}
    if resolve is None:
        REPORT["connect"]["hint"] = (
            "Resolve not running, or External scripting is not 'Local' "
            "(Preferences › System › General), or this edition refuses external scripting."
        )
    elif a.read_current:
        REPORT["read_current"] = read_current(resolve)
    else:
        s_identity(resolve)
        s_latency(resolve)
        project = require_spike_project(resolve, a.create_project)
        REPORT["project"] = project.GetName()
        ctx: dict = {}
        # Persistent, so the media stays online in Resolve for the visual check.
        MEDIA_DIR.mkdir(parents=True, exist_ok=True)
        media = make_media(MEDIA_DIR) if shutil.which("ffmpeg") else None
        if media and s_build(project, media, ctx) is not None:
            s_marks(ctx)
            s_mapping(project, ctx)
            s_zoom_static(ctx)
            s_zoom_fusion(ctx)
            if a.captions:
                s_captions(ctx, a.captions)
            s_ai_presence(resolve, ctx)
            if a.run_ai:
                s_ai_invoke(ctx)
        resolve.GetProjectManager().SaveProject()
    text = json.dumps(REPORT, indent=2, default=str)
    print(text)
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
