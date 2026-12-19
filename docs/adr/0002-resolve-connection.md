# ADR 0002: Connecting to Resolve (spike a)

- Status: **accepted** (measured 2026-12-19, headless `Resolve -nogui`)
- Probes: `ai-clipper/spikes/resolve_probe.py`, `spikes/a_wi_hello/`, `spikes/g_capabilities/probe.py`. Results: `spikes/results/resolve_probe*.json`

## Evidence

| Check | Result |
|---|---|
| Edition / version | **DaVinci Resolve Studio 21.0.3.7** (`GetProductName`); `studio: true` |
| `fusionscript.so` in uv's Python 3.13 | loads in 32 ms |
| `scriptapp("Resolve")` with Resolve closed | `None` in < 20 ms (safe to poll) |
| Headless launch | `…/Contents/MacOS/Resolve -nogui` accepted a scripting connection within 5 s |
| API call latency | 0.17 ms median, 0.23 ms p95 (`GetCurrentProject`, 200 calls) |
| Build: import + timeline + 3 appends + 4 tracks | 1.7 s |
| Headless render, 15 s 1080p timeline (H.264) | 15.9 s (render queue works with no UI) |
| External scripting preference | Local (`System.Scripting.Mode = 1`) |
| Workflow Integration Plugins root | missing; created by our installer (needs admin) |
| WI hello-world plugin | written. Loading it needs the GUI and an admin install, so it waits for Phase 2 (M2.3) |

## Decision

- The engine drives Resolve from its own process via `scriptapp`. All calls go through `resolve_api/` (M2.1).
  Headless jobs launch `Resolve -nogui`, poll for the connection, build and render, then `Quit()` only an
  instance the engine started.
- The panel talks to the engine (127.0.0.1 WebSocket). Renderer-to-localhost reachability is tested when the
  plugin is first installed (M2.3). The fallback is to `fetch` from Electron's main process over IPC (the
  spike plugin implements both).
- The version is **21.0.3, below the spec's 21.1 floor**. Everything Phase 0–2 needs works on 21.0.3 Studio.
  Features gate on `capabilities.json`, not on the version. Upgrading to 21.1+ is recommended but not
  blocking.

## Gotcha

- **New timelines take the project frame rate (24 fps by default), not the clip's.** A 60 fps source
  appended to a 24 fps timeline is conformed: source frames 0–299 became timeline frames 0–119 and reported
  `src_end 297`. The compiler must set `timelineFrameRate` (and resolution) from the IR before
  `CreateEmptyTimeline`/appending. Use per-timeline custom settings when the project rate is locked.
