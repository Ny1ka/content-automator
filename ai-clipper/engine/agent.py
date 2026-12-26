"""The engine as a launchd user agent (M7.1, ADR 0035): starts at login, restarts after a crash, and keeps
jobs running with Resolve and the panel closed (§3 "Remote use").

`engine agent install|uninstall|status`. The plist lives in ~/Library/LaunchAgents; it runs this
environment's Python on `engine.daemon`, so a `uv sync` upgrade is picked up at the next start. The daemon
holds `daemon.lock` (see `single_instance`), so launchd and a manual `engine daemon start` never run two.
"""

from __future__ import annotations

import contextlib
import os
import plistlib
import subprocess
import sys
import time
from collections.abc import Generator
from pathlib import Path
from typing import Any, BinaryIO

LABEL = "com.contentautomator.engine"
# launchd starts agents with PATH=/usr/bin:/bin:/usr/sbin:/sbin, which has no Homebrew: without this the
# engine can't find ffmpeg/ffprobe and every job fails (found on the first real .pkg install, 2026-12-26).
TOOL_DIRS = ("/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin", "/usr/sbin", "/sbin")


def agent_path(python: str) -> str:
    """PATH for the agent: the bundle's own bin (uv), Homebrew, then the system's."""
    bundle_bin = Path(python).parent.parent.parent.parent / "bin"  # runtime/python/bin/python3 → <root>/bin
    dirs = [str(bundle_bin)] if (bundle_bin / "content-automator").exists() else []
    return ":".join(dict.fromkeys([*dirs, *TOOL_DIRS]))


def plist_path(home: Path | None = None) -> Path:
    return (home or Path.home()) / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def log_path(home: Path | None = None) -> Path:
    return (home or Path.home()) / "Library" / "Logs" / "content-automator" / "daemon.log"


def make_plist(data_root: Path, *, python: str | None = None, workdir: Path | None = None,
               home: Path | None = None) -> dict[str, Any]:  # fmt: skip
    log = str(log_path(home))
    return {
        "Label": LABEL,
        "ProgramArguments": [python or sys.executable, "-m", "engine.daemon"],
        "WorkingDirectory": str(workdir or Path(__file__).resolve().parent.parent),
        "EnvironmentVariables": {
            "CA_DATA_DIR": str(data_root),
            "PYTHONUNBUFFERED": "1",
            "PATH": agent_path(python or sys.executable),
        },
        "RunAtLoad": True,
        # Restart after a crash, not after a clean exit (a second copy exits 0 when the lock is taken).
        "KeepAlive": {"SuccessfulExit": False},
        "ThrottleInterval": 30,
        "ProcessType": "Background",
        "StandardOutPath": log,
        "StandardErrorPath": log,
    }


def _domain() -> str:
    return f"gui/{os.getuid()}"


def _launchctl(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["launchctl", *args], capture_output=True, text=True, check=False)


def installed(home: Path | None = None) -> bool:
    return plist_path(home).exists()


def loaded() -> bool:
    return _launchctl("print", f"{_domain()}/{LABEL}").returncode == 0


def install(data_root: Path, *, home: Path | None = None) -> str:
    """Write the plist and load it (starting the engine now). Idempotent: reinstalling reloads."""
    p = plist_path(home)
    p.parent.mkdir(parents=True, exist_ok=True)
    log_path(home).parent.mkdir(parents=True, exist_ok=True)
    if loaded():
        uninstall(home=home)
    p.write_bytes(plistlib.dumps(make_plist(data_root, home=home)))
    r = _launchctl("bootstrap", _domain(), str(p))
    if r.returncode != 0:
        raise RuntimeError(f"launchctl bootstrap failed: {(r.stderr or r.stdout).strip()}")
    return str(p)


def uninstall(*, home: Path | None = None) -> bool:
    """Stop and unload the agent and remove its plist. Returns whether anything was there."""
    was = installed(home) or loaded()
    if loaded():
        _launchctl("bootout", f"{_domain()}/{LABEL}")
        for _ in range(100):  # bootout returns before launchd has let the service go
            if not loaded():
                break
            time.sleep(0.05)
    plist_path(home).unlink(missing_ok=True)
    return was


def status(home: Path | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {"installed": installed(home), "loaded": False, "pid": None, "log": str(log_path(home))}
    r = _launchctl("print", f"{_domain()}/{LABEL}")
    if r.returncode == 0:
        out["loaded"] = True
        for line in r.stdout.splitlines():
            k, _, v = line.strip().partition(" = ")
            if k == "pid" and v.isdigit():
                out["pid"] = int(v)
            elif k == "last exit code":
                out["last_exit"] = v
    return out


def kickstart() -> bool:
    """Start the loaded agent now (used by `engine daemon start` when the agent is installed)."""
    return _launchctl("kickstart", f"{_domain()}/{LABEL}").returncode == 0


def _lock(fh: BinaryIO) -> None:
    """Take an exclusive lock on `fh` without waiting; raise OSError if another process holds it."""
    if sys.platform == "win32":
        import msvcrt

        msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl

        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


@contextlib.contextmanager
def single_instance(root: Path) -> Generator[bool]:
    """Hold `root/daemon.lock` for the daemon's life. Yields False when another daemon already holds it."""
    root.mkdir(parents=True, exist_ok=True)
    fh: BinaryIO = open(root / "daemon.lock", "ab")  # noqa: SIM115  # held open for the daemon's life
    try:
        try:
            _lock(fh)
        except OSError:  # BlockingIOError on macOS, PermissionError on Windows: someone else holds it
            yield False
            return
        yield True
    finally:
        fh.close()  # closing releases the lock
