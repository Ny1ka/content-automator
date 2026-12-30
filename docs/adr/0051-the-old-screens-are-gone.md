# ADR 0051: The old screens are gone

**Status:** accepted, 2026-12-29 (phase 8, milestone 7).

## Why

The spec (`docs/CHAT_UI_SPEC.md` §8) says nothing gets deleted: each thing the old tabs did has to work in the chat or in
Settings before its screen goes. Every row was checked against the code and has a test that would fail if it broke.

## What the check found

Four things only worked on an old screen. They were added first:

1. **A saved Twitch chat** (the file TwitchDownloader makes). It's now something you add to a message, like a video. It goes
   to the job that reads the stream. With several streams nobody can tell whose chat it is, so it isn't used, and a file
   that isn't a chat is said.
2. **Who to give credit to** for pictures from online sources. The answer names up to five, and all of them are in a text
   file next to the video. A new version of the edit writes that file again.
3. **A download's progress, and stopping it.** One row (`panel/src/settings/Download.tsx`) does it in first run and in Settings.
4. **First run** was the old look. It's now the first chat: Resolve, folders, models, a style. "Skip setup" is there from
   the start.

## Decision

- The panel has three places: the chat, Settings, and first run. There are no tabs, and no routes to a tab.
- Removed: Jobs, Clips with Segments, Presets, Polish, New edit, the parts of the first design system they were made of, and
  `DropZone` and `Disclosure`, which nothing else used.
- **The engine's methods stay,** also the ones the panel no longer calls (`edit.start`, `clips.list`, `polish.request` and so
  on). The chat calls them inside the engine, and the CLI and tests use them.
- The `headless` setting is gone. Only first run wrote it, and nothing read it. An old settings file with it still loads.
- The list of every job on the Mac has no place of its own. Each chat shows its own work, and a job started from the CLI is
  followed there. If that's missed, it belongs in Settings under "This Mac".

## Consequences

- `docs/images/` has the chat's pictures, copied from the panel's own screenshot tests.
- The old screens are in git before this milestone, and their design system is in `design/archive/system-v1/`.
