# EditResult

The finished edit, in the chat. The video is the biggest thing; one mint button takes it to Resolve.

- Provide `title`, `range` (where in the stream it came from), `duration`, `aspect`, `thumbnail`, `match`, and `onPlay`, `onOpen`, `onReveal`.
- `match` is a sentence, "Matches Funny short". The score and its measurements live in Settings, under the style.
- With Resolve closed, pass `openLabel="Play"`. Pass `quiet` once something newer in the chat has the main button.
- `scene` draws a stand-in picture for mockups. Never ship it.
