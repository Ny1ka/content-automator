# ADR 0030: Callbacks from the VOD (chat cards and instant replays)

- Status: accepted (2026-12-22). M5.4 of the external-media plan Nyika approved
  (`docs/research/external-media-plan.md` §3.1, "Callback").
- Code: `ai-clipper/media/callbacks.py`, `passes/inserts.py` (`_callback`, `_chat_start`),
  `index/stages.py` (twitch stage v2 keeps `chat_messages.jsonl`), `index/view.py` (`chat_messages`),
  `edit_ir/model.py` (`MediaInsert.crop`, `MediaInsert.background`), `compile/ffmpeg.py`,
  `compile/resolve.py`.
- Tests: `ai-clipper/tests/test_callbacks.py`.

## Context

The most relevant insert is often the stream itself: the message the streamer is answering, or the
moment they're screaming about. It belongs to the user, so it needs no licence, download or key. The
index had chat rates but not the messages, and inserts couldn't show part of a frame.

## Decision

**Chat cards.** The twitch stage (now version 2) also writes the chat export's messages to
`chat_messages.jsonl` (`t`, `user`, `text`). The file stays on this Mac like the rest of the index. A
line gets a chat card when it reads out or answers a message from the 25 s before it:

| Evidence | Confidence |
|---|---|
| says the chatter's name and words from the message | 0.9 |
| reads out most of the message (2+ of its words and 60%+ of them) | 0.75 |
| says the name, and the message is a question or the line says "chat" | 0.65 |
| says the name, nothing else | 0.55 (under the bar: the message could be anything) |
| the line also says "chat", "someone said", "who said" | +0.1 |

- **Skipped messages:** links, and messages of two characters or less, never become cards.
- **Placement:** the card is drawn by `media.generate.chat_card` at 80% of the frame's width, near the
  top of the gameplay band.
- **Timing:** it starts on the first word of the line that reads it or names the chatter.
- **The IR:** it's `contain` with `background: none`, so the footage shows around its rounded corners
  (a blurred backing would box it in).

**Instant replays.** A line whose end has a scream, gasp, laugh or cheer (the sounds stage, ADR 0022)
can replay what the reaction was to. The replay is the insert's length (the preset's mid insert length),
ending 0.3 s before the sound.

- **Confidence:** 0.6 for the sound alone. +0.15 when the line asks to look again ("what was that",
  "did you see that"). +0.1 when the picture changes inside the replay (a shot boundary).
- **What it shows:** the same source as the A-roll, `cover` in the band, with the A-roll's own crop
  (`MediaInsert.crop`), so it shows the gameplay and not the facecam.
- **When:** it starts after the reaction, never over it.

**When callbacks are used.** Only in presets whose references use that kind of media. Callbacks stand
in for the reference's media types, which the M4.3 detector already measures:
- chat cards stand in for `screenshot` or `text_card`;
- replays stand in for `clip`.

A callback adds 0.2 (chat) or 0.1 (replay) to the rule's weight, so on its line it wins over a generic
screenshot or stock clip. A callback is never essential: under the callback bar (0.6) the line gets
none, and the planner moves on (plan §3.1: "skip the insert").

**Compilers:**
- **FFmpeg:** crops before fitting (`crop=iw*w:ih*h:iw*x:ih*y`). `background: none` pads with
  transparency, not blur.
- **Resolve:** passes the crop to `layer_props`, the same Inspector crop the A-roll uses.

## Consequences

- **Re-indexing:** a VOD indexed with a chat file re-runs the twitch stage once to keep the messages,
  and the context stage then refreshes after it.
- **The new IR fields:** `crop` and `background` are optional additions to schema 1.1. 1.1 hasn't
  shipped outside this phase branch, so there's no version bump.
- **Not built:**
  - **Freeze-frames and "remember when" replays of earlier moments:** they need a link from the words
    to a past range that the transcript alone can't give reliably.
  - **Slow motion in replays.**
- **Unverified:** the ranking VOD has no chat export, so the chat-card confidences are checked only on
  synthetic chat. A real chat export is in `docs/HUMAN_TEST_PLAN.md`.
