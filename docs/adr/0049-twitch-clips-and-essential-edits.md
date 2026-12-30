# ADR 0049: Twitch clips, not streams, and the edits people ask for most

**Status:** accepted, 2026-12-29 (phase 8). Which optional model to offer is open: see "The models".

## Why

Other people will download this. They already have their recordings, so fetching a whole stream from Twitch makes no
sense, but a clip is short and often only on Twitch. Most of them will use a style and say little: "remove the silence",
"cut out the part where…". Those few edits have to be right.

## Decision

1. **A Twitch clip link is footage.** The clip is downloaded (`media/links.py: download_clip`) and edited as the words say,
   with a style or without. Up to five links at once. Anything longer than a clip is refused before it's downloaded.
   Clips are kept in the data folder and never fetched twice.
2. **Whole streams are never downloaded.** Finding clips works on footage on this Mac: files that were added, and the
   recordings folder ("last night's stream"). A link to a stream is answered with what to do instead.
3. **A short video is used whole** (up to 90 seconds, unless the words say what to look for). There is nothing to pick.
4. **Essential edits have a reader of their own** (`polish/essentials.py`), with rules only: cutting or keeping a part,
   trimming the start or end, silence, filler words, swearing, a word that's said, and captions, zooms, sounds or music on
   or off. It runs in the first message and in changes. Anything with a time in it, or about a caption, zoom or sound that's
   there, is left to the readers from ADR 0043 to 0046.
5. **Placing a part goes by what was said** (`polish/places.py`): first the words themselves, then, for what a part is
   *about*, a language model if a good enough one is installed. When it isn't found, the chat says so and nothing is cut.
   A cut that would leave almost nothing is refused.
   Quoted words have to be said: "game over" is never "game".
6. **The model answers yes or no for every line** of the transcript (`polish/find.py`, prompt `find_lines_v3`). It can't
   name a time that doesn't exist. Asked for a range of lines instead, every model did worse (4B 68 to 72%, 9B 76 to 80%).
7. **Only models that beat the rules may do this** (`FINDS_LINES` in `ai/tasks.py`).
8. **On an edit that's open, cuts are a plan first,** one line for each thing that was asked. In a new edit they're made
   right away, and the answer says which. "Don't cut that part" takes its cut out of the open plan.

## The models

120 practice messages, and 120 held-out ones written by Codex that were never read or tuned on. *Right*: everything that was
asked for and nothing else. *Wrong*: something nobody asked for. `eval/essential_eval.py` measures it.

| Reader | Practice | Held-out | Held-out, wrong | A question | Memory | Download |
| --- | --- | --- | --- | --- | --- | --- |
| Before this | 17% | 21% | 70 | | | |
| **Rules only** | 68% | 57% | 12 | none | none | none |
| Rules and Qwen3.5 4B | 86% | 74% | 18 | 2.2 s | 3.2 GB | 3.1 GB |
| Rules and Qwen3.5 9B | 93% | 81% | 13 | 4.1 s | 5.8 GB | 6.0 GB |
| Rules and Qwen3.5 2B (what Settings offers) | 63% | not run | 34 in practice | 1.1 s | 1.7 GB | 1.6 GB |
| Rules and Apple's model | 55 to 68% | not run | 31 to 45 in practice | 0.4 to 1.1 s | in macOS | none |

- **Half of the held-out messages need no model:** silence, the first or last seconds, filler words, quoted words, captions,
  shape and length. The rules get 52 of those 60 right (87%), and 5 wrong.
- **The other half are about a topic** ("the part where I talk about food"). Held-out: rules 17 of 60, 4B 37, 9B 45.
- **Things that are never said** (36 questions, every line should be a no): the 4B
  found something in 7 and the 9B in 10, mostly a line or two on something close. The 2B found something in 33.
- The 2B and Apple's model do worse than no model, so neither is used for this.

## Consequences

- An end trim stops at the next word. That cost two held-out messages (59% to 57%), whose expected times were a little later.
- Nothing has to be downloaded, and nobody waits for a model, for the edits that are asked for most.
- Until a better model than the 2B is offered in Settings, "the part about…" is found by its words, or not at all.
- `twitch.stream` is gone. `twitch.clip`, `twitch.haveClip` and `polish.essentials` are new.
- Twitch clips have uneven frame rates. The trim pass now ends a clip on its last frame, whatever rounding says.
