# Proposal: PanelHeader "offline" copy

**Seen in:** the M3.3 live test (2026-12-19). Resolve Studio was installed but closed, and the header
said **"Resolve not found"** in red.

**Problem:** "not found" reads as "not installed". The engine already tells the two cases apart:
`resolve.status` returns `offline` (installed, not running or scripting off) or `missing` (not
installed). Inside Resolve the panel is never offline. The state only shows in the browser preview
and the standalone views, where "closed" is the usual case and isn't an error.

**Proposed:**

| state | tone | text |
|---|---|---|
| `connected` | signal | Resolve connected (unchanged) |
| `offline` | neutral | Resolve closed |
| `missing` | danger | Resolve not installed |
| `headless` | neutral | Headless (unchanged) |

This needs a new `missing` value on the `connection` prop and a neutral tone for `offline`. Nothing
else changes. The panel keeps the current copy until this is approved.
