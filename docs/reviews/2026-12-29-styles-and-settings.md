# Review: styles by chat, and Settings (chat UI milestone 6), 2026-12-29

Codex reviewed `phase-8/m6-styles-settings` against `phase-8/m5-clips-questions`. It had 14 findings. All 14 held up
when checked against the code, and all are fixed on the same branch, each with a test.

| # | Finding | Fix |
| - | - | - |
| P1 | Undo removed a style the chat had made, even when it had been renamed or worked on since | It's only removed while it's exactly as it was made |
| P2 | Undoing "make it my usual style" lost the style picked in the chat | The chat gets it back, unless another was picked since |
| P2 | "A short with music" didn't turn music on when the style had it off | Asking for a kind turns it on, in built-in styles and in your own |
| P2 | A new "My style" ignored what was off in Settings | It starts with what Settings said |
| P2 | With an empty spot open, "show my styles" was taken as the picture to put there | Requests of their own go first |
| P2 | The list of empty spots came from before the wording's changes were made | It's read from the version that's shown |
| P2 | "Never use zooms when I laugh" turned zooms off everywhere | Nothing is changed, and it says what it didn't get |
| P2 | A chat file was lost when Twitch couldn't be reached | The chat is read first, then the failure is reported and tried again next time |
| P2 | Twitch data read before its times were lined up was still used | It's read again |
| P2 | A chat's clip that Detect clips found again was dropped by the next search | It stays the chat's |
| P2 | Building from the old Clips screen ignored Settings | It follows them |
| P2 | An offer that was passed over came back after every edit | It waits for three new corrections |
| P2 | Saying yes to one offer also settled corrections about something else | Only those behind it are settled |
| P3 | Fine-tune didn't show changes made in another window | It does, and keeps the change being made |

Found while fixing these: "my raid with some memes on it" searched the stream for "raid some memes". It looks for the
raid now. And "put music in it" is only reported as done when there's music in the edit.
