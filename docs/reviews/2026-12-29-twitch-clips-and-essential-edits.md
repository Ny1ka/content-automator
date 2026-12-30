# Review: Twitch clips and essential edits (2026-12-29)

Codex reviewed `28c8210..549883c` once. Claude checked each finding against the code and fixed all 13, each with a test.
Building the timeline was only tested with a stand-in for DaVinci Resolve. The real one is in the human test plan.

| | Finding | Fix |
| --- | --- | --- |
| P1 | "End it after I say game over" could cut after "game" when "game over" is never said | Quoted words have to be said, or nothing is cut |
| P2 | "Cut from 0:04 to 0:08" with a new clip changed the open edit | What came with the message is what it's about |
| P2 | "Don't cut the wall" left that cut in the open plan | The cut leaves the plan, and the rest stays |
| P2 | A cut together with "add captions" rebuilt the edit without asking | The cut is planned, and the chat says what needs a new edit |
| P2 | New edits with a cut never reached Resolve | The finished version is built as a timeline after its cuts |
| P2 | "Make one short" from a folder of 20 short videos made 20 | Only linked clips each get their own edit |
| P2 | A link to another stream was paired with this chat's recording | Only when the words say it's that stream's page |
| P2 | Two messages with the same clip could download it at once | One at a time for each clip |
| P2 | "Take out the word like" took out every "um" | A word that's named is only that word |
| P2 | "In the same style as before" made the clip a style to copy | It stays footage |
| P3 | An end trim could keep a sliver of the next word | It stops where the next word starts |
| P3 | Six clips worked when one had been downloaded before | The limit counts all of them |
| P3 | Older clip links with the channel's name got the wrong clip | The last part of the link is the clip |

Found by running a real clip through the app, before and during the review:

- A clip with an uneven frame rate couldn't be used to its last frame. The error was then called a download problem.
- The edit was named after words that had just been cut from it. It now has the clip's title.
- "Anti-tank" wasn't found when the transcript had "anti -tank".
