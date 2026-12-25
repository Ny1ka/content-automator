"""Finding, launching and connecting to Resolve (ADR 0002).

This module and `fake.py` are the only places that know about `DaVinciResolveScript`.
"""

from __future__ import annotations

import contextlib
import importlib
import locale
import os
import subprocess
import sys
import time
from collections.abc import Generator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .errors import ResolveUnavailable

APP = Path("/Applications/DaVinci Resolve/DaVinci Resolve.app")
EXE = APP / "Contents/MacOS/Resolve"
SCRIPT_API = Path("/Library/Application Support/Blackmagic Design/DaVinci Resolve/Developer/Scripting")
SCRIPT_LIB = APP / "Contents/Libraries/Fusion/fusionscript.so"


@contextlib.contextmanager
def _keep_locale() -> Generator[None]:
    """fusionscript resets LC_CTYPE to "C" on load and connect, which turns every later text-mode
    subprocess decode in this process into ASCII. Put the locale back."""
    saved = locale.setlocale(locale.LC_CTYPE)
    try:
        yield
    finally:
        locale.setlocale(locale.LC_CTYPE, saved)


def _module() -> Any:
    os.environ.setdefault("RESOLVE_SCRIPT_API", str(SCRIPT_API))
    os.environ.setdefault("RESOLVE_SCRIPT_LIB", str(SCRIPT_LIB))
    mods = str(Path(os.environ["RESOLVE_SCRIPT_API"]) / "Modules")
    if mods not in sys.path:
        sys.path.append(mods)
    try:
        with _keep_locale():
            return importlib.import_module("DaVinciResolveScript")
    except ImportError as e:
        raise ResolveUnavailable(f"DaVinciResolveScript not importable ({e}); is Resolve Studio installed?") from e


def installed() -> bool:
    return EXE.exists()


def running() -> bool:
    return subprocess.run(["pgrep", "-x", "Resolve"], capture_output=True).returncode == 0


def try_connect() -> Any | None:
    """The raw `Resolve` scripting object, or None (fast: < 20 ms when Resolve is closed)."""
    if not installed():
        return None
    mod = _module()
    with _keep_locale():
        return mod.scriptapp("Resolve")


@dataclass
class Connection:
    raw: Any
    launched: subprocess.Popen[bytes] | None = None  # set when we started a headless instance

    def close(self) -> None:
        """Quit Resolve only if this connection launched it."""
        if self.launched is None:
            return
        try:
            self.raw.Quit()
        except Exception:  # noqa: BLE001
            pass
        try:
            self.launched.wait(timeout=30)
        except subprocess.TimeoutExpired:
            self.launched.terminate()
        self.launched = None


def connect(*, launch_headless: bool = False, timeout_s: float = 90.0) -> Connection:
    """Connect to a running Resolve; optionally start `Resolve -nogui` and wait for scripting to come up."""
    raw = try_connect()
    if raw is not None:
        return Connection(raw)
    if not launch_headless:
        hint = "not installed" if not installed() else "not running, or External scripting is not set to Local"
        raise ResolveUnavailable(f"Resolve is {hint} (Preferences > System > General > External scripting)")
    if running():
        raise ResolveUnavailable("Resolve is running but refuses scripting: set External scripting to Local")
    proc = subprocess.Popen([str(EXE), "-nogui"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        time.sleep(1.0)
        if proc.poll() is not None:
            raise ResolveUnavailable(f"Resolve -nogui exited with {proc.returncode}")
        raw = try_connect()
        if raw is not None and raw.GetProjectManager() is not None:
            return Connection(raw, launched=proc)
    proc.terminate()
    raise ResolveUnavailable(f"Resolve -nogui did not accept a scripting connection within {timeout_s:.0f} s")
