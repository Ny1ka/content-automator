# External media in edits: the spec's plan, where it falls short, and a proposed update

Status: **approved** (Nyika, 2026-12-21 and 2026-12-22): all of (a)–(e), MobileCLIP, Wikidata/Commons
and yt-dlp. Proposed 2026-12-21. Nothing here is built until Nyika approves it. The
items that need approval are marked **[ask]**: a new model, a new network source, a dependency.

## 1. What the spec plans now

| Step | Spec | Status |
|---|---|---|
| Learn what a creator inserts | §7.3 step 3: find inserts in references, label them (meme, reaction GIF, movie clip, screenshot, photo of a place, text card), and count trigger→media rules | Done in M4.3 (ADR 0024). Code labels by default; the local VLM labels them when AI is on |
| Decide where inserts go | §7.5 pass 6: code pre-filters candidate lines with the style's trigger rules; the model picks which get an insert and writes a search query for each | Phase 5 (M5.3) |
| Find the media | §7.6: the user's local library first (visual and audio embeddings plus filename tags, searched locally). Online sources are opt-in per source, each with a license field: Wikimedia Commons, Pexels/Pixabay-class stock, Freesound, GIF APIs if their terms allow | Phase 5 (M5.1, M5.2) |
| Pick one | §7.6: the model's query → search → rank by embedding similarity to the query and to the moment's keyframe; use the top result and keep the next five as alternates (Polish can swap them) | Phase 5 |
| Rights | §7.6: store the source URL and license; warn that the user is responsible; never rip copyrighted video; never fetch a URL that came from page content | Phase 5 |
| Fix it | §7.8 polish: `replace_media(item, query or asset)` | Phase 6 |

## 2. Where it falls short

1. **Every insert is treated the same, but they aren't.** The cost of a wrong pick varies a lot:
   - **Referential** inserts show the very thing being talked about: "Los Polos Hermanos", a streamer's
     face, the country that just came up in GeoGuessr, a tweet. A different picture is a wrong edit, not
     just a weaker one. The spec's stock search finds look-alikes, which here are worse than nothing.
   - **Illustrative** inserts are generic: "3 hours later", a photo of a beach, a shocked cat. Any good
     match works, and stock or a generated card is fine.
   - **Callbacks** replay something from the stream itself: the moment the streamer is reacting to, a
     chat message, the game screen frozen. The spec has no source for these, even though they're often
     the most relevant insert and the user owns them.
2. **There's no "I don't know" outcome.** With top-1 always used, a referential insert with no good
   match still gets a wrong picture. A professional editor would leave a slot and find the real thing.
3. **Ranking against the keyframe is backwards.** An insert is chosen to differ from the frame it
   covers. The rank should compare the query with the candidate (text to image), the candidate with the
   media kind the style wants, and the candidate with the slot (aspect, resolution, length).
4. **Text-to-image search needs a model the spec defers.** "Semantic search is fully local" needs a
   CLIP-class text–image model. ADR 0021 lists it as deferred pending your OK. Without it, the library is
   searched by filenames, Vision labels and OCR text only.
5. **Sources have moved.**
   - The Tenor API shut down on June 30, 2026.
   - GIPHY needs an approved production key and "Powered by GIPHY" attribution, and I couldn't confirm
     its terms allow GIFs inside rendered videos. Individual GIFs also carry their creators' rights.
   - Reaction GIFs and movie clips, the most common meme media, have no source that is safe by default.
6. **A new user's library is empty.** Phase 5 says nothing about how a library gets started.
7. **No credits are produced.** CC-BY media (most of Commons) requires attribution, and nothing writes
   it.

## 3. Proposed plan

### 3.1 Every insert gets a role, and the role picks the source

Pass 6 gives each chosen line a role, from the style's rules and the line itself:

| Role | Example | Sources, in order | If nothing is good enough |
|---|---|---|---|
| **Referential** | "Los Polos", "Australia", a named streamer | 1. the user's library (exact tag or name match) 2. the stream itself (OCR: the name on screen) 3. Wikidata → Commons, looked up by the linked entity, opt-in **[ask]** | A **slot** (§3.6): the edit plays on without it, a self-made card if the style uses cards, and a marker to fill it. Never a look-alike |
| **Illustrative** | "3 hours later", "it's raining", "a beach" | 1. a generated card (text card, caption-on-image) 2. the user's library (semantic search) 3. Pexels/Pixabay photos and video, opt-in | Drop it (§3.6). The alternates stay in Polish |
| **Reaction** | a shocked face, a "bruh" | 1. the user's library (their own reaction folder) 2. generated (an emoji or sticker graphic) | Drop it, or a generated sticker if the style uses them (§3.6). No GIF API by default |
| **Callback** | "remember when…", the moment being reacted to | the VOD itself: a replay of an earlier range, a freeze-frame, a cropped screen region, a chat-message card (Twitch chat, already indexed) | Skip the insert |

Every chosen insert carries `role`, `confidence`, `source`, `license` and `credit` in the IR (a minor IR
bump: new optional fields on `MediaInsert`).

### 3.2 How media gets onto the Mac

- **The library is folders the user owns.** `Media/{memes,reactions,images,clips,sfx,music}` is
  indexed like a VOD: Vision labels, OCR, faces, feature prints, filenames, the user's own tags. It
  refreshes when the folder changes.
- **Starter pack.** Rights-clean and generated locally, installed on first run:
  - text-card and caption-on-image templates that use the preset's fonts
  - chat-card and emoji-sticker generators
  - a few CC0 effects and music beds
- **Add while editing.** In Polish, a slot (or any insert) takes a dropped file, a pasted link the user
  supplies, or a choice among the alternates. Pasted links are fetched only because the user typed them
  (spec rule), and fetched media goes into the library with its source and license.
- **Online sources stay opt-in, one toggle each.** Commons/Wikidata is first in line: it's free, has
  license metadata, and is strong for places and public figures. Pexels/Pixabay come next, with the
  user's own keys in the Keychain. GIF APIs stay off until their terms allow use in videos.
- **Never collect media from references.** References are measured for style only (ADR 0021).

### 3.3 Picking among candidates

Each candidate is scored on four things:
- **Query match:** text to image, which needs MobileCLIP-class embeddings **[ask: new model]**. MobileCLIP
  S0 is about 43 MB for vision alone (ONNX community export); S2 is about 136 MB. Apple publishes Core ML
  MobileCLIP; v2 needs converting.
- **Entity match:** the right Wikidata item, the name in OCR, the file name.
- **Fit to the style:** the media kind its rules want, and the placement's aspect.
- **Quality:** resolution, and duration for clips.

The **top one is used only above a confidence bar for its role**. Below it, §3.6 decides. The next five are
kept as alternates.

### 3.4 Rights and credits

- Every asset carries a license and a credit line.
- Each deliverable gets a `credits.txt` and a description snippet listing every attributed asset (CC-BY,
  stock credits).
- The Resolve timeline gets a marker on each insert with its source.
- The rights warning stays. Ripping copyrighted video stays out.

### 3.5 How much this matters to an edit

Inserts follow the style's rate (M4.3 measures it), not "as many as possible", and the style check
(M4.5) holds the rate to the references. What decides an insert's importance:
- **Its role:** referential and callback inserts are the high-value ones.
- **Its trigger:** `says_what_it_shows` is the strongest of the measured triggers.
- **Its confidence.**

When the budget is tight, low-confidence illustrative inserts go first.

### 3.6 When the tool isn't sure: the safe fallback (Nyika asked, 2026-12-21)

An insert is an overlay. The A-roll under it (picture and sound) is cut first and doesn't depend on it,
so leaving an insert out never leaves a hole: the speaker just stays on screen. That makes "do nothing"
the safe default. The tool never:
- puts black, a grey placeholder, or "MEDIA HERE" into anything that renders;
- uses a look-alike it isn't sure of;
- shifts cuts, zooms or captions to make room for media it doesn't have.

What it does instead depends on how much the insert matters (§3.5):

| | Confident | Not confident |
|---|---|---|
| **Not essential** (a reaction meme, an illustrative shot: style and feel) | Insert it | **Drop it.** The A-roll plays. Its whoosh goes too. If dropping leaves the edit well under the style's insert rate, the planner may use a *self-made* substitute that the references also use (a punch zoom on the reaction, a text card for "3 hours later"). Never one the style doesn't use. The alternates wait in Polish |
| **Essential** (the line only works with the picture: "this is the guy", "look at this map") | Insert it | **An open slot.** The render shows the A-roll, or a self-made text card naming the thing if the style uses text cards. In Resolve, the slot is a marker plus a *disabled* placeholder item on V3 (it never renders) with the query and the line. The deliverable says "1 slot to fill", and Polish fills it with a drop, a link or an alternate |

- **What counts as essential:** the role is referential or callback, *and* the line points at it ("this",
  "look", "here's", "that's him") or its trigger is `says_what_it_shows`. Everything else is style.
- **The style check (M4.5):** dropped inserts lower the measured insert rate. Open slots count as planned,
  so a short with one slot to fill doesn't fail the check, but the check says the slot is there. If
  dropping pushes the rate out of tolerance, the retry tries the next-best lines first, then the self-made
  substitutes, and stops there. It never lowers the confidence bar to hit a number.


## 4. What changes in the plan

- **Phase 5:**
  - M5.1 library + starter pack + Vision/OCR search
  - M5.2 opt-in sources: Commons/Wikidata first, then stock, each with license and credit
  - M5.3 pass 6 with roles, confidence, slots and alternates
  - new M5.4: callbacks and chat cards from the VOD
- **Phase 6:** Polish gets "fill this slot" (drop a file, paste a link, pick an alternate).
- **Nyika, 2026-12-21:** likes the revamp (roles, slots, the safe fallback in §3.6).
- **Nyika, 2026-12-22:** approved MobileCLIP (b), Wikidata/Commons lookups (c) and yt-dlp for links.
- **Decisions for you at CHECKPOINT 4:**
  - **(a)** the role-based plan above
  - **(b)** the MobileCLIP text–image model (about 43–136 MB, on-device)
  - **(c)** Wikidata/Commons lookups as the first opt-in source
  - **(d)** the fallback in §3.6: drop non-essential inserts, open slots (never rendered) for essential ones
  - **(e)** GIF APIs stay off

Sources checked on 2026-12-21:
- Tenor API shutdown: [9to5Google](https://9to5google.com/2026/06/30/google-tenor-api-gif-updates/),
  [Shacknews](https://www.shacknews.com/article/149852/google-tenor-api-service-discontinued-twitter-discord-whatsapp-bluesky)
- GIPHY API: [docs](https://developers.giphy.com/docs/api), [best practices](https://developers.giphy.com/docs/api/best-practices/)
- MobileCLIP: [Apple Core ML MobileCLIP](https://huggingface.co/apple/coreml-mobileclip),
  [MobileCLIP2 ONNX sizes](https://huggingface.co/plhery/mobileclip2-onnx), [paper](https://arxiv.org/html/2508.20691v1)
