# Composer

The polish request box, pinned to the bottom of the Polish screen. Shows the current scope (range + any targeted items) above the text area.

- Provide `context` (Chips: the range first, then selected items), `onSend(text)`, optional `placeholder` and `disabled` (while a plan is pending).
- Enter sends, Shift+Enter adds a line. The send button is the only primary IconButton in the app.
- Placeholder suggests the kind of ask: "Describe the change for this range…".
