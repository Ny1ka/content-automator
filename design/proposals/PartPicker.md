# PartPicker (proposed component)

For "Pick a part of this edit" (`docs/CHAT_UI_SPEC.md` §7): choose a stretch of the finished video in the chat, with
Resolve closed. No current component does this, and no mockup shows it.

- **Where:** a card at the end of the conversation, opened from the plus button. The Composer stays below it.
- **Look:** the picture, then a bar the width of the card with a start and an end handle. The stretch between them
  uses `--range` and `--range-soft`, as every range does. Next to a tall or square picture: the times, a field
  "What to change here", and the buttons. Under a wide one: the same things, stacked. All of it fits 320 × 420.
- **The picture** follows the handle being moved. Its play button plays only the picked part. Without a video it's
  the edit's still picture, and the handles work the same.
- **Two ways out:**
  - **Use this part** (no note): the strip says "Only 0:08–0:14", and the next message is about that part.
  - **Add this part** (with a note): it becomes a row in the Composer, and the picker stays open for another.
- **Keyboard:** both handles are sliders. Arrows move 0.1 s, with Shift 1 s; Page Up and Page Down 1 s, with Shift
  10 s; Home and End go to the ends. Enter in the field adds the part, Escape closes.
- **Props:** `{ duration, aspect, video?, thumbnail?, added, onAdd(range), onClose }`.
- **No new tokens.**

The port has it (`panel/src/chat/PartPicker.tsx`).
