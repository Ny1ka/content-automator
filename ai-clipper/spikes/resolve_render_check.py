"""Render the first CA_spike timeline headlessly and grab frames for a visual check.

Verifies what the probe can only assert by return value: captions composite
with alpha over V1, the static punch-in, and the Fusion keyframed zoom.

    uv run python spikes/resolve_render_check.py OUT_DIR
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _resolve_conn import connect, require_spike_project  # noqa: E402


def main() -> int:
    out_dir = Path(sys.argv[1]).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    resolve, _ = connect()
    assert resolve, "Resolve not reachable"
    project = require_spike_project(resolve, create=False)
    tls = [project.GetTimelineByIndex(i) for i in range(1, project.GetTimelineCount() + 1)]
    tl = next(t for t in tls if t.GetName().startswith("CA_spike_") and not t.GetName().endswith("_v2"))
    project.SetCurrentTimeline(tl)
    fps = float(tl.GetSetting("timelineFrameRate"))
    ok_fmt = project.SetCurrentRenderFormatAndCodec("mp4", "H264")
    ok_set = project.SetRenderSettings(
        {"SelectAllFrames": True, "TargetDir": str(out_dir), "CustomName": "ca_spike_render", "ExportAudio": False}
    )
    job = project.AddRenderJob()
    t0 = time.perf_counter()
    project.StartRendering([job])
    while project.IsRenderingInProgress():
        time.sleep(0.5)
    render_s = time.perf_counter() - t0
    status = project.GetRenderJobStatus(job)
    files = sorted(out_dir.glob("ca_spike_render*"))
    frames = {}
    ff = shutil.which("ffmpeg")
    if files and ff:
        for label, sec in (("clip1_caption", 1.0), ("clip2_static_zoom", 6.5), ("clip3_fusion_zoom_full", 11.0)):
            png = out_dir / f"{label}.png"
            subprocess.run(
                [ff, "-loglevel", "error", "-y", "-ss", str(sec), "-i", str(files[0]), "-frames:v", "1", str(png)],
                check=True,
            )
            frames[label] = str(png)
    print(
        json.dumps(
            {
                "timeline": tl.GetName(),
                "fps": fps,
                "format_ok": ok_fmt,
                "settings_ok": ok_set,
                "job": job,
                "status": status,
                "render_s": round(render_s, 2),
                "files": [str(f) for f in files],
                "frames": frames,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
