# What Content Automator should handle

Nyika's list (2026-12-29), and where the chat UI stands on each. This is the check for the whole rework, next to
§8 of `CHAT_UI_SPEC.md`. Update it with each milestone.

**Done** works in the chat and is tested by Claude; what only a person can check is in `HUMAN_TEST_PLAN.md`.
**Partly** says what's missing. The old screens are gone (M7): everything is in the chat or in Settings.

## Starting an edit

| Use case | Status |
| --- | --- |
| Add footage, describe the edit, get a finished video | Done (M2) |
| No preset and no reference, only a description | Done (M2) |
| A preset picked, or named in the message | Done (M2) |
| Paste a reference video and copy its style | Done (M2) |
| Say which part, by time or by what happens | Done (M2) |
| Search recent streams when no footage is added | Done (M2) |
| Format, length and number of videos | Done (M2, M5) |
| Say what it understood, ask one short question if unsure | Done (M2) |

## Presets

| Use case | Status |
| --- | --- |
| Create one from YouTube links | Done (M6): in the chat, or in Settings |
| Create one from files on the computer | Done (M6) |
| Show what it learned, and let me change it | Done (M6): the style's page, or say it in the chat |
| Default, rename, duplicate, delete | Done (M6): both places |
| Offer to update a preset after repeated changes | Done (M6): asked in the chat after the third time |

## Finding clips

| Use case | Status |
| --- | --- |
| A Twitch clip link and what to do with it | Done (ADR 0049): it downloads the clip (60 seconds at most) and edits it, with a preset or just from the words |
| Whole streams | From the recording on this Mac only. A Twitch VOD link is never downloaded (Nyika, 2026-12-29) |
| The same with a recording on the computer | Done (M5) |
| "The best clips", with no description | Done (M5) |
| Each clip with a preview, its time, and why | Done (M5). In real Resolve: human test |
| Pick clips and build them all | Done (M5) |
| Say so when nothing matches | Done (M2, M5) |
| Questions about a stream, with times | Done (M5) |

## Changing an edit

| Use case | Status |
| --- | --- |
| Select a section in Resolve and change only that | Done (M3). Real Resolve: human test |
| Comments on several sections, all worked through | Done (M3), as one plan. Real Resolve: human test |
| The same on the finished video, Resolve closed | Done (M3) |
| Captions, zooms, cuts, music, sound effects, memes | Mostly (M3 to M5): of long, loose messages nobody tuned for, 86% of the changes are found, and 1 in 8 lines of a plan is wrong. A wrong line can be left out with one press (ADR 0046) |
| The essentials: "cut out …", "remove silence", trim the start or end, filler words, "only keep …" | Done (ADR 0049), in the first message or as a change. 87% right on messages nobody tuned for. "The part about …" is found by its words. With the optional Qwen3.5 9B (Macs with 24 GB, ADR 0050), 79% of all such messages come out right instead of 57% |
| See the plan, apply or discard it | Done (M3) |
| Undo, or go back to any version | Done (M3) |
| Keep edits made by hand in Resolve | Done (M3). Real Resolve: human test |
| Swap in a different moment | Done (M2) |
| Another version of the same clip ("now a square one") | Done (M3) |

## While it works

| Use case | Status |
| --- | --- |
| The current step, the time left, and Stop | Done (M2) |
| Keep working with the window closed, and notify | Done (M2, M4). Clicking the notification: human test |
| Pick up after a restart | Done (M2, and plans in M3) |
| Pause while live, continue afterward | Done (M2) |
| Say what went wrong, and try again | Done (M2) |

## With and without DaVinci Resolve

| Use case | Status |
| --- | --- |
| Everything except timeline work with Resolve closed | Done (M4) |
| Open a finished edit as a timeline | Done (M2, M4). Real Resolve: human test |
| Finish as a video if Resolve closes partway | Done (M4). Real Resolve: human test |
| Saved chats that can be reopened and continued | Done (M2, M3) |
| Never change or delete the original footage | Done: footage is only ever read |
