"""Spike (g): produce capabilities.json for this machine.

Probes what features gate on (master prompt §6.3): the Resolve install and
connection, ffmpeg (does it *execute*, which encoders/filters), on-device AI
prerequisites, and helper tools. Read-only: it never changes Resolve state.

    uv run python spikes/g_capabilities/probe.py [--out PATH]

Default output: ~/Library/Application Support/content-automator/capabilities.json
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import platform
import plistlib
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from _resolve_conn import connect, has  # noqa: E402

RESOLVE_APP = Path("/Applications/DaVinci Resolve/DaVinci Resolve.app")
DEFAULT_OUT = Path.home() / "Library" / "Application Support" / "content-automator" / "capabilities.json"
SCHEMA_VERSION = 1


def run(cmd: list[str], **kw: Any) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=30, **kw)


def sysctl(key: str) -> str:
    return run(["sysctl", "-n", key]).stdout.strip()


def probe_machine() -> dict:
    free = shutil.disk_usage(Path.home()).free
    return {
        "macos": platform.mac_ver()[0],
        "arch": platform.machine(),
        "chip": sysctl("machdep.cpu.brand_string"),
        "ram_gb": round(int(sysctl("hw.memsize")) / 2**30),
        "cpu_cores": int(sysctl("hw.ncpu")),
        "free_disk_gb": round(free / 1e9),
        "python": sys.version.split()[0],
    }


def probe_ffmpeg() -> dict:
    exe = shutil.which("ffmpeg")
    out: dict[str, Any] = {"path": exe, "executes": False}
    if not exe:
        out["fix"] = "Install ffmpeg: brew install ffmpeg"
        return out
    clean_env = {k: v for k, v in os.environ.items() if k != "DYLD_LIBRARY_PATH"}
    p = run([exe, "-hide_banner", "-version"], env=clean_env)
    out["executes"] = p.returncode == 0
    if not out["executes"]:
        missing = re.search(r"Library not loaded: (\S+)", p.stderr)
        out["load_error"] = missing.group(0) if missing else p.stderr.strip()[:300]
        out["fix"] = "brew upgrade ffmpeg (its linked libraries were upgraded underneath it)"
        if "DYLD_LIBRARY_PATH" in os.environ and run([exe, "-version"]).returncode == 0:
            out["executes_with_workaround"] = True
        else:
            return out
    out["version"] = run([exe, "-version"]).stdout.split("\n")[0]
    enc = run([exe, "-hide_banner", "-encoders"]).stdout
    flt = run([exe, "-hide_banner", "-filters"]).stdout
    out["encoders"] = {
        e: bool(re.search(rf"\s{e}\s", enc))
        for e in ("h264_videotoolbox", "hevc_videotoolbox", "prores_videotoolbox", "prores_ks", "libx264")
    }
    out["filters"] = {
        f: bool(re.search(rf"\s{f}\s", flt))
        for f in ("ass", "subtitles", "drawtext", "zoompan", "ebur128", "silencedetect", "scdet", "overlay")
    }
    out["ffprobe"] = bool(shutil.which("ffprobe"))
    return out


def probe_resolve(connect_api: bool) -> dict:
    out: dict[str, Any] = {"installed": RESOLVE_APP.exists()}
    if not out["installed"]:
        return out
    with open(RESOLVE_APP / "Contents" / "Info.plist", "rb") as f:
        info = plistlib.load(f)
    ver = info.get("CFBundleShortVersionString", "")
    out["installed_version"] = ver
    parts = [int(x) for x in re.findall(r"\d+", ver)[:2]] + [0, 0]
    out["meets_spec_min_21_1"] = tuple(parts[:2]) >= (21, 1)
    out["running"] = run(["pgrep", "-x", "Resolve"]).returncode == 0
    prefs = Path.home() / "Library/Preferences/Blackmagic Design/DaVinci Resolve/config.dat"
    mode = None
    if prefs.exists():
        m = re.search(r"System\.Scripting\.Mode\s*=\s*(\d+)", prefs.read_text(errors="ignore"))
        mode = int(m.group(1)) if m else None
    out["external_scripting_pref"] = {None: "unknown", 0: "none", 1: "local", 2: "network"}.get(mode, str(mode))
    wi_root = Path("/Library/Application Support/Blackmagic Design/DaVinci Resolve/Workflow Integration Plugins")
    out["workflow_integration_root_exists"] = wi_root.exists()
    if not connect_api:
        return out
    resolve, secs = connect()
    out["api_connect"] = {"ok": resolve is not None, "s": round(secs, 3)}
    if resolve is None:
        return out
    name = resolve.GetProductName()
    out["product"] = name
    out["api_version"] = resolve.GetVersionString()
    out["studio"] = "Studio" in (name or "")
    project = resolve.GetProjectManager().GetCurrentProject()
    tl = project.GetCurrentTimeline() if project else None
    out["api"] = {
        "Resolve.GetVersionString": has(resolve, "GetVersionString"),
        "Timeline.GetMarkInOut": has(tl, "GetMarkInOut") if tl else None,
        "Timeline.DetectSceneCuts": has(tl, "DetectSceneCuts") if tl else None,
        "Timeline.CreateSubtitlesFromAudio": has(tl, "CreateSubtitlesFromAudio") if tl else None,
        "Timeline.DuplicateTimeline": has(tl, "DuplicateTimeline") if tl else None,
        "Resolve.DisableBackgroundTasksForCurrentResolveSession": has(
            resolve, "DisableBackgroundTasksForCurrentResolveSession"
        ),
    }
    out["api_note"] = "presence only; behaviour is verified by spikes/resolve_probe.py"
    return out


def probe_ai() -> dict:
    fm_framework = Path("/System/Library/Frameworks/FoundationModels.framework").exists()
    xv = run(["xcodebuild", "-version"]).stdout.split("\n")[0] if shutil.which("xcodebuild") else ""
    xmajor = int(m.group(1)) if (m := re.search(r"Xcode (\d+)", xv)) else 0
    return {
        "apple_foundation_models": {
            "framework_on_os": fm_framework,
            "xcode": xv or None,
            "official_python_sdk_buildable": xmajor >= 26,
            "official_python_sdk_importable": importlib.util.find_spec("apple_fm_sdk") is not None,
            "availability": "unverified (needs a binding; see spikes/e_apple_fm)",
        },
        "mlx": {
            "mlx_importable": importlib.util.find_spec("mlx") is not None,
            "mlx_vlm_importable": importlib.util.find_spec("mlx_vlm") is not None,
        },
        "whisper_models_cached": sorted(
            p.name.removeprefix("models--Systran--faster-whisper-")
            for p in (Path.home() / ".cache/huggingface/hub").glob("models--Systran--faster-whisper-*")
        ),
        "vision_framework_on_os": Path("/System/Library/Frameworks/Vision.framework").exists(),
    }


def probe_tools() -> dict:
    return {t: bool(shutil.which(t)) for t in ("yt-dlp", "node", "pnpm", "swift", "uv")}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--no-resolve-api", action="store_true", help="skip connecting to a running Resolve")
    a = ap.parse_args()
    caps = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "machine": probe_machine(),
        "ffmpeg": probe_ffmpeg(),
        "resolve": probe_resolve(not a.no_resolve_api),
        "ai": probe_ai(),
        "tools": probe_tools(),
    }
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(caps, indent=2))
    print(json.dumps(caps, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
