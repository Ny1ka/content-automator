"""The login agent (M7.1, ADR 0035): plist shape, single-instance lock, and the real launchctl round trip."""

from __future__ import annotations

import os
import plistlib
import subprocess
import sys
import time
from pathlib import Path

import pytest

from engine import agent


def test_plist_restarts_after_a_crash_but_not_after_a_clean_exit(tmp_path: Path) -> None:
    p = agent.make_plist(tmp_path / "data", python="/py", workdir=tmp_path, home=tmp_path)
    assert p["Label"] == agent.LABEL and p["ProgramArguments"] == ["/py", "-m", "engine.daemon"]
    assert p["KeepAlive"] == {"SuccessfulExit": False} and p["RunAtLoad"] is True
    assert p["EnvironmentVariables"]["CA_DATA_DIR"] == str(tmp_path / "data")
    assert p["StandardOutPath"].endswith("Library/Logs/content-automator/daemon.log")
    plistlib.loads(plistlib.dumps(p))  # writes as a valid plist
    assert not any("token" in str(v).lower() for v in p.values())  # no secrets in the plist


def test_only_one_daemon_holds_the_lock(tmp_path: Path) -> None:
    with agent.single_instance(tmp_path) as first:
        assert first
        # another process can't take it while we hold it
        code = (
            "import sys; from pathlib import Path; from engine.agent import single_instance\n"
            f"with single_instance(Path({str(tmp_path)!r})) as m: sys.exit(0 if m else 3)"
        )
        r = subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).parent.parent, check=False)
        assert r.returncode == 3
    with agent.single_instance(tmp_path) as again:  # released on exit
        assert again


def test_a_second_daemon_exits_cleanly(tmp_path: Path) -> None:
    """With the lock held, `engine.daemon` exits 0 at once (so launchd's KeepAlive doesn't loop)."""
    env = {**os.environ, "CA_DATA_DIR": str(tmp_path)}
    with agent.single_instance(tmp_path) as mine:
        assert mine
        t = time.monotonic()
        r = subprocess.run([sys.executable, "-m", "engine.daemon"], cwd=Path(__file__).parent.parent, env=env,
                           capture_output=True, text=True, timeout=60, check=False)  # fmt: skip
        assert r.returncode == 0, r.stderr[-500:]
        assert time.monotonic() - t < 30
        assert not (tmp_path / "daemon.json").exists()


@pytest.mark.agent
@pytest.mark.skipif(os.environ.get("CA_TEST_AGENT") != "1", reason="installs a real login agent: CA_TEST_AGENT=1")
def test_install_status_uninstall_with_real_launchctl(tmp_path: Path) -> None:
    """Opt-in (`-m agent`): installs the real login agent for this user, checks it serves, removes it."""
    from engine.daemon import read_daemon_file

    if agent.installed() or agent.loaded():
        pytest.skip("a login agent is already installed here; not touching it")
    data = tmp_path / "data"
    try:
        agent.install(data)
        info = None
        for _ in range(200):
            info = read_daemon_file(data)
            if info:
                break
            time.sleep(0.1)
        assert info, Path(agent.log_path()).read_text()[-2000:]
        st = agent.status()
        assert st["loaded"] and st["pid"] == info["pid"]
        os.kill(int(info["pid"]), 9)  # a crash: launchd brings it back (after ThrottleInterval at most)
        for _ in range(450):
            again = read_daemon_file(data)
            if again and again["pid"] != info["pid"]:
                break
            time.sleep(0.1)
        else:
            pytest.fail("launchd did not restart the engine after a crash")
    finally:
        agent.uninstall()
    assert not agent.installed() and not agent.loaded()


def test_the_agent_finds_homebrew_tools_although_launchd_has_no_homebrew(tmp_path: Path) -> None:
    p = agent.make_plist(tmp_path / "data", python="/py", workdir=tmp_path, home=tmp_path)
    path = p["EnvironmentVariables"]["PATH"].split(":")
    assert path[:2] == ["/opt/homebrew/bin", "/usr/local/bin"] and "/usr/bin" in path
    root = tmp_path / "Content Automator"  # an installed copy: <root>/runtime/python/bin/python3
    (root / "bin").mkdir(parents=True)
    (root / "bin" / "content-automator").write_text("")
    py = root / "runtime" / "python" / "bin" / "python3"
    assert agent.agent_path(str(py)).split(":")[0] == str(root / "bin")
