# End-of-spec review (2026-12-24)

Codex was out of usage for the week, so Claude did the reviews owed since Phase 2 (CLAUDE.md: "Claude
takes any Codex tickets and does the review itself"). It's one security-focused read of the risky
surfaces, plus every test suite. It isn't a second engineer's line-by-line review of the >5-file
milestones: their behaviour is covered by the tests and evals cited in each ADR.

## Surfaces read

| Area (milestone) | What was checked | Result |
|---|---|---|
| Engine daemon (M2.5) | Binds 127.0.0.1 only; 32-byte random token; constant-time compare (`hmac.compare_digest`) for the header and the browser subprotocol; `daemon.json` written 0600 | OK |
| Reveal / open (M2.6) | `files.reveal` resolves the path and requires it under Renders or Styles; `presets.openReport` takes a slug, never a path; slugs must match `^[a-z0-9][a-z0-9_]{1,39}$`; notifications pass text as osascript arguments, not script | OK |
| Twitch (M3.1) | Device-code flow, no client secret; https activation link on Twitch hosts only; tokens in the Keychain through `security -i` stdin, character-checked first | OK |
| Presets (M4.1) | Zip import refuses links, `..`, absolute paths, backslashes, unknown files, >512 MB declared, too many files; unpacks to a temp folder and validates before moving in; delete moves to `.trash` | OK |
| Media keys and sources (M5.1–M5.2) | Keys regex-checked before `security -i`; API downloads only to each source's https hosts, redirects re-checked; links fetch only what the user pasted, no playlists or channels, size and length caps | OK |
| Installer and agents (M7.1) | Postinstall acts as the console user, never fails the install, no secrets in plists; bundles non-relocatable | OK |
| Menu-bar app (M7.2) | Capability grants no plugin permissions; `open_path` media-only after resolving links; tabs and tray states allowlisted; CSP limits connections to the loopback engine | OK |
| Resolve plugin window (M2) | Sandboxed with context isolation, but nothing stopped the window navigating away, and its preload hands out the engine token | **Fixed:** pop-ups denied and navigation off `file://` blocked |
| Repository | History scanned for `.env`, keys, private keys and the user's email | Nothing found |

## Tests run

- Engine: ruff, ruff format, pyright clean; 405 unit tests pass (20 skipped until Resolve was up);
  10 integration tests pass; 19 Resolve tests pass against Studio 21.0.3 headless (spike projects only).
- Panel: 99 unit tests, typecheck, 28 e2e (screenshots, axe, keyboard, Reduce Motion).
- Menu-bar app: 9 Rust tests, clippy clean; checked live earlier with synthetic clicks.
- CI on the last push: engine and panel green; the Windows spike job fails as recorded in ADR 0038.

## Still unverified

A real `.pkg` install (needs an admin password), signing and notarization (needs a Developer ID), free
Resolve and Premiere imports, and anything on Windows. All are in `docs/HUMAN_TEST_PLAN.md`.
