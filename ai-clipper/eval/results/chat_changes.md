# Reading change requests in the chat (milestone 3)

`uv run python -m eval.change_eval --set dev|dev2|heldout`, 2026-12-29. The messages were written by Codex without
seeing the code, for a 40-second edit. They're harder than what people usually type: slang, typos, up to four asks in
one message.

| Set | Fully right | Asks found | Wrong | Not read |
| --- | --- | --- | --- | --- |
| dev (60, tuned on) | 60 (100%) | 116 of 116 | 0 | 1 |
| dev2 (60, tuned on once) | 45 (75%) | 114 of 129 (88%) | 6 | 11 |
| held out (25, never read) | 9 (36%) | 33 of 53 (62%) | 7 | 14 |

**Trust the held-out row.** It didn't move in any round of tuning (33 of 53 before and after), so new wording for
the words in dev doesn't carry over to words nobody has seen. Counting the kinds of misses there, without reading the
messages: none was a right change in the wrong place. The 20 were 14 asks with words it doesn't know, 5 read as another
change, and 1 missed. So splitting a message into parts of the edit holds up, and vocabulary is the limit.

What the user sees for each:

- Not read: "I didn't get “…”, so I left it out." The rest is planned.
- Wrong: a line in the plan they didn't ask for. Nothing changes until they press Apply.

## No model for the ones that aren't read

One guided call for all unread asks was tried (spec §5 allows one per message), and dropped:

- Apple's model picked the first pair in the list almost every time, on ten phrases that aren't in any set.
- Qwen got five of those ten right and called the other five unsure.
- On the held-out set Qwen found none of the unread asks, and added 8 wrong ones. Only accepting an answer about a
  thing the message names itself still found none and added 3.

A wrong line in the plan costs more than being told what was left out, so the rules stay alone. Worth trying again with
a better on-device model: the sets and the numbers to beat are here.
