# ADR 0028: Online media sources and pasted links

- Status: accepted (2026-12-22). Nyika approved Wikidata/Commons lookups and yt-dlp on 2026-12-22.
- Code: `ai-clipper/media/sources.py`, `media/net.py`, `media/keys.py`, `media/links.py`, `common/https.py`,
  `styles/learn.py` (link references), `engine/media_api.py`.

## Decision

**Sources are opt-in, one toggle each** (Settings › Media sources; all off by default):

| Source | Key | Used for | Licences kept |
|---|---|---|---|
| Wikidata → Commons | none | a named thing's own picture: P18 image, P154 logo, P41 flag, P242 map; else a Commons file search | public domain, CC0, CC BY, CC BY-SA |
| Pexels | the user's own | illustrative photos and video | Pexels License |
| Freesound | the user's own | sound effects up to 6 s | CC0, CC BY |

NC, ND and unknown licences are dropped. Each downloaded file goes to `<library>/downloaded/<source>/`
with a sidecar: page, licence and a credit line (`Artist, CC BY-SA 4.0, via Wikimedia Commons`).

**Only the source's own hosts.** Each source has a host allow-list. Downloads check the URL and the
URL after redirects, so a file named in an API answer can't send the app anywhere else (spec §7.6).
Answers that are errors, such as Commons' "search too busy", raise after one retry and are never read
as "nothing found". Pass 6 treats a source error as no candidates, which falls back safely (§3.6).

**Keys:** in the macOS Keychain (service `content-automator.media`), written through `security -i`'s
stdin and never on a command line. They're checked for shape before saving.

**Pasted links (yt-dlp 2026.12.12, 3 MB, pure Python):**
- **What a link can be:** one video per link, never a playlist or channel; at most 20 minutes and
  500 MB. A link straight to a picture or video file is downloaded as is.
- **Learn Style references:** downloaded at 720p at most to `references/downloads/` and measured like
  files. They're never used as media. Settings › Storage lists and clears them.
- **Media for an insert** (`media.addLink`; Polish uses it in Phase 6): downloaded at 1080p at most into
  the library. The sidecar marks the licence as unknown, and the user is responsible for the rights.

**HTTPS verifies against certifi's CA bundle** (`common/https.py`). The python.org Python here has no
system CA certificates until "Install Certificates" is run, so every plain `urllib` HTTPS call failed.
That included the MobileCLIP download and Twitch sign-in, which had only ever been tested against
recorded answers.

## Consequences

- Commons rate-limits bursts (HTTP 429 after a few searches a minute). Pass 6 caches lookups per name
  and makes at most a few per build.
- Fictional or trademarked things ("Los Pollos Hermanos") usually have no free picture on Wikidata. They
  become slots, by design.
