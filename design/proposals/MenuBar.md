# Menu-bar app (M7.2): mockup and decisions

Phase 7 asks for a standalone menu-bar app for remote and headless use. It has no mockup, so here is one:
`mockups/MenuBar.html` (screenshot `mockups/screens/MenuBar.png`). It uses only `design/system`
components.

Decided by Claude, per the checkpoint policy. Nyika reviews these in the final test.

**What it's for.** Working without Resolve: start work, watch it, get the results. The engine already runs
as a login agent (ADR 0035), so the app is only a window onto it, with the same RPC the panel uses.

**The popover (360 px).** It follows the simple-UI-first rule, top to bottom:
1. **Banners:** paused (with Resume when you paused it yourself), or Resolve closed.
2. **Two main actions:** Index a VOD (a file dialog) and Review clips (opens the full window on Clips).
3. **Now:** the running job, with progress and Cancel, then one line saying what's next.
4. **Ready:** the last three finished builds, polishes and indexes.
   - Builds and polishes: Show in Finder and Play.
   - A finished index: Build the best moment (candidate 1).
5. **"I'm streaming":** a switch that holds jobs. Going live in OBS pauses them too.

**The full window (560 px).** The panel's own Jobs, Clips and Presets screens. Polish needs Resolve for
the range.

**Themes.** The Resolve panel stays dark. The menu-bar app follows the Mac's light or dark appearance
(`app/theme.ts`, `applyTheme('system')`).

**The menu-bar icon.** A plain glyph with these states:

| State | Shown as |
|---|---|
| Idle | No badge |
| Working | A dot, with progress in the tooltip |
| Paused | A paused badge |
| Something finished | The existing macOS notification |

No logo work for now, as Nyika asked.

**No new component.** Everything is composed from Banner, Button, JobRow, Toggle and PanelHeader.

**Engine addition.** There's a `paused_by_hand` setting, so the switch works with OBS closed. The engine
status gains a `reason` ("hand" or "live").

**Built so far.** The popover is in the panel at `#/menubar` (`src/menubar/`), with tests and e2e
screenshots in both themes. Shell features are optional host functions (`caHost.chooseFile`,
`openPath`, `openWindow`, `quit`) and are hidden without a host. The native shell is ADR 0036.
