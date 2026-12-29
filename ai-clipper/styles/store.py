"""Preset management (§7.3, M4.1): the user's style packs, next to the read-only builtins.

A user pack is a folder `<styles_dir>/<slug>/` with `style.json`, `style.md`, `refs.json`,
`feedback.jsonl` and `assets/`. The slug is fixed at creation (edits, versions and builds point at it);
renaming changes only the display name. Deleting moves the folder into `<styles_dir>/.trash/`, so a
mistake can be undone in Finder. Import unpacks a `.zip` only after every entry passes the checks.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import time
import zipfile
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any, cast
from urllib.parse import urlparse

from pydantic import ValidationError

from .pack import BUILTIN_DIR, SLUG_RE, STYLE_SCHEMA_VERSION, StylePack, builtin_slugs

# §7.3 says 1–10; Nyika (2026-12-21) wants creator presets learned from many of one creator's clips
MAX_REFS = 50
MAX_ZIP_BYTES = 512 * 1024 * 1024  # unpacked total; assets are SFX, music beds, LUTs, fonts
MAX_ZIP_FILES = 2000
PACK_FILES = ("style.json", "style.md", "refs.json", "feedback.jsonl")
ASSET_DIRS = ("sfx", "music", "luts", "fonts", "overlays")
ASSET_FILES = ("caption_template.json",)
LINK_HOSTS_HINT = "a YouTube, TikTok, Instagram, Twitch or other video link, or a video file"


class PresetError(ValueError):
    """A request the user can fix; the message is shown as is."""


def slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:36]
    return s if len(s) >= 2 else f"preset_{s}".strip("_")


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _write_atomic(path: Path, text: str) -> None:
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.replace(tmp, path)


def _deep_merge(base: dict[str, Any], patch: dict[str, Any], prefix: str = "") -> list[str]:
    """Merge `patch` into `base` in place; return the dotted paths of the leaves it set."""
    changed: list[str] = []
    for k, v in patch.items():
        path = f"{prefix}{k}"
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            changed += _deep_merge(base[k], v, f"{path}.")  # pyright: ignore[reportUnknownArgumentType]
        else:
            base[k] = v
            changed.append(path)
    return changed


def _leaves(patch: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in patch.items():
        if isinstance(v, dict):
            out |= _leaves(cast(dict[str, Any], v), f"{prefix}{k}.")
        else:
            out[f"{prefix}{k}"] = v
    return out


class PresetStore:
    def __init__(self, user_dir: Path, builtin_dir: Path = BUILTIN_DIR) -> None:
        self.user_dir = user_dir.expanduser()
        self.builtin_dir = builtin_dir

    # -------------------------------------------------------------- lookups

    def _user(self, slug: str) -> Path:
        if not re.fullmatch(SLUG_RE, slug):
            raise PresetError(f"{slug!r} isn't a preset id")
        return self.user_dir / slug

    def is_builtin(self, slug: str) -> bool:
        return slug in builtin_slugs() and not (self.user_dir / slug / "style.json").exists()

    def folder(self, slug: str) -> Path:
        u = self._user(slug)
        if (u / "style.json").exists():
            return u
        if (self.builtin_dir / slug / "style.json").exists():
            return self.builtin_dir / slug
        raise PresetError(f"there's no preset {slug!r}")

    def slugs(self) -> list[str]:
        dirs = list(self.user_dir.iterdir()) if self.user_dir.exists() else []
        user = sorted(d.name for d in dirs if (d / "style.json").exists() and not d.name.startswith("."))
        return [*[s for s in builtin_slugs() if s not in user], *user]

    def _editable(self, slug: str) -> Path:
        if self.is_builtin(slug):
            raise PresetError("built-in presets can't be changed; duplicate it first")
        return self.folder(slug)

    def pack(self, slug: str) -> StylePack:
        return StylePack.model_validate_json((self.folder(slug) / "style.json").read_text())

    def refs(self, slug: str) -> dict[str, Any]:
        f = self.folder(slug) / "refs.json"
        try:
            raw: Any = json.loads(f.read_text())
        except (FileNotFoundError, json.JSONDecodeError):
            raw = {}
        data: dict[str, Any] = cast(dict[str, Any], raw) if isinstance(raw, dict) else {}
        items: list[Any] = list(data.get("refs") or [])
        refs = [cast(dict[str, Any], r) for r in items if isinstance(r, dict)]
        return {
            "refs": refs,
            "learned": data.get("learned"),
            "score": data.get("score"),
            "learning": data.get("learning"),
            "last_check": data.get("last_check"),
        }

    def summary(self, slug: str) -> dict[str, Any]:
        p = self.pack(slug)
        r = self.refs(slug)
        return {
            "slug": p.slug,
            "name": p.name,
            "description": p.description,
            "aspect": p.format.aspect,
            "builtin": self.is_builtin(slug),
            "refs": len(r["refs"]),
            "learned": r["learned"],
            "score": r["score"],
        }

    def list(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for s in self.slugs():
            try:
                out.append(self.summary(s))
            except (ValidationError, OSError, PresetError):
                continue  # a hand-broken pack is skipped, not fatal; `get` shows the error
        return out

    def get(self, slug: str) -> dict[str, Any]:
        folder = self.folder(slug)
        md = folder / "style.md"
        return {
            **self.summary(slug),
            "style": json.loads((folder / "style.json").read_text()),
            "style_md": md.read_text() if md.exists() else "",
            "references": self.refs(slug)["refs"],
            "learning": self.refs(slug).get("learning"),
            "last_check": self.refs(slug).get("last_check"),
            "report": str(folder / "report.html") if (folder / "report.html").exists() else None,
            "folder": str(folder),
        }

    # -------------------------------------------------------------- changes

    def _unique_slug(self, base: str) -> str:
        taken: set[str] = set(self.slugs())
        if self.user_dir.exists():
            taken |= {d.name for d in self.user_dir.iterdir()}
        slug, n = base, 2
        while slug in taken:
            slug = f"{base[:36]}_{n}"
            n += 1
        return slug

    def _check_name(self, name: str) -> str:
        name = " ".join(str(name).split())
        if not name:
            raise PresetError("give the preset a name")
        if len(name) > 60:
            raise PresetError("keep the name under 60 characters")
        if any(self.pack(s).name.casefold() == name.casefold() for s in self.slugs()):
            raise PresetError(f"there's already a preset called “{name}”")
        return name

    def create(self, name: str, base: str = "shorts_9x16") -> dict[str, Any]:
        """A new preset starts as a copy of `base` (a builtin or one of the user's), without its refs."""
        name = self._check_name(name)
        src = self.folder(base)
        slug = self._unique_slug(slugify(name))
        self.user_dir.mkdir(parents=True, exist_ok=True)
        tmp = Path(tempfile.mkdtemp(dir=self.user_dir, prefix=f".new_{slug}_"))
        try:
            data = json.loads((src / "style.json").read_text())
            data.update(slug=slug, name=name, schema_version=STYLE_SCHEMA_VERSION)
            data["provenance"] = {}
            StylePack.model_validate(data)
            (tmp / "style.json").write_text(json.dumps(data, indent=2) + "\n")
            if (src / "style.md").exists():
                shutil.copy2(src / "style.md", tmp / "style.md")
            if (src / "assets").is_dir():
                shutil.copytree(src / "assets", tmp / "assets", symlinks=False)
            refs: dict[str, Any] = {"refs": [], "learned": None, "score": None, "base": base}
            (tmp / "refs.json").write_text(json.dumps(refs) + "\n")
            (tmp / "feedback.jsonl").touch()
            os.replace(tmp, self.user_dir / slug)
        except BaseException:
            shutil.rmtree(tmp, ignore_errors=True)
            raise
        return self.summary(slug)

    def duplicate(self, slug: str, name: str | None = None) -> dict[str, Any]:
        base = self.pack(slug).name
        if name is None:
            name, n = f"{base} copy", 2
            while any(self.pack(s).name.casefold() == name.casefold() for s in self.slugs()):
                name, n = f"{base} copy {n}", n + 1
        return self.create(name, base=slug)

    def rename(self, slug: str, name: str) -> dict[str, Any]:
        folder = self._editable(slug)
        if self.pack(slug).name == " ".join(str(name).split()):
            return self.summary(slug)
        name = self._check_name(name)
        data = json.loads((folder / "style.json").read_text())
        data["name"] = name
        _write_atomic(folder / "style.json", json.dumps(data, indent=2) + "\n")
        return self.summary(slug)

    def update(self, slug: str, patch: dict[str, Any], source: str = "hand") -> dict[str, Any]:
        """Change values in style.json. The slug, schema and provenance can't be patched; every leaf the
        patch sets is recorded in provenance with `source`."""
        folder = self._editable(slug)
        bad = {"slug", "schema_version", "provenance", "name"} & set(patch)
        if bad:
            raise PresetError(f"can't change {', '.join(sorted(bad))} here")
        data = json.loads((folder / "style.json").read_text())
        changed = _deep_merge(data, patch)
        data["schema_version"] = STYLE_SCHEMA_VERSION
        prov = dict(data.get("provenance") or {})
        prov.update({c: source for c in changed if c != "description"})
        data["provenance"] = prov
        try:
            StylePack.model_validate(data)
        except ValidationError as e:
            err = e.errors()[0]
            where = ".".join(str(x) for x in err["loc"])
            raise PresetError(f"{where}: {err['msg']}") from None
        _write_atomic(folder / "style.json", json.dumps(data, indent=2) + "\n")
        return self.get(slug)

    def values(self, slug: str, patch: dict[str, Any]) -> dict[str, Any]:
        """What a style has now where `patch` would change it, with where each value came from, for `put_back`."""
        data = json.loads((self.folder(slug) / "style.json").read_text())
        prov: dict[str, Any] = data.get("provenance") or {}
        out: dict[str, Any] = {}
        for path in _leaves(patch):
            at: Any = data
            for k in path.split("."):
                at = cast(dict[str, Any], at).get(k) if isinstance(at, dict) else None
            out[path] = {"value": at, "source": prov.get(path)}
            section = path.split(".")[0]
            if section != path and section not in data:  # the file leaves all of it to the defaults
                out[section] = {"value": None, "source": prov.get(section)}
        return out

    def put_back(self, slug: str, was: dict[str, Any], now: dict[str, Any]) -> dict[str, Any]:
        """Undo one `update`: the values and where they came from. `now`: what that update set. If any of it has been
        changed since, nothing is touched."""
        folder = self._editable(slug)
        f = folder / "style.json"
        data = json.loads(f.read_text())
        prov: dict[str, Any] = dict(data.get("provenance") or {})
        have = self.values(slug, now)
        if any(have[k]["value"] != v for k, v in _leaves(now).items()):
            raise PresetError("that style has changed since")
        for path, old in sorted(was.items(), key=lambda x: -x[0].count(".")):  # what's in a part before the part
            *into, last = path.split(".")
            at: dict[str, Any] = data
            for k in into:
                at = at.setdefault(k, {})
            if old["value"] is None:
                if not (isinstance(at.get(last), dict) and at[last]):  # something else was set in it since
                    at.pop(last, None)
            else:
                at[last] = old["value"]
            if old["source"] is None:
                prov.pop(path, None)
            else:
                prov[path] = old["source"]
        data["provenance"] = prov
        StylePack.model_validate(data)
        _write_atomic(f, json.dumps(data, indent=2) + "\n")
        return self.get(slug)

    def delete(self, slug: str) -> dict[str, Any]:
        folder = self._editable(slug)
        trash = self.user_dir / ".trash"
        trash.mkdir(parents=True, exist_ok=True)
        dest = trash / f"{slug}-{time.strftime('%Y%m%d-%H%M%S')}"
        os.replace(folder, dest)
        return {"ok": True, "trash": str(dest)}

    # -------------------------------------------------------------- references

    def _save_refs(self, folder: Path, refs: list[dict[str, Any]]) -> None:
        f = folder / "refs.json"
        try:
            data = json.loads(f.read_text())
        except (FileNotFoundError, json.JSONDecodeError):
            data = {}
        data["refs"] = refs
        _write_atomic(f, json.dumps(data, indent=2) + "\n")

    def set_learned(self, slug: str, refs: list[dict[str, Any]], learned: dict[str, Any] | None) -> None:
        """After Learn Style: each reference's status and summary, and what was learned (or None)."""
        folder = self._editable(slug)
        f = folder / "refs.json"
        try:
            data = json.loads(f.read_text())
        except (FileNotFoundError, json.JSONDecodeError):
            data = {}
        data["refs"] = refs
        if learned is not None:
            data["learned"] = learned["learned"]
            data["learning"] = learned
        _write_atomic(f, json.dumps(data, indent=2) + "\n")

    def set_score(self, slug: str, check: dict[str, Any], video: str) -> None:
        """The latest output style check: its score is the preset's style score."""
        folder = self._editable(slug)
        f = folder / "refs.json"
        try:
            data = json.loads(f.read_text())
        except (FileNotFoundError, json.JSONDecodeError):
            data = {}
        data["score"] = check["score"]
        data["last_check"] = {
            "score": check["score"],
            "metrics": check["metrics"],
            "qc": check["qc"],
            "video": video,
            "checked": _now(),
        }
        _write_atomic(f, json.dumps(data, indent=2) + "\n")

    @staticmethod
    def check_ref(value: str) -> dict[str, str]:
        v = str(value).strip()
        u = urlparse(v)
        if u.scheme in ("http", "https"):
            if not u.netloc or "." not in u.netloc:
                raise PresetError(f"that link doesn't look right; paste {LINK_HOSTS_HINT}")
            return {"kind": "link", "value": v}
        if u.scheme:
            raise PresetError(f"only web links (https://…) or files; paste {LINK_HOSTS_HINT}")
        p = Path(v).expanduser()
        if not p.is_absolute():
            raise PresetError(f"paste {LINK_HOSTS_HINT}")
        if not p.is_file():
            raise PresetError(f"there's no file at {p}")
        return {"kind": "file", "value": str(p.resolve())}

    def add_ref(self, slug: str, value: str) -> dict[str, Any]:
        folder = self._editable(slug)
        refs = self.refs(slug)["refs"]
        if len(refs) >= MAX_REFS:
            raise PresetError(f"a preset learns from at most {MAX_REFS} references; remove one first")
        ref = self.check_ref(value)
        if any(r.get("value") == ref["value"] for r in refs):
            raise PresetError("that reference is already in this preset")
        ids = {str(r.get("id")) for r in refs}
        n = 1
        while f"r{n}" in ids:
            n += 1
        refs.append({"id": f"r{n}", **ref, "added": _now(), "analyzed": None})
        self._save_refs(folder, refs)
        return self.get(slug)

    def remove_ref(self, slug: str, ref_id: str) -> dict[str, Any]:
        folder = self._editable(slug)
        refs = self.refs(slug)["refs"]
        kept = [r for r in refs if r.get("id") != ref_id]
        if len(kept) == len(refs):
            raise PresetError("that reference isn't in this preset")
        self._save_refs(folder, kept)
        return self.get(slug)

    # -------------------------------------------------------------- import / export

    def export(self, slug: str, dest_dir: Path) -> Path:
        folder = self.folder(slug)
        dest_dir = dest_dir.expanduser()
        dest_dir.mkdir(parents=True, exist_ok=True)
        out = dest_dir / f"{slug}.zip"
        n = 2
        while out.exists():
            out = dest_dir / f"{slug}_{n}.zip"
            n += 1
        tmp = out.with_name(f".{out.name}.tmp")
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            for name in PACK_FILES:
                if (folder / name).is_file():
                    z.write(folder / name, f"{slug}/{name}")
            assets = folder / "assets"
            if assets.is_dir():
                for f in sorted(assets.rglob("*")):
                    if f.is_file() and not f.is_symlink():
                        z.write(f, f"{slug}/{f.relative_to(folder).as_posix()}")
        os.replace(tmp, out)
        return out

    @staticmethod
    def _allowed(rel: PurePosixPath) -> bool:
        parts = rel.parts
        if not parts or any(p in ("", ".", "..") or p.startswith(".") for p in parts):
            return False
        if len(parts) == 1:
            return parts[0] in PACK_FILES
        if parts[0] != "assets":
            return False
        return (len(parts) == 2 and parts[1] in ASSET_FILES) or (len(parts) >= 3 and parts[1] in ASSET_DIRS)

    def import_zip(self, path: Path) -> dict[str, Any]:
        """Check every entry, then unpack into a temp folder, validate style.json, and move it in under a
        fresh slug if the pack's own one is taken. Anything off refuses the whole zip."""
        path = path.expanduser()
        if not path.is_file():
            raise PresetError(f"there's no file at {path}")
        try:
            z = zipfile.ZipFile(path)
        except zipfile.BadZipFile:
            raise PresetError("that file isn't a preset .zip") from None
        with z:
            infos = [i for i in z.infolist() if not i.is_dir()]
            if len(infos) > MAX_ZIP_FILES:
                raise PresetError("that .zip has too many files to be a preset")
            if sum(i.file_size for i in infos) > MAX_ZIP_BYTES:
                raise PresetError("that .zip is too big to be a preset (over 512 MB unpacked)")
            names = [PurePosixPath(i.filename) for i in infos]
            if any(n.is_absolute() or "\\" in i.filename for n, i in zip(names, infos, strict=True)):
                raise PresetError("that .zip has unsafe paths in it")
            roots = {n.parts[0] for n in names if len(n.parts) > 1}
            prefix = roots.pop() if len(roots) == 1 and all(len(n.parts) > 1 for n in names) else None
            plan: list[tuple[zipfile.ZipInfo, PurePosixPath]] = []
            for info, n in zip(infos, names, strict=True):
                rel = PurePosixPath(*n.parts[1:]) if prefix else n
                if (info.external_attr >> 16) & 0o170000 == 0o120000:
                    raise PresetError("that .zip has links in it, which presets don't use")
                if not self._allowed(rel):
                    raise PresetError(f"that .zip has a file a preset doesn't use: {info.filename}")
                plan.append((info, rel))
            if not any(str(rel) == "style.json" for _, rel in plan):
                raise PresetError("that .zip has no style.json, so it isn't a preset")
            self.user_dir.mkdir(parents=True, exist_ok=True)
            tmp = Path(tempfile.mkdtemp(dir=self.user_dir, prefix=".import_"))
            try:
                for info, rel in plan:
                    dest = tmp.joinpath(*rel.parts)
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    with z.open(info) as src, dest.open("wb") as out:
                        shutil.copyfileobj(src, out)
                try:
                    data = json.loads((tmp / "style.json").read_text())
                    pack = StylePack.model_validate(data)
                except (ValidationError, json.JSONDecodeError) as e:
                    raise PresetError(f"that preset's style.json isn't valid: {str(e).splitlines()[0]}") from None
                slug = self._unique_slug(pack.slug)
                name = pack.name
                if any(self.pack(s).name.casefold() == name.casefold() for s in self.slugs()):
                    name = f"{name} (imported)"[:60]
                data.update(slug=slug, name=name)
                (tmp / "style.json").write_text(json.dumps(data, indent=2) + "\n")
                if not (tmp / "refs.json").exists():
                    (tmp / "refs.json").write_text(json.dumps({"refs": [], "learned": None, "score": None}) + "\n")
                (tmp / "feedback.jsonl").touch()
                os.replace(tmp, self.user_dir / slug)
            except BaseException:
                shutil.rmtree(tmp, ignore_errors=True)
                raise
        return self.summary(slug)
