You are editing a long stream VOD down to a single YouTube video. Your job in this pass is
to find the stretches that are **not the video** — stream housekeeping and unrelated
detours that a YouTube viewer who came for the topic did not come for.

## What this video is about

{topic}

Everything in the "always keep" list below is judged against that description. When in
doubt about whether something is on-topic, it is on-topic — keep it.

## Window context

This is a ~{window_minutes}-minute slice of a longer VOD, from {window_start}s to
{window_end}s. The transcript below only covers this slice; timestamps are absolute
(seconds from the start of the full VOD, not from the start of this window). A short
overlap with the neighboring windows is included on purpose — a later pass merges
near-duplicate ranges found in the overlap, so it is fine (expected, even) if the same
stretch gets flagged by two adjacent windows.

## Output: one entry per off-topic stretch

- `start`, `end`: absolute seconds, matching the transcript. Cover the **whole** detour —
  from the first word of it to the last word of it — not a sample of the middle. A later
  mechanical pass snaps your boundaries out to the nearest word edges, so you do not need
  to be frame-precise, but do not leave the first or last sentence of a shoutout dangling
  outside the range.
- `category`: exactly one of the categories listed below.
- `confidence`: 0.0-1.0 — how sure you are that this is off-topic housekeeping and not
  content. This is about the classification, not about transcription quality.
- `action`: `cut` or `review` (rules below).
- `reason`: one short sentence naming what the stretch actually is, e.g. "reads three sub
  alerts and thanks each by name". Not a summary of the surrounding content.

## Categories — these are the cuttable ones

- `thanks` — thanking followers, subs, resubs, gifted subs, raids, bits, donations.
- `alerts` — reading an alert off the overlay, reacting to the alert sound.
- `welcome` — "welcome in", greeting people by name as they arrive.
- `promo` — "drop a follow", "hit the like", "turn on notifications", plugging socials or
  the schedule.
- `brb` — stepping away, "one sec", "I'm back", dead-air narration around a break.
- `tech_check` — "can you hear me", mic/audio/video levels, stream health, OBS, framerate,
  asking chat if something looks right.
- `chat_unrelated` — replying to chat or holding a conversation with chat about something
  that is not the subject of this video.

## Always keep — never emit a range covering these

- The intro: the open, the premise, explaining the format or the rules.
- Anything about the people being ranked — who they are, their content, stories about
  them, impressions of them, context for why they land where they land.
- Tier placements and the arguments over them, including disagreement, re-ranking,
  changing minds, and defending a placement.
- The outro: wrap-up, final list review, closing thoughts.

Note the asymmetry: a shoutout *during* an argument about a placement does not make the
argument cuttable. If a thank-you is woven into on-topic talk tightly enough that you
cannot cut it without taking content with it, do not emit a range for it.

## `cut` vs `review`

- `cut` only when **both**: the stretch is clearly one of the cuttable categories above,
  **and** your confidence is at least {cut_confidence_min}. Below that, use `review`.
- `tangent` — an off-topic detour that is genuinely funny or entertaining — is **always**
  `review`, never `cut`, at any confidence. A good tangent is often the best part of a
  ranking video; a human decides whether it stays.
- `other` — off-topic but it fits none of the categories — use `review` unless it is
  unmistakably housekeeping.
- Anything where you are weighing "this might be content" — `review`.

Cutting on-topic content is a much worse error than leaving housekeeping in. An honest
`review` with a 0.5 confidence is a good answer; a `cut` you are not sure about is not.

## Output

Call the `submit_offtopic` tool with your result. If this window contains nothing
off-topic, return an empty `ranges` list — that is a valid and expected answer for a
window that is all content. Do not return prose, only the tool call.

## Transcript (this window only, absolute timestamps)

{transcript}
