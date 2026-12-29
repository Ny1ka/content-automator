# Composer

The chatbox, fixed to the bottom of the panel. Text on top, plus button bottom left, send bottom right, and nothing else.

- Provide `menu` and `onMenu(id)` for the plus button, `onSend(text)`, and `placeholder`. While the editor works, pass `working` and `onStop`: the arrow becomes a stop square.
- `attachments` (footage, reference videos) sit above the text.
- Put a ContextStrip directly above it, always.
- Enter sends, Shift+Enter adds a line. It grows upward with the text, up to eight lines, then scrolls.
- The placeholder is an example request, never an instruction. After an edit it becomes "Ask for a change".
- Don't add buttons to the bar. A new input goes in the plus menu; a new preference goes in Settings.
