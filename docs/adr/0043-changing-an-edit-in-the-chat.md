# ADR 0043: Changing an edit in the chat

**Status:** accepted, 2026-12-29 (phase 8, milestone 3)

## Context

The planner changed one range at a time, kept its plans in memory, and needed its own phrasing ("caption size",
a range picked first). The chat takes a sentence like "bigger captions from 0:04 to 0:09 and no zoom at 0:15", or
six notes from Resolve's markers, and its plans have to survive a restart (`docs/CHAT_UI_SPEC.md` §5 and §7).

## Decision

1. **One message is one plan and one version,** however many parts of the edit it touches. The last part is planned
   first, so a cut in it doesn't move the ones before it. One Undo takes all of it back.
2. **Plans are files next to the edit,** kept 30 days. Apply replays the plan's steps on the version it was made
   for, and refuses if another change got there first. Applying twice makes one version. The video is rendered before
   the version is saved, so stopping or a failure changes nothing. Resolve needs the version first: a stop that comes
   too late there goes back to the version before.
3. **Everyday words are translated before the grammar** (`chat/wording.py`, `chat/split.py`). The grammar, the passes
   and the tuned constants are untouched.
4. **What isn't understood is named, not guessed.** The reply says which part it couldn't read and plans the rest.
   A model call for those was built, measured and removed (below). ADR 0045 adds a small model that does help.
5. **A part belongs to a version.** One picked in version 1 is refused once the edit is on version 2, with both
   ways on: its times would point somewhere else. This also catches an old timeline open in Resolve.
6. **Spoken times are rough, picked ones are exact.** "No zoom at 0:15" means the whole zoom there, and a spoken
   part never cuts a caption in two. A part picked with handles or In and Out is used as it is.
7. **Versions are counted from the first one the chat showed.** An edit that needed two internal versions to match
   its style is still "version 1". Going back deletes nothing.
8. **The panel plays videos itself.** The Mac app starts with nothing readable, and adds single media files after the
   check that Play uses. A file stays readable until the app quits: Tauri can't take one back so that it can be
   added again, and the page could ask for it again anyway.
9. **A time that can't be placed stops that change.** "No zoom at 40 seconds" of a 20-second edit must never become
   "no zoom" everywhere.

## Measured

`eval/change_eval.py`, in `eval/results/chat_changes.md`. "Right" means every change found, in the right place, and
nothing extra.

| Cases | Messages right | Changes found | Wrong changes |
| --- | --- | --- | --- |
| Development (60) | 60 | all | 0 |
| Second set (60) | 45 | 114 of 129 | 6 |
| Held out (25) | 9 | 33 of 53 | 7 |

- **The held-out result is weak.** Those messages are long and loosely worded. Most misses were named in the reply
  as not understood, and every change is shown before it's made. It wasn't used for tuning.
- **On-device models didn't help.** On the same leftovers, Apple's model nearly always picked the first entry of the
  list. Qwen found none and added 3 to 14 wrong changes.

## Where this differs from the spec

- **Notes make one plan** with a line for each, not one plan per note. Several open plans would each be made for
  the same version, and applying the first would put the others out of date.
- **"Pick a part" can take several parts,** each with its own note. The spec has one.
- **The picked range goes to the chat,** not straight to `polish.request`, so words, notes and ranges take one path.

## Consequences

- Choosing single items inside a range is still only on the old Polish screen. In the chat you say which.
- Real wording from use is the next source of cases. The held-out set stays unread.
