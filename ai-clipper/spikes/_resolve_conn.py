"""Shared Resolve connection for spikes (the real one will live in resolve_api/)."""

from __future__ import annotations

import os
import sys
import time
from typing import Any

API = "/Library/Application Support/Blackmagic Design/DaVinci Resolve/Developer/Scripting"
LIB = "/Applications/DaVinci Resolve/DaVinci Resolve.app/Contents/Libraries/Fusion/fusionscript.so"
SPIKE_PROJECT_PREFIX = "content-automator-spike"


def connect() -> tuple[Any | None, float]:
    os.environ.setdefault("RESOLVE_SCRIPT_API", API)
    os.environ.setdefault("RESOLVE_SCRIPT_LIB", LIB)
    mods = os.path.join(os.environ["RESOLVE_SCRIPT_API"], "Modules")
    if mods not in sys.path:
        sys.path.append(mods)
    t0 = time.perf_counter()
    import DaVinciResolveScript as dvr  # type: ignore[import-not-found]

    resolve = dvr.scriptapp("Resolve")
    return resolve, time.perf_counter() - t0


def require_spike_project(resolve: Any, create: bool) -> Any:
    """Return the current project only if it is a dedicated spike project.

    Spikes never touch a user project: they refuse to run unless the open
    project's name starts with SPIKE_PROJECT_PREFIX. With `create`, a new
    spike project is created (this switches Resolve to it; Resolve keeps the
    previous project in the Project Manager untouched).
    """
    pm = resolve.GetProjectManager()
    project = pm.GetCurrentProject()
    name = project.GetName() if project else None
    if name and name.startswith(SPIKE_PROJECT_PREFIX):
        return project
    if not create:
        raise SystemExit(
            f"Open project is {name!r}. Open or create a project named '{SPIKE_PROJECT_PREFIX}…' first, "
            "or pass --create-project. Spikes never modify other projects."
        )
    new_name = f"{SPIKE_PROJECT_PREFIX}-{time.strftime('%Y%m%d-%H%M%S')}"
    project = pm.CreateProject(new_name)
    if not project:
        raise SystemExit(f"CreateProject({new_name!r}) returned {project!r}")
    return project


def has(obj: Any, name: str) -> bool:
    try:
        return name in dir(obj)
    except Exception:  # noqa: BLE001
        return hasattr(obj, name)
