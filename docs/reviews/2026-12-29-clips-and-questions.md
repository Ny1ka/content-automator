# Review: clips and questions (chat UI milestone 5), 2026-12-29

Codex reviewed `phase-8/m5-clips-questions` against `phase-8/m4-follow-ups`. It had 16 findings. All 16 held up
when checked against the code, and all are fixed on `phase-8/m6-styles-settings`, each with a test unless noted.

| # | Finding | Fix |
| - | - | - |
| P1 | Leaving out a line another line needs left the old plan open, with the line still in it | If what's left makes no plan, the card is dropped |
| P1 | "Make a short of the first game from yesterday" built the first card | An ordinal before another noun, or a date without "one", "clip" or "card", isn't about the cards |
| P1 | Two picked clips with one title became versions of one edit | The clip's start goes in the edit's name |
| P2 | A Twitch link that couldn't be looked up used the only recording | It asks, unless the message names the day |
| P2 | Matching a link used the file date as both start and end | It uses the measured recording |
| P2 | Twitch clips and markers weren't in the recording's own time | They're shifted when the two can be lined up (`index/recorded.py`) |
| P2 | "Clips where I talk about Riot" started an edit | It finds clips |
| P2 | "15 seconds each" was ignored for picked clips | Each is fitted around its middle, and its card still says it was made |
| P2 | After reading a stream, the question forgot which recording had been agreed to | That's kept with the job |
| P2 | Markers asked for with a link never read the link | The link goes with the reading, and is read if it hadn't been |
| P2 | The date in a question was searched for as its topic | Words that only pick the recording are left out |
| P2 | Quoted words were read as dates and trimmed | What's in quotes is what's counted, exactly |
| P2 | "What happened at 0:08?" about an open edit was answered from the edit's details | It says what's heard there in the stream |
| P2 | Detect clips threw away what the chat had found | Those stay |
| P2 | Build used the chat's saved style, not the one in the strip | The strip's style goes with the button |
| P3 | Two windows asking for one preview wrote the same file | Each writes its own, then swaps it in (no test: it needs two encodes at once) |

Not checked against real data: how a real stream on Twitch lines up with its OBS recording. That's in the human
test plan.
