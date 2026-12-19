"""capabilities.json (ADR 0008): what this Mac can do. Features check these keys, never version strings.

Written at daemon startup and by `ca caps`. Read-only probing: it never changes Resolve state.
"""

from __future__ import annotations

import importlib.util
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from index.paths import data_root
from resolve_api.capabilities import probe_resolve

SCHEMA_VERSION = 2


def _run(cmd: list[str], **kw: Any) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=30, **kw)


def _sysctl(key: str) -> str:
    return _run(["sysctl", "-n", key]).stdout.strip()


def probe_machine() -> dict[str, Any]:
    return {
        "macos": platform.mac_ver()[0],
        "arch": platform.machine(),
        "chip": _sysctl("machdep.cpu.brand_string"),
        "ram_gb": round(int(_sysctl("hw.memsize") or 0) / 2**30),
        "cpu_cores": int(_sysctl("hw.ncpu") or 0),
        "free_disk_gb": round(shutil.disk_usage(Path.home()).free / 1e9),
        "python": sys.version.split()[0],
    }


ENCODERS = ("h264_videotoolbox", "hevc_videotoolbox", "prores_videotoolbox", "prores_ks", "libx264")
FILTERS = ("ass", "subtitles", "drawtext", "zoompan", "ebur128", "silencedetect", "scdet", "overlay", "loudnorm")


def probe_ffmpeg() -> dict[str, Any]:
    exe = shutil.which("ffmpeg")
    out: dict[str, Any] = {"path": exe, "executes": False}
    if not exe:
        out["fix"] = "Install ffmpeg: brew install ffmpeg"
        return out
    env = {k: v for k, v in os.environ.items() if k != "DYLD_LIBRARY_PATH"}
    p = _run([exe, "-hide_banner", "-version"], env=env)
    out["executes"] = p.returncode == 0
    if not out["executes"]:
        missing = re.search(r"Library not loaded: (\S+)", p.stderr)
        out["load_error"] = missing.group(0) if missing else p.stderr.strip()[:300]
        out["fix"] = "brew upgrade ffmpeg (its linked libraries were upgraded underneath it)"
        return out
    out["version"] = p.stdout.split("\n")[0]
    enc = _run([exe, "-hide_banner", "-encoders"]).stdout
    flt = _run([exe, "-hide_banner", "-filters"]).stdout
    out["encoders"] = {e: bool(re.search(rf"\s{e}\s", enc)) for e in ENCODERS}
    out["filters"] = {f: bool(re.search(rf"\s{f}\s", flt)) for f in FILTERS}
    out["ffprobe"] = bool(shutil.which("ffprobe"))
    return out


def probe_ai() -> dict[str, Any]:
    tier2 = data_root() / "components" / "tier2" / ".venv" / "bin" / "python"
    return {
        "apple_foundation_models": {
            "framework_on_os": Path("/System/Library/Frameworks/FoundationModels.framework").exists(),
            "binding_importable": importlib.util.find_spec("apple_foundation_models") is not None,
        },
        "tier2_installed": tier2.exists(),
        "whisper_models_cached": sorted(
            p.name.removeprefix("models--Systran--faster-whisper-")
            for p in (Path.home() / ".cache/huggingface/hub").glob("models--Systran--faster-whisper-*")
        ),
        "vision_framework_on_os": Path("/System/Library/Frameworks/Vision.framework").exists(),
    }


def probe_tools() -> dict[str, bool]:
    return {t: bool(shutil.which(t)) for t in ("yt-dlp", "node", "pnpm", "swift", "uv")}


def probe(*, connect_resolve: bool = True) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "machine": probe_machine(),
        "ffmpeg": probe_ffmpeg(),
        "resolve": probe_resolve(connect_api=connect_resolve),
        "ai": probe_ai(),
        "tools": probe_tools(),
    }


def caps_path(root: Path | None = None) -> Path:
    return (root or data_root()) / "capabilities.json"


def write(root: Path | None = None, *, connect_resolve: bool = True) -> dict[str, Any]:
    caps = probe(connect_resolve=connect_resolve)
    path = caps_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(caps, indent=2))
    tmp.replace(path)
    return caps


def load(root: Path | None = None) -> dict[str, Any]:
    path = caps_path(root)
    if not path.exists():
        return write(root)
    data: dict[str, Any] = json.loads(path.read_text())
    return data


def has(caps: dict[str, Any], dotted: str) -> bool:
    """`has(caps, "ffmpeg.encoders.prores_ks")`: True only when the key exists and is truthy."""
    cur: Any = caps
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return False
        cur = cur[part]  # pyright: ignore[reportUnknownVariableType]
    return bool(cur)  # pyright: ignore[reportUnknownArgumentType]
