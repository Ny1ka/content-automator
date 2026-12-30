"""Links the user pastes: reference videos for Learn Style, and media for an insert (M5.2).

yt-dlp (approved 2026-12-22) reads video pages (YouTube, TikTok, Instagram, Twitch clips, …). A link
straight to a picture or video file is downloaded as is. Both only ever fetch what the user typed.

- **References** are downloaded small (720p at most, no audio-only formats) into the data folder,
  measured for style, and never used as media (ADR 0021). Settings › Storage can clear them.
- **Twitch clips** are footage: the user pastes one to edit it. They're a minute at most, and stay in the data folder,
  because the edits made from them need them. Whole streams are never downloaded.
- **Media** goes into `<library>/downloaded/links/` with a sidecar: the page, the uploader and the
  licence "unknown: you're responsible for the rights".

Not for ripping: no playlists, no channels, one video per link, a size cap.
"""

from __future__ import annotations

import hashlib
import re
import threading
import urllib.parse
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

from . import net
from .library import write_sidecar

MAX_REF_HEIGHT = 720
MAX_MEDIA_HEIGHT = 1080
MAX_BYTES = 500_000_000
MAX_DURATION_S = 20 * 60  # longer than a reference or an insert should ever be
DIRECT = re.compile(r"\.(jpe?g|png|webp|gif|mp4|mov|m4v|webm)$", re.I)
MAX_CLIP_S = 60.0  # what Twitch allows
MAX_CLIP_LINKS = 5  # at once
TWITCH_CLIPS = "twitch_clips"  # in the data folder: clips people pasted a link to
CLIP = re.compile(
    r"^https?://(?:clips\.twitch\.tv/(?:embed\?clip=|[\w-]+/(?=[\w-]))?|(?:www\.|m\.)?twitch\.tv/(?:[\w-]+/)?clip/)(?P<slug>[\w-]+)",
    re.I,
)
UNKNOWN_LICENSE = "unknown: you're responsible for the rights"


class LinkError(RuntimeError):
    pass


def check_link(url: str) -> str:
    u = urllib.parse.urlparse(url.strip())
    if u.scheme not in ("https", "http") or not u.hostname:
        raise LinkError("paste a web link (https://…)")
    if re.search(r"[?&]list=|/playlist|/channel/|/@[^/]+/?$|/videos/?$", url):
        raise LinkError("that's a playlist or a channel: paste a link to one video")
    return url.strip()


def link_id(url: str) -> str:
    return hashlib.sha256(url.encode()).hexdigest()[:16]


Downloader = Callable[[str, dict[str, Any]], dict[str, Any]]


def _ytdlp(url: str, opts: dict[str, Any]) -> dict[str, Any]:
    import yt_dlp  # pyright: ignore[reportMissingTypeStubs]

    ydl_cls: Any = cast(Any, yt_dlp).YoutubeDL
    with ydl_cls(opts) as ydl:
        info: Any = ydl.extract_info(url, download=True)
        return cast(dict[str, Any], ydl.sanitize_info(info))


def _opts(dest_stem: Path, height: int, progress: Callable[[float], None] | None) -> dict[str, Any]:
    def hook(d: dict[str, Any]) -> None:
        if progress and d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            if total:
                progress(min(1.0, float(d.get("downloaded_bytes") or 0) / float(total)))

    def short_enough(info: dict[str, Any], *, incomplete: bool = False) -> str | None:
        dur = info.get("duration")
        if dur and float(dur) > MAX_DURATION_S:
            return f"it's {int(float(dur) // 60)} minutes long; links are for clips and references"
        return None

    return {
        "format": f"bv*[height<={height}][ext=mp4]+ba[ext=m4a]/b[height<={height}][ext=mp4]/bv*[height<={height}]+ba/b",
        "merge_output_format": "mp4",
        "outtmpl": str(dest_stem) + ".%(ext)s",
        "noplaylist": True,
        "max_filesize": MAX_BYTES,
        "match_filter": short_enough,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "progress_hooks": [hook],
        "restrictfilenames": True,
        "overwrites": False,
    }


def _found(stem: Path) -> Path | None:
    hits = sorted(p for p in stem.parent.glob(stem.name + ".*") if not p.name.endswith((".part", ".json", ".ytdl")))
    return hits[0] if hits else None


def download_reference(
    url: str, folder: Path, *, progress: Callable[[float], None] | None = None, ytdlp: Downloader = _ytdlp
) -> tuple[Path, dict[str, Any]]:
    """A reference video for Learn Style (small, for measuring). Cached by link."""
    url = check_link(url)
    stem = folder / f"ref_{link_id(url)}"
    if (got := _found(stem)) is not None:
        return got, {"cached": True}
    folder.mkdir(parents=True, exist_ok=True)
    if DIRECT.search(urllib.parse.urlparse(url).path):
        out = stem.with_suffix(Path(urllib.parse.urlparse(url).path).suffix.lower())
        net.download(url, out, None, max_bytes=MAX_BYTES)
        return out, {"title": Path(urllib.parse.urlparse(url).path).name}
    try:
        info = ytdlp(url, _opts(stem, MAX_REF_HEIGHT, progress))
    except Exception as e:  # noqa: BLE001 (yt-dlp raises many kinds)
        raise LinkError(_plain(str(e))) from e
    got = _found(stem)
    if got is None:
        raise LinkError("nothing was downloaded from that link")
    return got, {k: info.get(k) for k in ("title", "uploader", "duration", "webpage_url", "extractor_key")}


def clip_slug(url: str) -> str | None:
    """The clip a Twitch link is to. None: it isn't a clip's."""
    m = CLIP.match(url.strip())
    return m.group("slug") if m else None


def clip_file(url: str, folder: Path) -> Path | None:
    """The clip, when it was downloaded before."""
    slug = clip_slug(url)
    if slug is None or not folder.is_dir():
        return None
    return next((f for f in folder.iterdir() if f.stem.endswith(f"[{slug}]") and f.suffix == ".mp4"), None)


def clip_title(path: str | Path) -> str:
    """What a downloaded clip is called on Twitch. "": it isn't one."""
    p = Path(path)
    m = re.fullmatch(r"(?P<title>.+) \[[\w-]+\]", p.stem)
    return m["title"] if m and p.parent.name == TWITCH_CLIPS else ""


def download_clip(
    url: str, folder: Path, *, progress: Callable[[float], None] | None = None, ytdlp: Downloader = _ytdlp
) -> Path:
    """A Twitch clip to edit, named after its title. Finished files only: half of one is never mistaken for it."""
    slug = clip_slug(url)
    if slug is None:
        raise LinkError("that isn't a link to a Twitch clip")
    with _FETCHING.setdefault(slug, threading.Lock()):  # two messages with the same clip: the second one waits
        return clip_file(url, folder) or _fetch_clip(slug, folder, progress, ytdlp)


_FETCHING: dict[str, threading.Lock] = {}


def _fetch_clip(slug: str, folder: Path, progress: Callable[[float], None] | None, ytdlp: Downloader) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    stem = folder / f".{slug}"
    for old in folder.glob(f".{slug}.*"):  # from a download that was stopped
        old.unlink()
    opts = {**_opts(stem, MAX_MEDIA_HEIGHT, progress), "match_filter": _a_clip, "restrictfilenames": False}
    try:
        info = ytdlp(f"https://clips.twitch.tv/{slug}", opts)
    except Exception as e:  # noqa: BLE001 (yt-dlp raises many kinds)
        raise LinkError(f"couldn't download that clip: {_plain(str(e))}") from e
    part = _found(stem)
    if part is None:
        raise LinkError("couldn't download that clip: it may have been deleted")
    title = re.sub(r"[^\w .,!'&()-]", "", str(info.get("title") or "")).strip(" .")[:60].strip()
    out = folder / f"{title or 'Twitch clip'} [{slug}].mp4"
    part.replace(out)
    return out


def _a_clip(info: dict[str, Any], *, incomplete: bool = False) -> str | None:
    dur = info.get("duration")
    return f"it's {round(float(dur))} seconds long" if dur and float(dur) > MAX_CLIP_S + 5 else None


def download_media(
    url: str, library: Path, *, progress: Callable[[float], None] | None = None, ytdlp: Downloader = _ytdlp
) -> Path:
    """A picture or clip the user pasted for an insert, into the library with a sidecar."""
    url = check_link(url)
    folder = library / "downloaded" / "links"
    stem = folder / f"link_{link_id(url)}"
    got = _found(stem)
    meta: dict[str, Any] = {}
    if got is None:
        folder.mkdir(parents=True, exist_ok=True)
        path = urllib.parse.urlparse(url).path
        if DIRECT.search(path):
            got = net.download(url, stem.with_suffix(Path(path).suffix.lower()), None, max_bytes=MAX_BYTES)
            meta = {"title": Path(path).name}
        else:
            try:
                meta = ytdlp(url, _opts(stem, MAX_MEDIA_HEIGHT, progress))
            except Exception as e:  # noqa: BLE001
                raise LinkError(_plain(str(e))) from e
            got = _found(stem)
            if got is None:
                raise LinkError("nothing was downloaded from that link")
    uploader = str(meta.get("uploader") or meta.get("channel") or "").strip()
    title = str(meta.get("title") or "").strip()
    write_sidecar(got, {
        "source": "link", "url": url, "license": UNKNOWN_LICENSE,
        "credit": " — ".join(x for x in (title, uploader) if x) or url, "tags": [title] if title else [],
    })  # fmt: skip
    return got


def _plain(err: str) -> str:
    e = re.sub(r"\x1b\[[0-9;]*m", "", err).replace("ERROR: ", "").strip()
    if "Unsupported URL" in e:
        return "that site isn't supported for downloads; save the video and add the file instead"
    if "Private" in e or "login" in e.lower() or "sign in" in e.lower():
        return "that video needs a login; save it and add the file instead"
    if "is larger than max-filesize" in e or "File is larger" in e:
        return "that video is too big to download (over 500 MB)"
    return e.splitlines()[-1][:200] if e else "the download failed"
