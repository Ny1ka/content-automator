"""API keys for opt-in media sources (Pexels, Freesound): the user's own, in the macOS Keychain.

Service "content-automator.media", one item per source. Keys never go in settings.json or logs, and
never on a command line: they're written through `security -i`'s stdin, as the Twitch login is.
"""

from __future__ import annotations

import re
import subprocess
from collections.abc import Callable
from typing import Any

SERVICE = "content-automator.media"
KEYED = ("pexels", "freesound")
_KEY = re.compile(r"^[A-Za-z0-9_\-]{8,128}$")


class KeyError_(ValueError):  # noqa: N801 (not the builtin)
    pass


class Keys:
    def __init__(self, runner: Callable[..., Any] = subprocess.run) -> None:
        self._run = runner

    def get(self, source: str) -> str | None:
        r = self._run(
            ["security", "find-generic-password", "-s", SERVICE, "-a", source, "-w"], capture_output=True, text=True
        )
        v = str(r.stdout or "").strip()
        return v if r.returncode == 0 and v else None

    def set(self, source: str, key: str) -> None:
        if source not in KEYED:
            raise KeyError_(f"{source} doesn't use a key")
        key = key.strip()
        if not _KEY.match(key):
            raise KeyError_("that doesn't look like an API key: paste it again from the site")
        r = self._run(
            ["security", "-i"], input=f"add-generic-password -U -s {SERVICE} -a {source} -w '{key}'\n",
            capture_output=True, text=True,
        )  # fmt: skip
        if r.returncode != 0:
            raise KeyError_("couldn't save the key to the Keychain")

    def delete(self, source: str) -> None:
        self._run(["security", "delete-generic-password", "-s", SERVICE, "-a", source], capture_output=True)

    def status(self) -> dict[str, bool]:
        return {s: self.get(s) is not None for s in KEYED}
