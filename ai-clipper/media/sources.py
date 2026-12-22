"""Opt-in online media sources (M5.2; external-media plan §3.2). Each is off until the user turns it on.

- **Wikimedia Commons, through Wikidata** (no key). For a name ("Los Pollos Hermanos", "Lisbon"): the
  Wikidata item it names and that item's own picture, logo, flag or map. That's the right picture of the
  right thing, not a look-alike. For anything else: a Commons file search.
- **Pexels** (the user's own key): stock photos and videos for illustrative inserts.
- **Freesound** (the user's own key): sound effects.

Only licences that allow reuse in a video someone may monetise are kept: public domain, CC0, CC BY,
CC BY-SA, the Pexels licence. NC and ND are dropped. Every file keeps its source, page, licence and a
credit line, in a sidecar next to it in the library (`library.write_sidecar`).
"""

from __future__ import annotations

import html
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

from . import net
from .library import write_sidecar

GetJson = Callable[..., dict[str, Any]]
Download = Callable[..., Path]

# thumb.wikimedia.org serves Commons' resized files (imageinfo's thumburl redirects there since 2026).
WIKI_HOSTS = frozenset({"www.wikidata.org", "commons.wikimedia.org", "upload.wikimedia.org", "thumb.wikimedia.org"})
PEXELS_HOSTS = frozenset({"api.pexels.com", "images.pexels.com", "videos.pexels.com", "player.vimeo.com"})
FREESOUND_HOSTS = frozenset({"freesound.org", "cdn.freesound.org"})
# Wikidata properties that hold an item's own picture, in the order an insert wants them.
PICTURE_PROPS = (("P18", "image"), ("P154", "logo"), ("P41", "flag"), ("P242", "map"))
THUMB_W = 1280
RETRY_S = 1.5  # once, when Commons search says it's busy


@dataclass
class Remote:
    source: str  # commons | pexels | freesound
    id: str
    title: str
    url: str  # what gets downloaded
    page: str  # where a person can see it and its licence
    kind: str  # image | video | audio
    license: str
    credit: str
    width: int = 0
    height: int = 0
    duration_s: float = 0.0
    preview: str = ""  # a small picture, for ranking before download
    entity: dict[str, str] = field(default_factory=lambda: dict[str, str]())  # Wikidata id/label/role
    tags: list[str] = field(default_factory=lambda: list[str]())

    def to_json(self) -> dict[str, Any]:
        return dict(self.__dict__)


def usable_license(name: str) -> bool:
    n = name.lower().replace("-", " ")
    if re.search(r"\bnc\b|non ?commercial|\bnd\b|no ?deriv|fair use|all rights", n):
        return False
    return bool(re.search(r"cc0|public domain|^pd\b|\bpd |cc by|attribution|pexels license", n))


def _strip_html(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", s))).strip()


# ---------------------------------------------------------------------------------- Commons / Wikidata


class Commons:
    name = "commons"

    def __init__(self, get_json: GetJson = net.get_json) -> None:
        self._get = get_json
        self.fame: dict[str, int] = {}

    def _api(self, host: str, params: dict[str, str | int]) -> dict[str, Any]:
        for attempt in (0, 1):
            r = self._get(f"https://{host}/w/api.php", {**params, "format": "json"}, WIKI_HOSTS)
            err = r.get("error")
            if not isinstance(err, dict):
                return r
            code = str(cast(dict[str, Any], err).get("code", ""))
            if attempt == 0 and ("busy" in code or "ratelimit" in code or "maxlag" in code):
                time.sleep(RETRY_S)
                continue
            raise net.SourceError(f"{host}: {code or 'error'}")
        raise AssertionError("unreachable")

    def entities(self, name: str, limit: int = 3) -> list[dict[str, str]]:
        """Wikidata items whose label or alias matches `name`, best first."""
        r = self._api("www.wikidata.org", {"action": "wbsearchentities", "search": name, "language": "en",
                                           "type": "item", "limit": limit})  # fmt: skip
        out: list[dict[str, str]] = []
        for e in cast(list[dict[str, Any]], r.get("search", [])):
            match = cast(dict[str, Any], e.get("match", {}))
            out.append({
                "id": str(e.get("id")), "label": str(e.get("label", "")),
                "description": str(e.get("description", "")), "matched": str(match.get("text", "")),
            })  # fmt: skip
        return out

    def entity_files(self, ids: list[str]) -> dict[str, list[tuple[str, str]]]:
        """For each item, its Commons files from PICTURE_PROPS: [(role, 'File name.jpg'), …]. Also notes
        each item's sitelink count (how many Wikipedias cover it) in `self.fame`."""
        if not ids:
            return {}
        r = self._api(
            "www.wikidata.org", {"action": "wbgetentities", "ids": "|".join(ids), "props": "claims|sitelinks"}
        )
        out: dict[str, list[tuple[str, str]]] = {}
        for qid, ent in cast(dict[str, dict[str, Any]], r.get("entities", {})).items():
            self.fame[qid] = len(cast(dict[str, Any], ent.get("sitelinks", {})))
            claims = cast(dict[str, list[dict[str, Any]]], ent.get("claims", {}))
            files: list[tuple[str, str]] = []
            for prop, role in PICTURE_PROPS:
                for c in claims.get(prop, [])[:1]:
                    v = cast(dict[str, Any], c.get("mainsnak", {})).get("datavalue", {})
                    if isinstance(v, dict) and isinstance(cast(dict[str, Any], v).get("value"), str):
                        files.append((role, str(cast(dict[str, Any], v)["value"])))
            out[qid] = files
        return out

    def file_info(self, titles: list[str]) -> list[Remote]:
        if not titles:
            return []
        r = self._api("commons.wikimedia.org", {
            "action": "query", "titles": "|".join(f"File:{t}" for t in titles), "prop": "imageinfo",
            "iiprop": "url|size|mime|extmetadata", "iiurlwidth": THUMB_W,
        })  # fmt: skip
        return self._remotes(r)

    def search(self, query: str, limit: int = 8) -> list[Remote]:
        r = self._api("commons.wikimedia.org", {
            "action": "query", "generator": "search", "gsrsearch": f"{query} filetype:bitmap", "gsrnamespace": 6,
            "gsrlimit": limit, "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata", "iiurlwidth": THUMB_W,
        })  # fmt: skip
        return self._remotes(r)

    def _remotes(self, r: dict[str, Any]) -> list[Remote]:
        pages = cast(dict[str, dict[str, Any]], cast(dict[str, Any], r.get("query", {})).get("pages", {}))
        out: list[Remote] = []
        for page in sorted(pages.values(), key=lambda p: int(p.get("index", 0))):
            infos = cast(list[dict[str, Any]], page.get("imageinfo", []))
            if not infos:
                continue
            ii = infos[0]
            meta = cast(dict[str, dict[str, Any]], ii.get("extmetadata", {}))
            lic = str(meta.get("LicenseShortName", {}).get("value", ""))
            if not usable_license(lic) or not str(ii.get("mime", "")).startswith("image/"):
                continue
            artist = _strip_html(str(meta.get("Artist", {}).get("value", ""))) or "Unknown author"
            title = str(page.get("title", "")).removeprefix("File:")
            out.append(Remote(
                source="commons", id=title, title=title.rsplit(".", 1)[0], kind="image", license=lic,
                url=str(ii.get("thumburl") or ii.get("url")), page=str(ii.get("descriptionurl", "")),
                credit=f"{artist}, {lic}, via Wikimedia Commons",
                width=int(ii.get("thumbwidth") or ii.get("width") or 0),
                height=int(ii.get("thumbheight") or ii.get("height") or 0), preview=str(ii.get("thumburl") or ""),
            ))  # fmt: skip
        return out

    def for_name(self, name: str) -> list[Remote]:
        """The pictures of the thing `name` names, best item first, each tagged with its item."""
        ents = self.entities(name)
        files = self.entity_files([e["id"] for e in ents])
        out: list[Remote] = []
        order = [r for _, r in PICTURE_PROPS]
        for e in ents:
            got = {t: role for role, t in files.get(e["id"], [])}
            infos = self.file_info(list(got))
            infos.sort(key=lambda rem: order.index(got.get(rem.id, "image")))
            for rem in infos:
                rem.entity = {"id": e["id"], "label": e["label"], "description": e["description"],
                              "matched": e["matched"], "role": got.get(rem.id, "image"),
                              "sitelinks": str(self.fame.get(e["id"], 0))}  # fmt: skip
                rem.tags = [e["label"], got.get(rem.id, "image")]
                out.append(rem)
        return out


# ---------------------------------------------------------------------------------- Pexels


class Pexels:
    name = "pexels"

    def __init__(self, key: str, get_json: GetJson = net.get_json) -> None:
        self._key = key
        self._get = get_json

    def search(self, query: str, *, video: bool = False, limit: int = 8, orientation: str = "") -> list[Remote]:
        url = "https://api.pexels.com/videos/search" if video else "https://api.pexels.com/v1/search"
        params: dict[str, str | int] = {"query": query, "per_page": limit}
        if orientation:
            params["orientation"] = orientation
        r = self._get(url, params, PEXELS_HOSTS, {"Authorization": self._key})
        out: list[Remote] = []
        for it in cast(list[dict[str, Any]], r.get("videos" if video else "photos", [])):
            if video:
                files = [
                    f
                    for f in cast(list[dict[str, Any]], it.get("video_files", []))
                    if f.get("file_type") == "video/mp4"
                ]
                files.sort(key=lambda f: abs(int(f.get("height") or 0) - 1080))
                if not files:
                    continue
                user = str(cast(dict[str, Any], it.get("user", {})).get("name", "Pexels"))
                out.append(Remote(
                    source="pexels", id=f"v{it.get('id')}", title=query, url=str(files[0]["link"]),
                    page=str(it.get("url", "")), kind="video", license="Pexels License",
                    credit=f"Video by {user} on Pexels", width=int(files[0].get("width") or 0),
                    height=int(files[0].get("height") or 0), duration_s=float(it.get("duration") or 0),
                    preview=str(it.get("image", "")), tags=[query],
                ))  # fmt: skip
            else:
                src = cast(dict[str, str], it.get("src", {}))
                out.append(Remote(
                    source="pexels", id=f"p{it.get('id')}", title=str(it.get("alt") or query),
                    url=src.get("large2x") or src.get("original", ""), page=str(it.get("url", "")), kind="image",
                    license="Pexels License", credit=f"Photo by {it.get('photographer', 'unknown')} on Pexels",
                    width=int(it.get("width") or 0), height=int(it.get("height") or 0), preview=src.get("medium", ""),
                    tags=[query, str(it.get("alt") or "")],
                ))  # fmt: skip
        return out


# ---------------------------------------------------------------------------------- Freesound


class Freesound:
    name = "freesound"

    def __init__(self, key: str, get_json: GetJson = net.get_json) -> None:
        self._key = key
        self._get = get_json

    def search(self, query: str, *, max_s: float = 6.0, limit: int = 8) -> list[Remote]:
        r = self._get("https://freesound.org/apiv2/search/text/", {
            "query": query, "page_size": limit, "token": self._key,
            "fields": "id,name,previews,license,username,duration,url,tags",
            "filter": f'duration:[0 TO {max_s}] license:("Creative Commons 0" OR "Attribution")',
        }, FREESOUND_HOSTS)  # fmt: skip
        out: list[Remote] = []
        for it in cast(list[dict[str, Any]], r.get("results", [])):
            lic_url = str(it.get("license", ""))
            lic = "CC0" if "zero" in lic_url or "/publicdomain/" in lic_url else "CC BY" if "/by/" in lic_url else ""
            if not lic:
                continue
            prev = cast(dict[str, str], it.get("previews", {}))
            out.append(Remote(
                source="freesound", id=f"s{it.get('id')}", title=str(it.get("name", query)),
                url=prev.get("preview-hq-mp3", ""), page=str(it.get("url", "")), kind="audio", license=lic,
                credit=f"“{it.get('name')}” by {it.get('username')} (freesound.org), {lic}",
                duration_s=float(it.get("duration") or 0), tags=[query, *map(str, cast(list[Any], it.get("tags", [])))],
            ))  # fmt: skip
        return out


# ---------------------------------------------------------------------------------- fetch


def _safe(name: str) -> str:
    s = re.sub(r"[^\w\- ]+", "", name).strip()[:60]
    return s or "file"


HOSTS = {"commons": WIKI_HOSTS, "pexels": PEXELS_HOSTS, "freesound": FREESOUND_HOSTS}


def fetch(remote: Remote, library: Path, *, download: Download = net.download) -> Path:
    """Download a source's file into `<library>/downloaded/<source>/` with its sidecar; reuse it if it's
    already there."""
    ext = {"image": ".jpg", "video": ".mp4", "audio": ".mp3"}[remote.kind]
    m = re.search(r"\.(jpe?g|png|webp|gif|mp4|mov|mp3|wav|ogg)(?:$|\?)", remote.url.lower())
    if m:
        ext = "." + m.group(1).replace("jpeg", "jpg")
    dest = library / "downloaded" / remote.source / f"{_safe(remote.title)} [{_safe(remote.id)[:24]}]{ext}"
    if not dest.exists():
        download(remote.url, dest, HOSTS[remote.source])
    write_sidecar(dest, {
        "source": remote.source, "url": remote.page or remote.url, "license": remote.license,
        "credit": remote.credit, "tags": [t for t in remote.tags if t],
        **({"entity": remote.entity} if remote.entity else {}),
    })  # fmt: skip
    return dest
