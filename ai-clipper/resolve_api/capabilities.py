"""The `resolve` section of capabilities.json (ADR 0008). Read-only: never changes Resolve state."""

from __future__ import annotations

import plistlib
import re
import subprocess
import time
from pathlib import Path
from typing import Any

from .connect import APP, try_connect

WI_ROOT = Path("/Library/Application Support/Blackmagic Design/DaVinci Resolve/Workflow Integration Plugins")
PREFS = Path.home() / "Library/Preferences/Blackmagic Design/DaVinci Resolve/config.dat"

# Methods the compiler and polish rely on, by the object that owns them. Presence only: behaviour is
# pinned by tests/test_resolve_contract.py.
REQUIRED_API: dict[str, tuple[str, ...]] = {
    "Resolve": ("GetProjectManager", "GetVersionString", "GetProductName"),
    "Project": ("GetMediaPool", "SetCurrentTimeline", "AddRenderJob", "StartRendering", "GetRenderJobStatus"),
    "MediaPool": ("ImportMedia", "AddSubFolder", "CreateEmptyTimeline", "AppendToTimeline", "DeleteTimelines"),
    "Timeline": ("SetSetting", "AddTrack", "GetItemListInTrack", "GetMarkInOut", "DuplicateTimeline", "DeleteClips"),
}
OPTIONAL_API: dict[str, tuple[str, ...]] = {
    "Timeline": ("DetectSceneCuts", "CreateSubtitlesFromAudio"),
    "Resolve": ("DisableBackgroundTasksForCurrentResolveSession",),
}


def _has(obj: Any, name: str) -> bool:
    try:
        return name in dir(obj)
    except Exception:  # noqa: BLE001
        return hasattr(obj, name)


def installed_version() -> str | None:
    plist = APP / "Contents" / "Info.plist"
    if not plist.exists():
        return None
    with plist.open("rb") as f:
        info: dict[str, Any] = plistlib.load(f)
    return str(info.get("CFBundleShortVersionString", "")) or None


def scripting_pref() -> str:
    mode = None
    if PREFS.exists():
        m = re.search(r"System\.Scripting\.Mode\s*=\s*(\d+)", PREFS.read_text(errors="ignore"))
        mode = int(m.group(1)) if m else None
    return {None: "unknown", 0: "none", 1: "local", 2: "network"}.get(mode, str(mode))


def probe_resolve(*, connect_api: bool = True, raw: Any | None = None) -> dict[str, Any]:
    ver = installed_version()
    out: dict[str, Any] = {"installed": ver is not None}
    if ver is None:
        return out
    parts = [int(x) for x in re.findall(r"\d+", ver)[:2]] + [0, 0]
    out["installed_version"] = ver
    out["meets_spec_min_21_1"] = tuple(parts[:2]) >= (21, 1)
    out["running"] = subprocess.run(["pgrep", "-x", "Resolve"], capture_output=True).returncode == 0
    out["external_scripting_pref"] = scripting_pref()
    out["workflow_integration_root_exists"] = WI_ROOT.exists()
    if not connect_api and raw is None:
        return out
    t0 = time.perf_counter()
    resolve = raw if raw is not None else try_connect()
    out["api_connect"] = {"ok": resolve is not None, "s": round(time.perf_counter() - t0, 3)}
    if resolve is None:
        return out
    name = str(resolve.GetProductName() or "")
    out["product"] = name
    out["api_version"] = str(resolve.GetVersionString() or "")
    out["studio"] = "Studio" in name
    pm = resolve.GetProjectManager()
    project = pm.GetCurrentProject() if pm else None
    objs: dict[str, Any] = {
        "Resolve": resolve,
        "Project": project,
        "MediaPool": project.GetMediaPool() if project else None,
        "Timeline": project.GetCurrentTimeline() if project else None,
    }
    api: dict[str, bool | None] = {}
    for table in (REQUIRED_API, OPTIONAL_API):
        for owner, methods in table.items():
            obj = objs.get(owner)
            for m in methods:
                api[f"{owner}.{m}"] = _has(obj, m) if obj is not None else None  # None: no object to inspect
    out["api"] = api
    required = [f"{owner}.{m}" for owner, methods in REQUIRED_API.items() for m in methods]
    out["compiler_ready"] = all(api.get(k) is not False for k in required)
    return out
