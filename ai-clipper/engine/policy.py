"""When and how hard the engine works (M2.6): pause while live, resource mode.

- **Live** = OBS is running and its newest log has an unmatched `==== Streaming Start` or
  `==== Recording Start` marker. It's read from OBS's own log files: no network, no OBS plugin and no
  password. Jobs aren't claimed while live, and running jobs hold at their next progress step.
- **Resource mode**:
  - background: macOS background priority for the daemon (efficiency cores, throttled disk I/O;
    reversible, and inherited by the ffmpeg and other child processes it starts), one job at a time.
  - balanced: low priority (nice 10, set at startup), one job at a time.
  - fast: low priority, two jobs at once.
"""

from __future__ import annotations

import logging
import os
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .settings import Settings

log = logging.getLogger("engine.policy")

OBS_LOGS = Path.home() / "Library" / "Application Support" / "obs-studio" / "logs"
MARKERS = {
    "streaming": ("==== Streaming Start", "==== Streaming Stop"),
    "recording": ("==== Recording Start", "==== Recording Stop"),
}
MODE_WORKERS = {"background": 1, "balanced": 1, "fast": 2}


def obs_running() -> bool:
    try:
        return subprocess.run(["pgrep", "-x", "OBS"], capture_output=True, timeout=5).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def parse_obs_log(text: str) -> dict[str, bool]:
    """Which outputs are on at the end of an OBS log (a Start with no Stop after it)."""
    out: dict[str, bool] = {}
    for name, (start, stop) in MARKERS.items():
        on = False
        for line in text.splitlines():
            if start in line:
                on = True
            elif stop in line:
                on = False
        out[name] = on
    return out


class ObsWatcher:
    def __init__(
        self,
        logs_dir: Path = OBS_LOGS,
        running: Callable[[], bool] = obs_running,
        ttl_s: float = 2.0,
    ) -> None:
        self.logs_dir = logs_dir
        self.running = running
        self.ttl_s = ttl_s
        self._at = 0.0
        self._value: dict[str, bool] = {"obs_running": False, "streaming": False, "recording": False}
        self._seen: tuple[str, int, float] | None = None
        self._parsed: dict[str, bool] = {"streaming": False, "recording": False}
        self._lock = threading.Lock()

    def state(self) -> dict[str, bool]:
        with self._lock:
            if time.monotonic() - self._at > self.ttl_s:
                self._value = self._probe()
                self._at = time.monotonic()
            return dict(self._value)

    def live(self) -> bool:
        s = self.state()
        return s["streaming"] or s["recording"]

    def _probe(self) -> dict[str, bool]:
        if not self.running():
            return {"obs_running": False, "streaming": False, "recording": False}
        try:
            logs = [p for p in self.logs_dir.glob("*.txt") if p.is_file()]
        except OSError:
            logs = []
        if not logs:
            return {"obs_running": True, "streaming": False, "recording": False}
        newest = max(logs, key=lambda p: p.stat().st_mtime)
        st = newest.stat()
        key = (newest.name, st.st_size, st.st_mtime)
        if key != self._seen:  # re-read only when the log changed
            self._parsed = parse_obs_log(newest.read_text(errors="replace"))
            self._seen = key
        return {"obs_running": True, **self._parsed}


def set_background(on: bool) -> bool:
    """Darwin background priority for this process (and the children it starts from now on)."""
    prio_process = getattr(os, "PRIO_DARWIN_PROCESS", None)
    prio_bg = getattr(os, "PRIO_DARWIN_BG", None)
    if prio_process is None or prio_bg is None:
        return False
    try:
        os.setpriority(prio_process, 0, prio_bg if on else 0)
        return True
    except OSError as e:
        log.warning("couldn't change background priority", extra={"error": str(e)})
        return False


class EnginePolicy:
    """Settings + OBS state → may a worker start a job, should running jobs hold, how many workers."""

    def __init__(
        self,
        settings: Settings,
        obs: ObsWatcher | None = None,
        apply_background: Callable[[bool], bool] = set_background,
    ) -> None:
        self.settings = settings
        self.obs = obs or ObsWatcher()
        self._apply_background = apply_background
        self._mode: str | None = None
        self._paused_logged = False

    def _current(self) -> dict[str, Any]:
        s = self.settings.get()
        mode = str(s["resource_mode"])
        if mode != self._mode:
            self._apply_background(mode == "background")
            log.info("resource mode", extra={"mode": mode})
            self._mode = mode
        return s

    def paused(self) -> bool:
        s = self._current()
        p = bool(s["paused_by_hand"]) or (bool(s["pause_while_live"]) and self.obs.live())
        if p != self._paused_logged:
            log.info(("paused by hand" if s["paused_by_hand"] else "paused while live") if p else "resumed")
            self._paused_logged = p
        return p

    def may_start(self, slot: int) -> bool:
        """Worker `slot` (0-based) may claim a job now."""
        if self.paused():
            return False
        return slot < MODE_WORKERS.get(str(self._current()["resource_mode"]), 1)

    def status(self) -> dict[str, Any]:
        s = self._current()
        obs = self.obs.state()
        live = bool(s["pause_while_live"]) and (obs["streaming"] or obs["recording"])
        by_hand = bool(s["paused_by_hand"])
        return {
            "paused": by_hand or live,
            "reason": "hand" if by_hand else "live" if live else None,
            "pause_while_live": bool(s["pause_while_live"]),
            "obs": obs,
            "resource_mode": s["resource_mode"],
            "workers": MODE_WORKERS.get(str(s["resource_mode"]), 1),
        }
