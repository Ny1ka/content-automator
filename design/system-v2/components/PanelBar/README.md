# PanelBar

The top line of the panel: where you are, Settings, and a new edit. In a free window it's also what you drag.

- Provide `title`, and `onBack`, `onSettings`, `onNew` for the buttons you want.
- The title is "Edits" at home, the edit's own name in a chat, the page's name in Settings.
- `onMinimize` adds the last button. Pass it only when attached to Resolve.
- `windowed` leaves room for the window's own close, minimize and zoom buttons and draws stand-ins in mockups. In the app the system draws them.
- No status, no logo, no tabs.
