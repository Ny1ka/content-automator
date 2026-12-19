# PanelHeader

The 40px bar at the top of every screen: product name, Resolve connection status, and up to two actions.

- `connection`: `connected`, `offline` (danger, with a retry action), or `headless` (jobs running without Resolve's UI).
- `actions`: IconButtons or one small Button. Settings lives here, never in the tab bar.
- Always the first element in the panel; never scrolls.
