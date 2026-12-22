"""Spike (ADR 0033): on real Resolve, does deleting a V1 item take its linked A1 audio, and can a script
set an item's audio volume? Uses only a content-automator-spike* project."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from resolve_api import SPIKE_PREFIX, AppendSpec, ResolveApp  # noqa: E402
from resolve_api.connect import try_connect  # noqa: E402

tmp = Path(tempfile.mkdtemp())
vod = tmp / "probe.mp4"
subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=60:d=6", "-f", "lavfi",
                "-i", "sine=f=440:d=6", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(vod)],
               check=True)  # fmt: skip
raw = try_connect()
if raw is None:
    sys.exit("start Resolve first: Resolve -nogui")
app = ResolveApp(raw)
project = app.open_project(f"{SPIKE_PREFIX}-polish-probe", allow=lambda n: n.startswith(SPIKE_PREFIX))
pool = project.media_pool
from fractions import Fraction  # noqa: E402

for t in [t for t in project.timelines() if t.name.startswith("probe_")]:
    pool.delete_timelines([t])
tl = pool.create_timeline("probe_tl", fps=Fraction(60), width=640, height=360)
tl.ensure_tracks("audio", 1)
media = pool.import_media([str(vod)], pool.root())[0]
items = pool.append(tl, [AppendSpec(media, 0, 120, 1, 0, "both"), AppendSpec(media, 120, 240, 1, 120, "both")])
out: dict[str, object] = {}
out["before"] = {"v1": len(tl.items("video", 1)), "a1": len(tl.items("audio", 1))}
tl.delete_items([items[0]])
out["after_delete_video"] = {"v1": len(tl.items("video", 1)), "a1": len(tl.items("audio", 1))}
a1 = tl.items("audio", 1)
props = a1[0].raw.GetProperty() if a1 else {}
out["audio_prop_keys"] = sorted(props.keys()) if isinstance(props, dict) else str(props)
v1 = tl.items("video", 1)
vprops = v1[0].raw.GetProperty() if v1 else {}
out["video_prop_keys_with_vol"] = sorted(k for k in (vprops or {}) if "vol" in k.lower() or "audio" in k.lower())
for target, key in ((a1[0] if a1 else None, "Volume"), (v1[0] if v1 else None, "Volume")):
    if target is not None:
        out[f"set_{key}_{'audio' if target is (a1[0] if a1 else None) else 'video'}"] = target.raw.SetProperty(
            key, -6.0
        )
dup = tl.duplicate("probe_dup")
out["dup_counts"] = {"v1": len(dup.items("video", 1)), "a1": len(dup.items("audio", 1))}
app.save_project()
print(json.dumps(out, indent=1, default=str))
