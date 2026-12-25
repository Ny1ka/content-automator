"""The only package that talks to DaVinci Resolve (§6.3). Everything else uses these typed handles."""

from __future__ import annotations

from .connect import Connection, connect, installed, running, try_connect
from .errors import ProjectGuardError, ResolveApiMissing, ResolveCallFailed, ResolveError, ResolveUnavailable
from .objects import (
    AppendSpec,
    Folder,
    MediaItem,
    MediaPool,
    Project,
    ResolveApp,
    Timeline,
    TimelineItem,
    fps_setting,
)

SPIKE_PREFIX = "content-automator-spike"

__all__ = [
    "SPIKE_PREFIX",
    "AppendSpec",
    "Connection",
    "Folder",
    "MediaItem",
    "MediaPool",
    "Project",
    "ProjectGuardError",
    "ResolveApiMissing",
    "ResolveApp",
    "ResolveCallFailed",
    "ResolveError",
    "ResolveUnavailable",
    "Timeline",
    "TimelineItem",
    "connect",
    "fps_setting",
    "installed",
    "running",
    "try_connect",
]
