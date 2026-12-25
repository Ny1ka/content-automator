"""The media library (§7.6, M5.1): folders the user owns, indexed like a VOD, searched locally.

`<library>/{memes,reactions,images,clips,sfx,music}` plus anything else the user adds. Each file gets:
- its kind (image, video, audio), size and length;
- tags: words from its name and folders, and any the user wrote in a sidecar;
- for pictures and videos (one keyframe): Vision labels, OCR text, face count, and a MobileCLIP
  embedding when the model is installed.

Where a file came from lives in a sidecar next to it, `<file>.ca.json`: `{"source", "url", "license",
"credit", "tags"}`. Downloaded media always gets one, so its license survives a rebuilt database. A file
without one is the user's own ("library", license "own").

The database (`library.sqlite` in the data dir) is a cache: `scan()` re-reads only files whose size or
modified time changed, and forgets files that are gone.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import sqlite3
import subprocess
import threading
import time
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

import numpy as np

from index.paths import data_root

log = logging.getLogger("media.library")

FOLDERS = ("memes", "reactions", "images", "clips", "sfx", "music")
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".heic", ".bmp", ".tif", ".tiff"}
VIDEO_EXT = {".mp4", ".mov", ".m4v", ".webm", ".mkv", ".gif"}
AUDIO_EXT = {".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".aif", ".aiff"}
SIDECAR = ".ca.json"
SCHEMA = 1

_SPLIT = re.compile(r"[^0-9a-zA-Z]+|(?<=[a-z])(?=[A-Z])")
_STOP = frozenset(
    "a an and the of to in on at for with my me i is it this that img image photo pic final copy new "
    "untitled screenshot screen shot video clip mov mp4 jpg png edit".split()
)


def words(text: str) -> list[str]:
    """Lower-case word stems for matching: 'ShockedCat_02.png' -> ['shocked', 'cat']."""
    out: list[str] = []
    for w in _SPLIT.split(text):
        w = w.lower()
        if len(w) < 2 or w.isdigit() or w in _STOP:
            continue
        out.append(stem(w))
    return out


def stem(w: str) -> str:
    """A light plural/verb stem, so 'cats'/'cat' and 'laughing'/'laugh' meet. Not a real stemmer."""
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 5 and w.endswith("ing"):
        return w[:-3]
    if len(w) > 3 and w.endswith("es") and w[:-2].endswith(("s", "x", "z", "ch", "sh")):
        return w[:-2]
    if len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is")):
        return w[:-1]
    return w


@dataclass
class Asset:
    id: str
    path: str
    category: str  # top folder under the library: memes, reactions, … or "other"
    kind: str  # image | video | audio
    width: int = 0
    height: int = 0
    duration_s: float = 0.0
    tags: list[str] = field(default_factory=lambda: list[str]())
    labels: list[tuple[str, float]] = field(default_factory=lambda: list[tuple[str, float]]())
    ocr: str = ""
    faces: int = 0
    source: str = "library"
    url: str = ""
    license: str = "own"
    credit: str = ""
    thumb: str = ""  # keyframe image for video (what Vision and CLIP saw)

    @property
    def aspect(self) -> float:
        return self.width / self.height if self.width and self.height else 0.0

    def to_json(self) -> dict[str, Any]:
        return {
            "id": self.id, "path": self.path, "category": self.category, "kind": self.kind,
            "width": self.width, "height": self.height, "duration_s": round(self.duration_s, 3),
            "tags": self.tags, "labels": [[n, c] for n, c in self.labels], "ocr": self.ocr, "faces": self.faces,
            "source": self.source, "url": self.url, "license": self.license, "credit": self.credit,
        }  # fmt: skip


def kind_of(path: Path) -> str | None:
    ext = path.suffix.lower()
    if ext in IMAGE_EXT:
        return "image"
    if ext in VIDEO_EXT:
        return "video"
    if ext in AUDIO_EXT:
        return "audio"
    return None


def asset_id(path: Path) -> str:
    return "a" + hashlib.sha256(str(path).encode()).hexdigest()[:15]


def read_sidecar(path: Path) -> dict[str, Any]:
    side = path.with_name(path.name + SIDECAR)
    try:
        data = json.loads(side.read_text())
    except (OSError, json.JSONDecodeError):
        return {}
    return cast(dict[str, Any], data) if isinstance(data, dict) else {}


def write_sidecar(path: Path, meta: dict[str, Any]) -> None:
    side = path.with_name(path.name + SIDECAR)
    side.write_text(json.dumps(meta, indent=2, sort_keys=True))


def ensure_folders(library: Path) -> None:
    """The standard folders, and a note saying what goes where (first run, and before every scan)."""
    library.mkdir(parents=True, exist_ok=True)
    for name in FOLDERS:
        (library / name).mkdir(exist_ok=True)
    readme = library / "README.txt"
    if not readme.exists():
        readme.write_text(
            "Content Automator media library\n\n"
            "Drop your own media into these folders. Names matter: 'shocked cat.png' is found by "
            '"shocked cat".\n'
            "  memes/      meme images and short meme clips\n"
            "  reactions/  reaction images, GIFs and clips\n"
            "  images/     photos, screenshots, maps\n"
            "  clips/      other video clips\n"
            "  sfx/        sound effects\n"
            "  music/      music beds (a <track>.json sidecar can list moods)\n\n"
            "Media downloaded by the app keeps its source and license in a <file>.ca.json next to it.\n"
            "You are responsible for having the rights to media you put in your edits.\n"
        )


def walk(library: Path) -> Iterator[Path]:
    for p in sorted(library.rglob("*")):
        if p.is_file() and not p.name.startswith(".") and kind_of(p) and not p.name.endswith(".part"):
            if any(part.startswith(".") for part in p.relative_to(library).parts):
                continue
            yield p


def _probe(path: Path) -> tuple[int, int, float, int]:
    """(width, height, duration_s, frames) by ffprobe; zeros when it can't tell."""
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height,nb_frames,duration:"
             "format=duration", "-of", "json", str(path)],
            capture_output=True, text=True, timeout=30, check=False,
        ).stdout  # fmt: skip
        data = cast(dict[str, Any], json.loads(out or "{}"))
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
        return 0, 0, 0.0, 0
    streams = cast(list[dict[str, Any]], data.get("streams", []))
    empty: dict[str, Any] = {}
    v = next((s for s in streams if s.get("codec_type") == "video"), empty)
    dur = float(cast(dict[str, Any], data.get("format", {})).get("duration") or v.get("duration") or 0)
    frames = int(v.get("nb_frames") or 0)
    return int(v.get("width") or 0), int(v.get("height") or 0), dur, frames


def _image_size(path: Path) -> tuple[int, int]:
    try:
        from PIL import Image

        with Image.open(path) as im:
            return im.size
    except Exception:  # noqa: BLE001 (HEIC and friends: ffprobe knows them)
        w, h, _, _ = _probe(path)
        return w, h


def keyframe(path: Path, at_s: float, out: Path) -> bool:
    out.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-ss", f"{max(0.0, at_s):.3f}", "-i", str(path), "-frames:v", "1",
         "-vf", "scale='min(1280,iw)':-2", str(out)],
        capture_output=True, timeout=60, check=False,
    )  # fmt: skip
    return r.returncode == 0 and out.exists()


def still_for_analysis(path: Path, out: Path) -> bool:
    """A JPEG copy for files PIL or Vision can't read directly (HEIC is fine for Vision, not for PIL)."""
    return keyframe(path, 0, out)


_DDL = """
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS assets (
  id TEXT PRIMARY KEY, path TEXT UNIQUE NOT NULL, category TEXT, kind TEXT, width INT, height INT,
  duration_s REAL, size INT, mtime REAL, tags TEXT, labels TEXT, ocr TEXT, faces INT, emb BLOB,
  source TEXT, url TEXT, license TEXT, credit TEXT, thumb TEXT, scanned REAL
);
"""


@dataclass
class ScanResult:
    files: int
    added: int
    updated: int
    removed: int
    embedded: int
    seconds: float

    def to_json(self) -> dict[str, Any]:
        return self.__dict__.copy()


Analyzer = Callable[[list[Path]], dict[str, dict[str, Any]]]


class Library:
    def __init__(self, folder: Path, db: Path | None = None, *, root: Path | None = None) -> None:
        self.folder = folder.expanduser()
        self.root = root or data_root()
        self.db_path = db or self.root / "library.sqlite"
        self.thumbs = self.root / "library_thumbs"
        self._lock = threading.Lock()
        self._db = sqlite3.connect(self.db_path, check_same_thread=False)
        self._db.executescript(_DDL)
        self._db.execute("INSERT OR IGNORE INTO meta VALUES ('schema', ?)", (str(SCHEMA),))
        self._db.commit()
        self._emb: tuple[list[str], np.ndarray[Any, Any]] | None = None

    def close(self) -> None:
        self._db.close()

    # -------------------------------------------------------------------------------------- scanning
    def scan(
        self,
        *,
        analyze: Analyzer | None = None,
        embed: Callable[[list[Path]], np.ndarray[Any, Any]] | None = None,
        progress: Callable[[float, str], None] | None = None,
    ) -> ScanResult:
        """Bring the database up to date with the folder. `analyze` maps image paths to Vision rows (the
        ca-vision helper by default); `embed` maps them to CLIP vectors (None: no embeddings)."""
        t0 = time.perf_counter()
        ensure_folders(self.folder)
        files = list(walk(self.folder))
        seen = {str(p) for p in files}
        known = {
            str(r[0]): (int(r[1]), float(r[2]))
            for r in self._db.execute("SELECT path, size, mtime FROM assets").fetchall()
        }
        gone = [p for p in known if p not in seen]
        todo: list[Path] = []
        for p in files:
            st = p.stat()
            side = p.with_name(p.name + SIDECAR)
            mtime = max(st.st_mtime, side.stat().st_mtime if side.exists() else 0.0)
            if known.get(str(p)) != (st.st_size, mtime):
                todo.append(p)
        assets: list[tuple[Asset, int, float]] = []
        for n, p in enumerate(todo):
            assets.append(self._describe(p))
            if progress and n % 20 == 0:
                progress(0.3 * n / max(1, len(todo)), f"reading {n} of {len(todo)} new files")
        visual = [(a, Path(a.thumb or a.path)) for a, _, _ in assets if a.kind != "audio"]
        rows = (analyze or vision_rows)([p for _, p in visual]) if visual else {}
        if progress and visual:
            progress(0.7, "labels and text read")
        for a, p in visual:
            r = rows.get(str(p), {})
            a.labels = [(str(x[0]), float(x[1])) for x in cast(list[list[Any]], r.get("labels", []))]
            texts = cast(list[list[Any]], r.get("text", []))
            a.ocr = " ".join(str(t[0]) for t in texts if float(t[1]) >= 0.3)[:2000]
            a.faces = len(cast(list[Any], r.get("faces", [])))
        vecs: dict[str, bytes] = {}
        if embed is not None and visual:
            emb = embed([p for _, p in visual])
            vecs = {a.id: emb[i].astype(np.float16).tobytes() for i, (a, _) in enumerate(visual)}
        with self._lock, self._db:
            self._db.executemany("DELETE FROM assets WHERE path = ?", [(p,) for p in gone])
            for a, size, mtime in assets:
                self._db.execute(
                    "INSERT OR REPLACE INTO assets VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (a.id, a.path, a.category, a.kind, a.width, a.height, a.duration_s, size, mtime,
                     json.dumps(a.tags), json.dumps(a.labels), a.ocr, a.faces, vecs.get(a.id),
                     a.source, a.url, a.license, a.credit, a.thumb, time.time()),
                )  # fmt: skip
        self._emb = None
        added = sum(1 for a, _, _ in assets if a.path not in known)
        res = ScanResult(
            len(files), added, len(assets) - added, len(gone), len(vecs), round(time.perf_counter() - t0, 2)
        )
        log.info("library scan", extra=res.to_json())
        return res

    def embed_missing(self, embed: Callable[[list[Path]], np.ndarray[Any, Any]]) -> int:
        """CLIP vectors for files scanned before the model was installed."""
        rows = self._db.execute("SELECT id, path, thumb FROM assets WHERE emb IS NULL AND kind != 'audio'").fetchall()
        if not rows:
            return 0
        paths = [Path(str(r[2]) or str(r[1])) for r in rows]
        emb = embed(paths)
        with self._lock, self._db:
            self._db.executemany(
                "UPDATE assets SET emb = ? WHERE id = ?",
                [(emb[i].astype(np.float16).tobytes(), str(r[0])) for i, r in enumerate(rows)],
            )
        self._emb = None
        return len(rows)

    def _describe(self, p: Path) -> tuple[Asset, int, float]:
        st = p.stat()
        side = read_sidecar(p)
        side_path = p.with_name(p.name + SIDECAR)
        mtime = max(st.st_mtime, side_path.stat().st_mtime if side_path.exists() else 0.0)
        rel = p.relative_to(self.folder)
        category = rel.parts[0].lower() if len(rel.parts) > 1 and rel.parts[0].lower() in FOLDERS else "other"
        kind = kind_of(p) or "image"
        a = Asset(id=asset_id(p), path=str(p), category=category, kind=kind)
        a.tags = list(dict.fromkeys([*words(" ".join(rel.parts[:-1])), *words(p.stem),
                                     *(words(" ".join(map(str, cast(list[Any], side.get("tags", []))))))]))  # fmt: skip
        a.source = str(side.get("source") or "library")
        a.url = str(side.get("url") or "")
        a.license = str(side.get("license") or ("own" if a.source == "library" else "unknown"))
        a.credit = str(side.get("credit") or "")
        if kind == "image":
            a.width, a.height = _image_size(p)
            if p.suffix.lower() in {".heic", ".tif", ".tiff", ".bmp", ".webp"}:
                thumb = self.thumbs / f"{a.id}.jpg"
                if still_for_analysis(p, thumb):
                    a.thumb = str(thumb)
        else:
            a.width, a.height, a.duration_s, frames = _probe(p)
            if p.suffix.lower() == ".gif" and frames <= 1:
                a.kind = "image"
            if a.kind == "video":
                thumb = self.thumbs / f"{a.id}.jpg"
                if keyframe(p, a.duration_s * 0.4 if a.duration_s > 0.5 else 0.0, thumb):
                    a.thumb = str(thumb)
        return a, st.st_size, mtime

    # -------------------------------------------------------------------------------------- reading
    def _row(self, r: tuple[Any, ...]) -> Asset:
        return Asset(
            id=str(r[0]), path=str(r[1]), category=str(r[2]), kind=str(r[3]), width=int(r[4]), height=int(r[5]),
            duration_s=float(r[6]), tags=list(json.loads(r[9])),
            labels=[(str(n), float(c)) for n, c in json.loads(r[10])],
            ocr=str(r[11] or ""), faces=int(r[12] or 0), source=str(r[14]), url=str(r[15] or ""),
            license=str(r[16] or ""), credit=str(r[17] or ""), thumb=str(r[18] or ""),
        )  # fmt: skip

    def assets(self, *, kinds: Iterable[str] | None = None) -> list[Asset]:
        rows = self._db.execute("SELECT * FROM assets ORDER BY path").fetchall()
        out = [self._row(tuple(r)) for r in rows]
        if kinds is not None:
            ks = set(kinds)
            out = [a for a in out if a.kind in ks]
        return out

    def get(self, asset: str) -> Asset | None:
        """By id or path."""
        r = self._db.execute("SELECT * FROM assets WHERE id = ? OR path = ?", (asset, asset)).fetchone()
        return self._row(tuple(r)) if r else None

    def embeddings(self) -> tuple[list[str], np.ndarray[Any, Any]]:
        """(ids, n×512 float32) for every asset with a CLIP vector."""
        if self._emb is None:
            rows = self._db.execute("SELECT id, emb FROM assets WHERE emb IS NOT NULL").fetchall()
            ids = [str(r[0]) for r in rows]
            vecs: list[np.ndarray[Any, Any]] = [
                np.frombuffer(cast(bytes, r[1]), dtype=np.float16)  # pyright: ignore[reportUnknownMemberType]
                for r in rows
            ]
            mat: np.ndarray[Any, Any] = (
                np.stack(vecs).astype(np.float32)  # pyright: ignore[reportUnknownMemberType]
                if vecs
                else np.zeros((0, 512), np.float32)
            )
            self._emb = (ids, mat)
        return self._emb

    def status(self) -> dict[str, Any]:
        by: dict[str, int] = {}
        for cat, n in self._db.execute("SELECT category, COUNT(*) FROM assets GROUP BY category").fetchall():
            by[str(cat)] = int(n)
        emb = int(self._db.execute("SELECT COUNT(*) FROM assets WHERE emb IS NOT NULL").fetchone()[0])
        return {"folder": str(self.folder), "files": sum(by.values()), "by_folder": by, "embedded": emb}


def vision_rows(paths: list[Path]) -> dict[str, dict[str, Any]]:
    """Vision labels, OCR and faces per image, from the ca-vision helper in image mode. {} without it."""
    from index.stages import StageSkipped, vision_helper

    try:
        exe = vision_helper()
    except (StageSkipped, subprocess.CalledProcessError, OSError) as e:
        log.warning("no vision helper", extra={"error": str(e)})
        return {}
    proc = subprocess.run(
        [str(exe), "--images"], input="\n".join(str(p) for p in paths) + "\n",
        capture_output=True, text=True, timeout=60 + 2 * len(paths), check=False,
    )  # fmt: skip
    out: dict[str, dict[str, Any]] = {}
    for line in proc.stdout.splitlines():
        try:
            r = cast(dict[str, Any], json.loads(line))
        except json.JSONDecodeError:
            continue
        out[str(r.get("path"))] = r
    return out


def clip_embedder(root: Path | None = None) -> Callable[[list[Path]], np.ndarray[Any, Any]] | None:
    from .clip import Clip

    model = Clip.load(root)
    return model.images if model else None
