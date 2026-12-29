# Review: without Resolve, and loose wording (phase 8, milestone 4)

Codex reviewed `phase-8/m4-without-resolve` against `phase-8/m3-changes` once, on 2026-12-29. It found nine things. Claude
reproduced or traced each one, fixed it and added a test.

| Finding | Fix |
| --- | --- |
| "Cut the clip from 0:05 to 0:07" was planned as "end later" | A short, plain command means what it says. 189 made-up ones are tested. |
| "Can you apply the bigger captions" replaced the plan instead of applying it | "Apply" comes first. "Apply a zoom" is still something new. |
| Play on the second card of a message made the first card's video | The button names its card, checked against the message. |
| Resolve open with External scripting off counted as closed | Only a Resolve that has really quit counts, with a short wait for one that's quitting. |
| "Remove the XML image" exported a timeline | A format only counts in a request to save or send. |
| "An XML for Premiere" was answered without naming a format | The .xml was there all along: the reply says so now. For Final Cut and Avid it says it has nothing. |
| Discarding a plan in words didn't forget the wording behind it | Both ways to discard share one path. |
| A video made while the panel was minimized started playing | It checks when playback starts, too. |
| Notifications could vanish if permission was taken away | It's checked for each one, and the engine takes over, starting with the one that couldn't be shown. |

Before the review Claude found and fixed "don't touch the captions", which offered to remove them.
