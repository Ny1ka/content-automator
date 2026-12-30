"""The installer's payload rules (M7.1, ADR 0035). The real build is `uv run python -m installer.build`."""

from __future__ import annotations

import importlib
import subprocess
import sys
from pathlib import Path
from typing import Any, cast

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


def _no_hf_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("HF_HOME", "HF_HUB_CACHE", "HUGGINGFACE_HUB_CACHE", "XDG_CACHE_HOME"):
        monkeypatch.delenv(name, raising=False)


def _whisper(home: Path, size: str, files: tuple[str, ...] = ("config.json", "tokenizer.json", "model.bin")) -> Path:
    snap = home / f".cache/huggingface/hub/models--Systran--faster-whisper-{size}/snapshots/abc"
    snap.mkdir(parents=True, exist_ok=True)
    for f in files:
        (snap / f).write_bytes(b"x")
    return snap


def test_speech_is_ready_only_with_both_models(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from engine import panel_api

    _no_hf_settings(monkeypatch)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)

    def status() -> tuple[bool, float]:
        s = panel_api.speech_status(None)
        return s["available"], s["size_gb"]

    assert status() == (False, 2.0)
    _whisper(tmp_path, "medium", ("config.json", "tokenizer.json"))  # stopped before the weights
    assert status() == (False, 2.0)
    _whisper(tmp_path, "medium")
    assert status() == (False, 0.5)  # the one that checks a finished edit
    _whisper(tmp_path, "small")
    assert status() == (True, 2.0)


def test_the_speech_download_gets_whats_missing_and_can_be_stopped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from engine import panel_api

    _no_hf_settings(monkeypatch)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    _whisper(tmp_path, "medium")
    ran: list[str] = []

    def run(cmd: list[str], _ctx: object) -> None:  # _run_cancellable is what a Stop ends
        ran.append(cmd[-1])
        _whisper(tmp_path, "small")

    monkeypatch.setattr(panel_api, "_run_cancellable", run)

    class Ctx:
        def progress(self, *_: object) -> None: ...

    out = panel_api.run_install_speech(cast(Any, Ctx()))
    assert out == {"installed": True, "models": ["small"]}
    assert len(ran) == 1 and "'small'" in ran[0]


def test_a_speech_model_thats_here_is_loaded_from_its_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    t: Any = importlib.import_module("transcription.transcribe")  # the package has a function by that name

    _no_hf_settings(monkeypatch)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    snap = _whisper(tmp_path, "small")
    loaded: list[str] = []

    class Stop(Exception): ...

    def load(name: str, **_: object) -> None:
        loaded.append(name)
        raise Stop

    monkeypatch.setattr(t, "WhisperModel", load)

    def one_second(_: str) -> float:
        return 1.0

    monkeypatch.setattr(t, "probe_duration", one_second)
    for size in ("small", "medium"):
        with pytest.raises(Stop):
            t.transcribe("a.mp4", model_size=size, force=True)
    assert loaded == [str(snap), "medium"]  # one from disk, one by name (which downloads it)


def test_a_download_that_leaves_nothing_is_a_failure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from engine import panel_api

    _no_hf_settings(monkeypatch)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)

    def nothing(_cmd: list[str], _ctx: object) -> None: ...

    monkeypatch.setattr(panel_api, "_run_cancellable", nothing)

    class Ctx:
        def progress(self, *_: object) -> None: ...

    with pytest.raises(RuntimeError, match="try again"):
        panel_api.run_install_speech(cast(Any, Ctx()))


def test_models_are_looked_for_where_hugging_face_keeps_them(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from ai.models import _hub  # pyright: ignore[reportPrivateUsage]

    _no_hf_settings(monkeypatch)
    for name in ("XDG_CACHE_HOME", "HF_HOME", "HUGGINGFACE_HUB_CACHE", "HF_HUB_CACHE"):  # each beats the one before
        monkeypatch.setenv(name, str(tmp_path / name))
        code = "from huggingface_hub import constants; print(constants.HF_HUB_CACHE)"
        theirs = subprocess.run([sys.executable, "-c", code], check=True, text=True, capture_output=True).stdout
        assert str(_hub()) == theirs.strip(), name
