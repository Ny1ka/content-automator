# ADR 0048: Styles by chat, and Settings as pages

**Status:** accepted, 2026-12-29 (phase 8, milestone 6).

## Decision

1. **A lasting change is one sentence.** "From now on, bigger captions" or "never use zooms" is read by rules
   (`chat/style_words.py`), with no model. It happens at once and has an Undo, unlike a change to an edit, which shows a
   plan first: a style is small, and nothing is built from it until the next edit.
2. **Undo puts back exactly what was there** (`presets.values`, `presets.putBack`), including where each value came from.
   If any of it has been changed since, it touches nothing and says so. A style the chat made is only removed by Undo
   while it's exactly as it was made: a new name, value or video keeps it.
3. **What edits include** (captions, zooms, sounds, pictures, music) is a setting: `auto`, `on` or `off`. It only applies
   to edits made with a built-in style. A style of your own has its own switches, so the same row in Settings changes
   that style when it's the usual one. Words in the message win over both:
   "with music" turns music on in any style, and words about what to look for ("where the music stops") don't count.
4. **Built-in styles never change.** Asking for a lasting change without a style of your own makes one ("My style") and
   makes it the usual one. A plain on or off goes to the setting instead. The new style starts with what Settings said,
   because it no longer follows Settings.
5. **Deleting asks first. Everything else about a style doesn't.** A deleted style is in the Styles folder's trash.
6. **The editor may ask something nobody has to answer:** what to put in an empty spot, or whether a change made three
   times belongs in the style. The next message can be about anything else. An offer nobody answered comes back after
   three more corrections, and a yes only settles the corrections behind it.
7. **Settings are pages** with nine rows on the first one. A style has a page of its own, which the prototype had no
   design for (`design/proposals/StylePage.md`).
8. **`settings.event`** tells every window that a setting or a style changed. It carries nothing: a window reads again.

## Consequences

- The Presets screen has nothing left that the chat and Settings can't do. It goes in milestone 7.
- How well style wording is read is measured by `eval/style_eval.py`: 60 of 60 practice cases, and 47 of 60 held-out
  ones (33 of 42 changes found, 4 wrong). The four wrong ones can be undone with one button.
- "Always zoom in when I laugh" isn't something a style can hold yet. The chat says what it didn't get, and changes
  nothing: half of it ("always zoom in") would be wrong.
