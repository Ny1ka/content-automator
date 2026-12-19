# ADR 0002: Connecting to Resolve (spike a)

- Status: **proposed**. The external-process half is measured. The live-Resolve half is pending CHECKPOINT 0.
- Date: 2026-12-19 · Probes: `ai-clipper/spikes/resolve_probe.py`, `spikes/a_wi_hello/`, `spikes/g_capabilities/probe.py`

## Context

The engine (an external Python process) must drive Resolve. The panel (a Workflow Integration plugin)
must talk to both Resolve and the engine. The spec targets Resolve **Studio 21.1+**. This Mac has
**21.0.3**, and the edition is unconfirmed.

## Evidence so far

| Check | Result |
|---|---|
| `fusionscript.so` loads into uv's Python 3.13 | yes, in 32 ms (`importlib` ExtensionFileLoader path; no `imp`) |
| `scriptapp("Resolve")` with Resolve closed | returns `None` in < 20 ms (no hang, safe to poll) |
| External scripting preference | `System.Scripting.Mode = 1` (Local) in `config.dat` |
| Workflow Integration Plugins root (`/Library/…/Workflow Integration Plugins`) | **missing**. The Studio installer normally creates it; this hints at the free edition |
| Installed version vs spec | 21.0.3 < 21.1 (`capabilities.resolve.meets_spec_min_21_1 = false`) |
| WI hello-world plugin | written (sandboxed + context isolation, the model Resolve ≥ 19.0.2 enforces). Not yet loaded |

Pending (needs Resolve open; run the commands in `spikes/README.md`): product name/Studio flag, API call
latency, plugin load, and whether the **sandboxed renderer can `fetch` 127.0.0.1**. If it can't, the
main process can, and the plugin bridges over IPC.

## Decision (proposed)

- The engine connects with `DaVinciResolveScript.scriptapp` from its own process. All calls go through
  `resolve_api/` (M2.1).
- The panel talks to the **engine**, over 127.0.0.1 WebSocket, for everything except UI-only reads.
  It uses the WI JS API only for low-latency reads (current In/Out, playhead), if the spike shows those
  are reliable.
- Keep the Scripts-menu route (`execution/resolve_scripts/`, run inside Resolve) as a fallback
  transport. On the free edition, external scripting and WI plugins may be unavailable.
- **Ask Nyika:** install Resolve **Studio 21.1+** (required by the spec for advanced scripting and WI
  plugins), or confirm that this install is Studio and accept 21.0.x until 21.1.

## Consequences

Until the edition/version is settled, every Resolve feature is gated on `capabilities.json`, and Phase 1
(FFmpeg-only shorts) does not depend on Resolve at all.
