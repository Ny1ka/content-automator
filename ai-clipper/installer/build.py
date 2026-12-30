"""Build the macOS installer (M7.1, ADR 0035): one .pkg with everything the engine needs, offline.

    uv run python -m installer.build [--out dist] [--sign-app "Developer ID Application: …"]
        [--sign-installer "Developer ID Installer: …"] [--notary-profile NAME] [--no-panel] [--no-menubar]

What goes in (install location /):
- `/Library/Application Support/Content Automator/runtime/python`: a standalone CPython 3.13 (uv's
  python-build-standalone, relocatable) with the locked runtime dependencies in its site-packages. It's
  built from uv's cache with `--offline`; no dev tools.
- `…/Content Automator/engine`: the engine's tracked source, minus tests, eval and spikes.
- `…/Content Automator/bin/content-automator`: the CLI. `/usr/local/bin/content-automator` links to it.
- The Resolve panel plugin, in Resolve's Workflow Integration Plugins folder.
- The menu-bar app (M7.2, ADR 0036), `/Applications/Content Automator.app`, built with `tauri build`.

The postinstall, for the logged-in user: installs the engine's login agent (engine/agent.py), turns on the
menu-bar app's "Open at login" (`--login-item on`, panel/src-tauri/src/login.rs) and opens it. The panel's
first run does the model downloads, as it does now.

Signing and notarization run only when given an identity and a notarytool keychain profile. Without them
the .pkg is unsigned: fine on this Mac, refused by Gatekeeper elsewhere (ADR 0035).
"""

from __future__ import annotations

import argparse
import os
import plistlib
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterable
from pathlib import Path

ENGINE_DIR = Path(__file__).resolve().parent.parent
REPO = ENGINE_DIR.parent
APP_SUPPORT = Path("Library/Application Support/Content Automator")
PLUGIN_DEST = Path("Library/Application Support/Blackmagic Design/DaVinci Resolve/Workflow Integration Plugins")
MENUBAR_APP = "Content Automator.app"
MENUBAR_BIN = "content-automator-menubar"  # panel/src-tauri/Cargo.toml's package name
PKG_ID = "com.contentautomator.pkg"
PYTHON = "3.13"
# Not shipped: they're for development, and some hold large or private files.
EXCLUDE_TOP = {"tests", "eval", "spikes", "bench", "installer", ".venv", "PHASE1_REPORT.md", "make_ranking_edit.sh"}


def version() -> str:
    for line in (ENGINE_DIR / "pyproject.toml").read_text().splitlines():
        if line.startswith("version"):
            return line.split("=", 1)[1].strip().strip('"')
    return "0.0.0"


def engine_files(tracked: Iterable[str]) -> list[str]:
    """The engine's tracked files that ship (paths relative to ai-clipper/)."""
    out: list[str] = []
    for f in tracked:
        top = f.split("/", 1)[0]
        if top in EXCLUDE_TOP or f.endswith((".mp4", ".wav", ".pyc")) or "/__pycache__/" in f:
            continue
        out.append(f)
    return sorted(out)


def launcher() -> str:
    root = f"/{APP_SUPPORT}"
    return f"""#!/bin/sh
# content-automator: the engine CLI, on the bundled Python (M7.1).
cd "{root}/engine" || exit 1
exec "{root}/runtime/python/bin/python3" -m engine "$@"
"""


def postinstall() -> str:
    root = f"/{APP_SUPPORT}"
    app = f"/Applications/{MENUBAR_APP}"
    return f"""#!/bin/sh
# Runs as root once the payload is in place: link the CLI and start the engine for the logged-in user.
mkdir -p /usr/local/bin
ln -sf "{root}/bin/content-automator" /usr/local/bin/content-automator
USER_NAME=$(stat -f%Su /dev/console)
if [ -n "$USER_NAME" ] && [ "$USER_NAME" != "root" ]; then
  USER_ID=$(id -u "$USER_NAME")
  launchctl asuser "$USER_ID" sudo -u "$USER_NAME" "{root}/bin/content-automator" agent install || true
  if [ -x "{app}/Contents/MacOS/{MENUBAR_BIN}" ]; then
    launchctl asuser "$USER_ID" sudo -u "$USER_NAME" "{app}/Contents/MacOS/{MENUBAR_BIN}" --login-item on || true
    # An upgrade replaces the app under a running copy: quit it so the new one opens, not the old code.
    pkill -U "$USER_ID" -x "{MENUBAR_BIN}" && sleep 1
    launchctl asuser "$USER_ID" sudo -u "$USER_NAME" open "{app}" || true
  fi
fi
exit 0
"""


def _run(cmd: list[str], **kw: object) -> subprocess.CompletedProcess[str]:
    print("+", " ".join(cmd), flush=True)
    return subprocess.run(cmd, check=True, text=True, **kw)  # type: ignore[call-overload]


def _clean_env(**extra: str) -> dict[str, str]:
    """This process's env without the active venv (run under `uv run`, uv would answer with it)."""
    env = {k: v for k, v in os.environ.items() if k not in ("VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT")}
    return {**env, **extra}


def _python_home() -> Path:
    """The standalone CPython uv manages (not the framework Python the dev venv uses)."""
    _run(["uv", "python", "install", PYTHON])
    # --no-project: otherwise uv answers with the project's .venv (the framework Python)
    find = ["uv", "python", "find", "--managed-python", "--no-project", PYTHON]
    got = subprocess.run(find, check=True, text=True, capture_output=True, cwd=tempfile.gettempdir(), env=_clean_env())
    exe = got.stdout.strip()
    if "/uv/python/" not in str(Path(exe).resolve()):
        raise SystemExit(f"expected uv's standalone Python, got {exe}")
    return Path(exe).resolve().parent.parent


def stage_runtime(dest: Path) -> None:
    home = _python_home()
    shutil.copytree(home, dest, symlinks=True)
    with tempfile.TemporaryDirectory() as tmp:
        env = _clean_env(UV_PROJECT_ENVIRONMENT=str(Path(tmp) / "venv"))
        _run(["uv", "sync", "--frozen", "--no-dev", "--offline", "--no-install-project", "--python",
              str(dest / "bin" / "python3")], cwd=ENGINE_DIR, env=env)  # fmt: skip
        site = next((Path(tmp) / "venv" / "lib").glob("python3.*/site-packages"))
        target = next((dest / "lib").glob("python3.*/site-packages"))
        for item in site.iterdir():
            if item.name in ("_virtualenv.py", "_virtualenv.pth") or item.name.startswith("__editable__"):
                continue
            to = target / item.name
            if item.is_dir():
                shutil.copytree(item, to, symlinks=True, dirs_exist_ok=True)
            else:
                shutil.copy2(item, to)
    for p in (dest / "lib").glob("python3.*/_sysconfigdata_*.py"):  # it says where uv put Python on this Mac
        p.write_text(p.read_text().replace(str(home), f"/{APP_SUPPORT}/runtime/python"))
    for p in (dest / "lib").glob("python3.*/test"):  # CPython's own test suite
        shutil.rmtree(p, ignore_errors=True)


def stage_menubar(root: Path) -> None:
    """The Tauri app, built from panel/ (needs Rust: `. ~/.cargo/env`)."""
    if shutil.which("cargo") is None:
        raise SystemExit("the menu-bar app needs Rust (cargo isn't on PATH); or pass --no-menubar")
    # Rust keeps source paths for its crash messages: not the ones on this Mac, with someone's name in them.
    flags = f"{os.environ.get('RUSTFLAGS', '')} --remap-path-prefix={Path.home()}=/build".strip()
    _run(["pnpm", "exec", "tauri", "build"], cwd=REPO / "panel", env={**os.environ, "RUSTFLAGS": flags})
    built = REPO / "panel" / "src-tauri" / "target" / "release" / "bundle" / "macos" / MENUBAR_APP
    shutil.copytree(built, root / "Applications" / MENUBAR_APP, symlinks=True)


def stage(root: Path, *, panel: bool = True, menubar: bool = True) -> None:
    """Lay out the payload under `root` (the future /)."""
    app = root / APP_SUPPORT
    tracked = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
        cwd=ENGINE_DIR,
        check=True,
        text=True,
        capture_output=True,
    )
    for f in engine_files(tracked.stdout.splitlines()):
        src = ENGINE_DIR / f
        if src.is_file():
            to = app / "engine" / f
            to.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, to)
    stage_runtime(app / "runtime" / "python")
    # The installed folders are root-owned, so Python can't cache bytecode at run time: compile it now, with
    # the bundled interpreter (its magic number), or every start recompiles numpy and friends.
    py = app / "runtime" / "python" / "bin" / "python3"
    _run([str(py), "-m", "compileall", "-q", "-j0", str(app / "runtime" / "python" / "lib"), str(app / "engine")],
         stdout=subprocess.DEVNULL)  # fmt: skip
    bin_dir = app / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    uv = shutil.which("uv")  # the Qwen download builds its env with uv (engine/panel_api.find_uv)
    if uv is None:
        raise SystemExit("uv isn't on PATH")
    shutil.copy2(Path(uv).resolve(), bin_dir / "uv")
    (bin_dir / "content-automator").write_text(launcher())
    (bin_dir / "content-automator").chmod(0o755)
    if panel:
        _run(["pnpm", "package"], cwd=REPO / "panel")
        shutil.copytree(REPO / "panel" / "build" / "com.contentautomator.panel",
                        root / PLUGIN_DEST / "com.contentautomator.panel")  # fmt: skip
    if menubar:
        stage_menubar(root)


def _sign_binaries(root: Path, identity: str) -> None:
    """Hardened-runtime signatures on every Mach-O in the payload (needed for notarization)."""
    for p in sorted(root.rglob("*")):
        if p.is_symlink() or not p.is_file():
            continue
        with p.open("rb") as fh:
            magic = fh.read(4)
        if magic in (b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe"):
            _run(["codesign", "--force", "--timestamp", "--options", "runtime", "--sign", identity, str(p)])
    # Then each app bundle as a whole (its executable was signed above; the bundle seals its resources).
    for app in sorted(root.glob("Applications/*.app")):
        _run(["codesign", "--force", "--timestamp", "--options", "runtime", "--sign", identity, str(app)])


def build(out_dir: Path, *, panel: bool = True, menubar: bool = True, sign_app: str | None = None,
          sign_installer: str | None = None, notary_profile: str | None = None) -> Path:  # fmt: skip
    out_dir.mkdir(parents=True, exist_ok=True)
    pkg = out_dir / f"ContentAutomator-{version()}.pkg"
    with tempfile.TemporaryDirectory() as tmp:
        root, scripts = Path(tmp) / "root", Path(tmp) / "scripts"
        stage(root, panel=panel, menubar=menubar)
        scripts.mkdir()
        (scripts / "postinstall").write_text(postinstall())
        (scripts / "postinstall").chmod(0o755)
        if sign_app:
            _sign_binaries(root, sign_app)
        components = Path(tmp) / "components.plist"
        _run(["pkgbuild", "--analyze", "--root", str(root), str(components)])
        pinned = [{**c, "BundleIsRelocatable": False} for c in plistlib.loads(components.read_bytes())]
        components.write_bytes(plistlib.dumps(pinned))  # never "follow" a moved copy of a bundle
        cmd = ["pkgbuild", "--root", str(root), "--identifier", PKG_ID, "--version", version(),
               "--scripts", str(scripts), "--install-location", "/", "--component-plist", str(components)]  # fmt: skip
        if sign_installer:
            cmd += ["--sign", sign_installer, "--timestamp"]
        _run([*cmd, str(pkg)])
    if notary_profile:
        if not sign_installer:
            raise SystemExit("notarizing needs --sign-installer")
        _run(["xcrun", "notarytool", "submit", str(pkg), "--keychain-profile", notary_profile, "--wait"])
        _run(["xcrun", "stapler", "staple", str(pkg)])
    print(f"built {pkg} ({pkg.stat().st_size / 1e6:.0f} MB){'' if sign_installer else ' (unsigned)'}")
    return pkg


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="installer.build", description=__doc__.split("\n\n")[0] if __doc__ else None)
    ap.add_argument("--out", type=Path, default=REPO / "dist")
    ap.add_argument("--no-panel", action="store_true")
    ap.add_argument("--no-menubar", action="store_true", help="leave out the menu-bar app (no Rust needed)")
    ap.add_argument("--sign-app", help="Developer ID Application identity for the binaries")
    ap.add_argument("--sign-installer", help="Developer ID Installer identity for the .pkg")
    ap.add_argument("--notary-profile", help="notarytool keychain profile (xcrun notarytool store-credentials)")
    a = ap.parse_args(argv)
    build(a.out, panel=not a.no_panel, menubar=not a.no_menubar, sign_app=a.sign_app, sign_installer=a.sign_installer,
          notary_profile=a.notary_profile)  # fmt: skip
    return 0


if __name__ == "__main__":
    sys.exit(main())
