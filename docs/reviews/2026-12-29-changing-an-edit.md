# Review: changing an edit in the chat (phase 8, milestone 3)

Codex reviewed `phase-8/m2-chat-core..phase-8/m3-changes` once, on 2026-12-29: 15 findings. Claude fixed 12, each
with a test or a changed one, except where noted.

**Fixed**

- A stop or "undo that" during the render still made the new version current. The video is now rendered before the
  version is saved. In Resolve, a stop that comes too late goes back to the version before.
- A time past the end in seconds ("no zoom at 40 seconds" of 20), or one that can't be placed, changed the whole edit.
- A plan could be saved over a change made elsewhere while it waited, and leave that change out.
- A part that ended inside a cut reached captions from after the cut.
- Changing versions with a part picked dropped the part, so the message was about the whole edit.
- An answer to a question was used on another version than the one it was asked about.
- An open plan for one edit was carried into a plan for another.
- Revising one of two changes said together dropped the other.
- One answer was used for two questions.
- A plan could stay on "applying" if the engine stopped at the wrong moment.
- "Widescreen", "portrait", "16x9" and "9x16" were heard by the chat, but not by the editor.
- In and Out were ignored when there were also notes on the timeline.

**Not changed**

- **Chats saved by milestone 2** (their first version, and the old shape of a picked part). No installed copy ever had
  that build, so there are none.
- **Taking back a video file's access when the picker closes.** Tauri can only forbid a file for good, and the page
  could ask for it again. ADR 0043 now says what really happens.
