"""The installer's payload rules (M7.1, ADR 0035). The real build is `uv run python -m installer.build`."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from installer.build import APP_SUPPORT, ENGINE_DIR, MENUBAR_APP, MENUBAR_BIN, engine_files, launcher, postinstall


def test_payload_ships_the_engine_but_not_tests_eval_or_media() -> None:
    tracked = subprocess.run(["git", "ls-files"], cwd=ENGINE_DIR, check=True, text=True, capture_output=True)
    files = engine_files(tracked.stdout.splitlines())
    tops = {f.split("/", 1)[0] for f in files}
    assert {"engine", "edit_ir", "polish", "compile", "styles", "config", "pyproject.toml", "uv.lock"} <= tops
    assert not tops & {"tests", "eval", "spikes", "bench", "installer"}
    assert not [f for f in files if f.endswith((".mp4", ".wav", ".env")) or "/.env" in f]
    assert any(f.startswith("config/prompts/") for f in files)  # versioned prompts ship


def test_launcher_and_postinstall_use_the_bundled_python_and_the_console_user() -> None:
    sh = launcher()
    assert f"/{APP_SUPPORT}/runtime/python/bin/python3" in sh and "-m engine" in sh
    post = postinstall()
    assert "stat -f%Su /dev/console" in post and "agent install" in post
    assert 'launchctl asuser "$USER_ID"' in post and post.rstrip().endswith("exit 0")  # never fails the install


def test_postinstall_turns_on_the_menu_bar_app_at_login_and_opens_it() -> None:
    post = postinstall()
    exe = f"/Applications/{MENUBAR_APP}/Contents/MacOS/{MENUBAR_BIN}"
    assert f'"{exe}" --login-item on || true' in post
    assert f'open "/Applications/{MENUBAR_APP}" || true' in post
    assert post.index("agent install") < post.index("--login-item on")  # the engine first
    assert post.index(f'pkill -U "$USER_ID" -x "{MENUBAR_BIN}"') < post.index('open "/Applications')
    cargo = (ENGINE_DIR.parent / "panel" / "src-tauri" / "Cargo.toml").read_text()
    assert f'name = "{MENUBAR_BIN}"' in cargo


def test_an_installed_copy_finds_its_bundled_uv(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import shutil
    import sys

    from engine import panel_api

    (tmp_path / "runtime" / "python").mkdir(parents=True)
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin" / "uv").write_text("")

    def which(_name: str) -> None:
        return None

    monkeypatch.setattr(shutil, "which", which)
    monkeypatch.setattr(sys, "prefix", str(tmp_path / "runtime" / "python"))
    assert panel_api.find_uv() == str(tmp_path / "bin" / "uv")
    (tmp_path / "bin" / "uv").unlink()
    assert panel_api.find_uv() is None


def test_speech_model_counts_as_installed_only_with_its_weights(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from engine import panel_api

    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    snap = tmp_path / ".cache/huggingface/hub/models--Systran--faster-whisper-medium/snapshots/abc"
    snap.mkdir(parents=True)
    assert not panel_api.speech_installed()
    (snap / "model.bin").write_bytes(b"x")
    assert panel_api.speech_installed()
