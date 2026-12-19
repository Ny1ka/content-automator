"""
01_cut_segments.py — cut a VOD down to its keep_ranges on a fresh timeline.

WHAT IT DOES
    Reads a decision JSON file, imports the VOD it names into the media pool
    if not already present, creates a new empty timeline, and appends each
    keep_range as a frame-accurate clip in order. Ranges outside keep_ranges
    (dead air, tightened pauses, cut content) are simply never added.

    If the decision carries `markers`, it also drops timeline markers: red at
    each off-topic cut join, yellow spanning each range flagged for review.

PRECONDITIONS
    - Resolve is open with a project loaded (any project — this script
      doesn't care which, it just uses whatever GetCurrentProject() returns).
    - No timeline needs to be open first — this script creates its own.
    - Run from Workspace -> Scripts -> Edit -> 01_cut_segments (this only
      works run this way, inside Resolve's own Python interpreter, which
      injects the `bmd` global — it will NOT run as a plain `python` script
      from the terminal).

INPUT — where it finds the decision file, first hit wins
    1. a path passed as an argument (works from the Resolve console)
    2. $AI_CLIPPER_DECISION_JSON
    3. decision_path.txt next to this script — written automatically by
       `python -m cli.build_decision_cli`, so the normal pipeline needs no
       hand-editing here at all
    4. DECISION_JSON_PATH below, as a manual override

    Shape (keep_ranges are seconds, source-file-relative, not timeline-relative):
        {
          "source_file": "/absolute/path/to/vod.mp4",
          "keep_ranges": [{"start": 0.0, "end": 8.0}, {"start": 16.0, "end": 25.0}],
          "markers": [{"timeline_sec": 8.0, "duration_sec": 0.0,
                       "color": "Red", "name": "CUT thanks", "note": "..."}]
        }
    `markers` is optional — a decision file without it cuts exactly as before.

OUTPUT
    A new timeline named "<vod filename>_cut_<N>" (auto-numbered to avoid
    clobbering a timeline from a previous run), containing the keep_ranges
    back to back in order. Prints a summary report to the Resolve console
    (Workspace -> Console, or the script window's own output).
"""

import json
import os
import sys

DECISION_JSON_PATH = "/path/to/your/decision.json"

# Written by `python -m cli.build_decision_cli`. Resolve's embedded
# interpreter doesn't always define __file__ depending on how a script is
# invoked, so fall back to this file's known location in the repo rather than
# raising NameError before anything useful has happened.
try:
    _SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
except NameError:
    _SCRIPT_DIR = os.path.join(os.path.expanduser("~"), "nyikacode", "content-automator",
                               "ai-clipper", "execution", "resolve_scripts")
POINTER_FILE = os.path.join(_SCRIPT_DIR, "decision_path.txt")

# Pause tightening turns a 2-hour VOD into thousands of short ranges, and one
# AppendToTimeline call per range means thousands of round trips through the
# scripting API — minutes of waiting, for no benefit. Resolve accepts a list,
# so they go over in batches instead.
BATCH_SIZE = 200


def fail(msg):
    print(f"[01_cut_segments] FAILED: {msg}")


def resolve_decision_path():
    if len(sys.argv) > 1 and sys.argv[1].strip():
        return sys.argv[1].strip(), "argument"
    env = os.environ.get("AI_CLIPPER_DECISION_JSON", "").strip()
    if env:
        return env, "$AI_CLIPPER_DECISION_JSON"
    if os.path.exists(POINTER_FILE):
        with open(POINTER_FILE) as f:
            pointed = f.read().strip()
        if pointed:
            return pointed, "decision_path.txt"
    return DECISION_JSON_PATH, "DECISION_JSON_PATH constant"


def timeline_fps(timeline, fallback):
    """Frame rate of the timeline, not of the source clip.

    Marker frames are timeline-relative, so they have to be converted with
    the timeline's own rate. Resolve creates a new timeline at the *project*
    frame rate, which is not necessarily the clip's — on a 60fps source in a
    24fps project, using the clip rate would put every marker 2.5x too far
    along. (AppendToTimeline's startFrame/endFrame are source-relative and do
    correctly use the clip rate.)
    """
    try:
        value = timeline.GetSetting("timelineFrameRate")
        if value:
            return float(value)
    except Exception:
        pass
    return fallback


def add_markers(timeline, markers, fps):
    """Place markers on the cut timeline.

    Two things this has to work around:

    - Resolve allows at most one marker per frame. Adjacent off-topic cuts can
      land on the same frame once the footage between them is gone, so an
      occupied frame is nudged forward rather than dropped.
    - AddMarker's frameId is relative to the timeline start on current
      versions, but some report needing the timeline's own start frame added.
      Rather than guess, this tries the relative form and retries with the
      offset before giving up on a marker.
    """
    try:
        start_frame = int(timeline.GetStartFrame())
    except Exception:
        start_frame = 0

    used = set()
    added = 0
    failed = 0
    for m in sorted(markers, key=lambda x: x.get("timeline_sec", 0.0)):
        frame = int(round(float(m.get("timeline_sec", 0.0)) * fps))
        while frame in used:
            frame += 1
        used.add(frame)
        duration = max(1, int(round(float(m.get("duration_sec", 0.0)) * fps)))
        color = m.get("color", "Red")
        name = m.get("name", "")
        note = m.get("note", "")

        ok = timeline.AddMarker(frame, color, name, note, duration, "")
        if not ok and start_frame:
            ok = timeline.AddMarker(start_frame + frame, color, name, note, duration, "")
        if ok:
            added += 1
        else:
            failed += 1
            print(f"[01_cut_segments]   marker rejected at frame {frame}: {color} '{name}'")

    print(f"[01_cut_segments] markers: {added} added" + (f", {failed} rejected" if failed else ""))


def main():
    resolve = bmd.scriptapp("Resolve")
    if resolve is None:
        return fail("could not get Resolve app object — is this running from Workspace > Scripts?")

    project = resolve.GetProjectManager().GetCurrentProject()
    if project is None:
        return fail("no project open in Resolve")

    decision_path, source = resolve_decision_path()
    print(f"[01_cut_segments] decision file from {source}: {decision_path}")
    if not os.path.exists(decision_path):
        return fail(
            f"decision file not found: {decision_path}\n"
            "  Run `python -m cli.build_decision_cli ...` to generate one (it points this "
            "script at its output automatically), or set DECISION_JSON_PATH at the top of this file."
        )
    with open(decision_path) as f:
        decision = json.load(f)

    vod_path = decision.get("source_file") or decision.get("vod_path")
    keep_ranges = decision.get("keep_ranges", [])
    if not vod_path or not os.path.exists(vod_path):
        return fail(f"vod_path missing or does not exist: {vod_path}")
    if not keep_ranges:
        return fail("decision has no keep_ranges — nothing to cut")

    media_pool = project.GetMediaPool()
    root_folder = media_pool.GetRootFolder()

    media_item = None
    for clip in root_folder.GetClipList():
        if clip.GetClipProperty("File Path") == vod_path:
            media_item = clip
            break

    if media_item is None:
        imported = media_pool.ImportMedia([vod_path])
        if not imported:
            return fail(f"Resolve failed to import: {vod_path}")
        media_item = imported[0]
        print(f"[01_cut_segments] imported {vod_path}")
    else:
        print(f"[01_cut_segments] reusing already-imported clip for {vod_path}")

    fps = float(media_item.GetClipProperty("FPS"))
    if fps <= 0:
        return fail(f"could not read a valid FPS from the clip (got {fps})")

    base_name = os.path.splitext(os.path.basename(vod_path))[0]
    timeline_name = f"{base_name}_cut"
    existing_names = {project.GetTimelineByIndex(i).GetName() for i in range(1, project.GetTimelineCount() + 1)}
    n = 1
    while timeline_name in existing_names:
        n += 1
        timeline_name = f"{base_name}_cut_{n}"

    timeline = media_pool.CreateEmptyTimeline(timeline_name)
    if timeline is None:
        return fail(f"Resolve refused to create timeline '{timeline_name}'")
    project.SetCurrentTimeline(timeline)

    ordered_ranges = sorted(keep_ranges, key=lambda r: r["start"])

    clip_infos = []
    skipped = 0
    total_kept_sec = 0.0
    for r in ordered_ranges:
        start_sec, end_sec = r["start"], r["end"]
        if end_sec <= start_sec:
            print(f"[01_cut_segments]   skipping invalid range {start_sec}-{end_sec} (end <= start)")
            skipped += 1
            continue
        start_frame = round(start_sec * fps)
        end_frame = round(end_sec * fps)
        if end_frame <= start_frame:
            # Only reachable in tighten mode: a keep range shorter than one
            # frame has nothing to show, and Resolve rejects a zero-length
            # append anyway.
            print(f"[01_cut_segments]   skipping sub-frame range {start_sec:.3f}-{end_sec:.3f}s at {fps:.2f}fps")
            skipped += 1
            continue
        clip_infos.append({"mediaPoolItem": media_item, "startFrame": start_frame, "endFrame": end_frame})
        total_kept_sec += end_sec - start_sec

    print(f"[01_cut_segments] appending {len(clip_infos)} ranges in batches of {BATCH_SIZE}...")
    appended = 0
    for i in range(0, len(clip_infos), BATCH_SIZE):
        batch = clip_infos[i:i + BATCH_SIZE]
        result = media_pool.AppendToTimeline(batch)
        got = len(result) if isinstance(result, list) else (len(batch) if result else 0)
        appended += got
        if got != len(batch):
            print(f"[01_cut_segments]   batch at index {i}: only {got}/{len(batch)} ranges appended")
        else:
            print(f"[01_cut_segments]   {min(i + BATCH_SIZE, len(clip_infos))}/{len(clip_infos)}")

    markers = decision.get("markers") or []
    if markers:
        tl_fps = timeline_fps(timeline, fps)
        if abs(tl_fps - fps) > 0.01:
            print(f"[01_cut_segments] note: timeline is {tl_fps:.2f}fps, source clip is {fps:.2f}fps — markers use the timeline rate")
        add_markers(timeline, markers, tl_fps)

    report = decision.get("report") or {}
    print(
        f"[01_cut_segments] DONE — timeline '{timeline_name}': "
        f"{appended}/{len(clip_infos)} ranges appended"
        + (f", {skipped} skipped" if skipped else "")
        + f", {total_kept_sec / 60:.1f}min kept"
    )
    if report:
        print(
            f"[01_cut_segments] source was {report.get('source_duration_sec', 0) / 60:.1f}min — "
            f"{report.get('pause_trims', 0)} pause trims, "
            f"{report.get('offtopic_cut_count', 0)} off-topic cuts, "
            f"{report.get('review_count', 0)} ranges to review (yellow markers)"
        )


main()
