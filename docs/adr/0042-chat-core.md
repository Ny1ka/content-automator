# ADR 0042: The engine holds the conversation, and rules read it first

**Status:** accepted, 2026-12-29 (phase 8, milestone 2)

## Context

The chat UI needs one box that takes any sentence, answers at once, works for minutes, and picks up where it
was after a restart (`docs/CHAT_UI_SPEC.md` §5, §6 and §9). On-device models alone read change requests right
42% to 48% of the time (ADR 0032), and a message read wrong can start half an hour of work.

## Decision

1. **The daemon owns the conversation** (`ai-clipper/chat/`, `chat.sqlite`). The panel only draws the parts it's
   given. Replies are written when a job ends, whether or not a window is open.
2. **Order of reading a message:** an answer to the question just asked, then rules, then one guided call to an
   on-device model, then a question with two or three choices.
3. **The model can't start long work on its own.** If it picks a long job and the rules lean somewhere else,
   that becomes a question. It never writes a reply, a time or a file name.
4. **Replies are templates over facts** (`chat/answer.py`). A test reads every sentence in the source and fails on
   the app's own jargon and on exclamation marks.
5. **One long job per chat.** The next one waits, and a correction while the first runs replaces it with both
   messages combined.
6. **No style is a real choice.** `edit.start` takes `style: null`: the format in the words picks the built-in base,
   the words win on aspect, and nothing is scored against a style nobody picked. New installs start there.
7. **Message text stays in the local database.** Logs carry the intent and where it came from.

8. **Being stopped halfway loses and repeats nothing.** A reply is stored before its job is marked as dealt with, and
   names the job. A waiting request keeps its place until its job is linked. A test stops the engine at each write.
   The panel names each send, so one that's sent again after a lost connection stays one message.
9. **Two chats can wait for the same job.** Asking for the same edit twice gives one job. Stop in one chat then only
   leaves it; the last chat to leave cancels it. A job started from Jobs is never cancelled from a chat.
10. **A busy chat holds up nobody else.** Job events reach the chats on their own threads, not in the engine's loop.

## Where this differs from the spec

- **Which footage:** a day named in the message comes before what the chat already uses. The spec lists them the
  other way round, but then "now do Tuesday's stream" would edit the old one again.
- **Links:** a Twitch VOD link is sent with the references and sorted out by the engine, so the panel and a
  pasted link inside a sentence behave the same.
- **Renaming and deleting a chat** work in the engine, but no mockup has a place for them in the panel yet.

## Found on the way

A job that ran while the Mac slept was put back in the queue on waking, because every heartbeat was old. It then
failed as "couldn't read any of those videos", and its worker stopped for good. Workers now wait for heartbeats
to resume after a gap, and go on when a job is taken from them.

## Consequences

- Old screens stay in Settings, under "Everything else", until the chat can do what they do.
- Changes, questions about streams, clips, styles by chat and opening things in words come in milestones 3 to 6.
  Until then the chat says it can't do that yet and where it still works.
- **Reading messages** meets the spec's target with rules alone: 99% on the main set and 90% held out (targets: 95% and
  90%). Held out, Apple's model brings it to 87% and Qwen to 80%: they answer more messages, and misread more. They
  stay on for now, following the AI switches in Settings. Decide again with real messages, or drop the call
  (`ai-clipper/eval/results/chat_routing.md`).
- **Links in a footage folder are followed**, because a folder of links to another drive is a normal setup. A link to
  one of this app's own videos is left out.
