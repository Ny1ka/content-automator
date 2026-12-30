"""User settings (settings.json in the data dir), edited from the panel's Settings sheet and first run.

Patches are validated key by key against DEFAULTS: unknown keys, wrong types and values outside an
enum are rejected, so a bad client can't write junk the engine later trips on.
"""

from __future__ import annotations

import copy
import json
import os
import threading
from pathlib import Path
from typing import Any, ClassVar

SCHEMA = 1
RESOURCE_MODES = ("background", "balanced", "fast")
NO_STYLE = "none"  # edits go by what the user says (docs/CHAT_UI_SPEC.md §4)

DEFAULTS: dict[str, Any] = {
    "schema": SCHEMA,
    "first_run_done": False,
    "resource_mode": "balanced",
    "pause_while_live": True,
    "paused_by_hand": False,  # the "I'm streaming" switch (§4 "pauses on request"; the menu-bar app, M7.2)
    "default_preset": NO_STYLE,  # the usual style. Someone with a settings.json already keeps theirs
    "folders": {
        "vods": "~/Movies",
        "library": "~/Movies/Content Automator/Library",
        "renders": "~/Movies/Content Automator/Renders",
        "styles": "~/Movies/Content Automator/Styles",  # the user's presets (M4.1); builtins ship with the app
    },
    "ai": {"tier1": True, "tier2": True},
    "media_sources": {"commons": False, "pexels": False, "freesound": False},
    # What edits have in them when they're made without a style of the user's own (styles/include.py)
    "include": {"captions": "auto", "zooms": "auto", "sounds": "auto", "pictures": "auto", "music": "auto"},
    # Edits open on a timeline when Resolve is running; and, if they want it, Resolve is started for them when it isn't
    "resolve": {"open_edits": True, "build_anyway": False},
    "appearance": "system",  # the free window. Over Resolve the panel is always dark
    "twitch": {"client_id": ""},  # the user's own Twitch app (dev.twitch.tv), public client
}

PRESETS = ("shorts_9x16", "shorts_1x1")  # styles/builtin: the default preset for shorts
BUILD_PRESETS = (*PRESETS, "longform_16x9")  # anything a build may use
# default_preset may be NO_STYLE or any preset (M4.1); panel_api checks it exists, and a build falls back to
# shorts_9x16 if the user deleted it since.
ENUMS: dict[str, tuple[str, ...]] = {
    "resource_mode": RESOURCE_MODES,
    "appearance": ("system", "dark", "light"),
    **{f"include.{k}": ("auto", "on", "off") for k in ("captions", "zooms", "sounds", "pictures", "music")},
}


class SettingsError(ValueError):
    pass


def _merge(base: dict[str, Any], patch: dict[str, Any], defaults: dict[str, Any], path: str) -> None:
    for key, value in patch.items():
        dotted = f"{path}{key}"
        if key == "schema" or key not in defaults:
            raise SettingsError(f"unknown setting {dotted!r}")
        want = defaults[key]
        if isinstance(want, dict):
            if not isinstance(value, dict):
                raise SettingsError(f"{dotted} must be an object")
            _merge(base[key], value, want, f"{dotted}.")  # pyright: ignore[reportUnknownArgumentType]
            continue
        if type(value) is not type(want):  # bool is not int here, on purpose
            raise SettingsError(f"{dotted} must be {type(want).__name__}")
        if dotted in ENUMS and value not in ENUMS[dotted]:
            raise SettingsError(f"{dotted} must be one of {', '.join(ENUMS[dotted])}")
        if path == "folders." and not (value.startswith("/") or value.startswith("~")):
            raise SettingsError(f"{dotted} must be an absolute path")
        base[key] = value


def _fill(stored: dict[str, Any], defaults: dict[str, Any]) -> dict[str, Any]:
    """Defaults overlaid with the stored values that are still valid (a hand-edited file can't break us)."""
    out = copy.deepcopy(defaults)
    for key, value in stored.items():
        if key not in defaults or key == "schema":
            continue
        try:
            _merge(out, {key: value}, defaults, "")
        except SettingsError:
            continue
    return out


class Settings:
    def __init__(self, root: Path) -> None:
        self.path = root / "settings.json"
        self._lock = threading.Lock()

    def get(self) -> dict[str, Any]:
        try:
            stored = json.loads(self.path.read_text())
        except (FileNotFoundError, json.JSONDecodeError):
            stored = {}
        return _fill(stored if isinstance(stored, dict) else {}, DEFAULTS)  # pyright: ignore[reportUnknownArgumentType]

    def patch(self, changes: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            current = self.get()
            _merge(current, changes, DEFAULTS, "")
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(current, indent=2, sort_keys=True))
            os.replace(tmp, self.path)
            return current

    def folder(self, name: str) -> Path:
        return Path(str(self.get()["folders"][name])).expanduser()


def ai_config(root: Path | None = None) -> Any:
    """The router config the user's AI model switches ask for (Rules/Tier 0 always stays last)."""
    from ai.models import in_use
    from ai.router import AIConfig, Tier
    from index.paths import data_root

    r = root or data_root()
    on = Settings(r).get()["ai"]
    order: list[Tier] = [t for t in ("tier1", "tier2") if on[t]]
    return AIConfig(order=(*order, "tier0"), tier2_model=in_use().id, cache_path=r / "ai_cache.sqlite")


class ModelRouter:
    """The on-device models the switches in Settings allow, as they are now. One for each data folder: the chat and the
    changes to an edit share it, so a model that has been loaded stays warm and is never loaded twice."""

    _all: ClassVar[dict[Path, ModelRouter]] = {}

    def __init__(self, settings: Settings, root: Path) -> None:
        self._settings = settings
        self._root = root
        self._lock = threading.Lock()
        self._made: tuple[Any, Any] | None = None  # (the switches and the model it was made for, the router)

    @classmethod
    def of(cls, settings: Settings, root: Path) -> ModelRouter:
        return cls._all.setdefault(root, cls(settings, root))

    def __call__(self) -> Any:
        from ai.models import in_use
        from ai.router import Router

        on = {**self._settings.get()["ai"], "model": in_use().id}
        with self._lock:
            if self._made is None or self._made[0] != on:
                cfg = ai_config(self._root)
                self._made = (on, None if cfg.disabled else Router(cfg))
            return self._made[1]
