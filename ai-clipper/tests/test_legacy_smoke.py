"""Run the pre-v2 smoke scripts under pytest so they gate CI.

They are standalone scripts with their own `check()` helper and exit code;
porting each assertion to pytest is churn with no new coverage, so they run
as subprocesses and their output is shown on failure.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _run(script: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(ROOT / "eval" / script)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=900,
    )


def test_cutting_smoke() -> None:
    proc = _run("smoke_test_cutting.py")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "All cutting smoke tests passed." in proc.stdout


def _ffmpeg_works() -> bool:
    exe = shutil.which("ffmpeg")
    if exe is None:
        return False
    return subprocess.run([exe, "-version"], capture_output=True).returncode == 0


@pytest.mark.integration
@pytest.mark.skipif(not _ffmpeg_works(), reason="ffmpeg missing or broken on this machine (see docs/AUDIT.md risk 1)")
def test_transcription_smoke() -> None:
    """Downloads whisper tiny/small on first run; integration only."""
    proc = _run("smoke_test_transcription.py")
    assert proc.returncode == 0, proc.stdout + proc.stderr
