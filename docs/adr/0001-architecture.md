# ADR 0001: v2 architecture

- Status: accepted (Phase 0)
- Date: 2026-12-19
- Spec: `docs/MASTER_PROMPT.md` §4–§6. Findings: `docs/AUDIT.md`

## Context

The repo is a set of one-shot CLIs in three layers: transcribe, analyze with a cloud LLM, then cut with
deterministic keep ranges and render through ffmpeg or a script run inside Resolve. v2 needs a persistent
engine that indexes once and plans many edits. It must run all AI on-device by default, compile a
versioned, frame-accurate Edit IR into Resolve timelines, and be driven from a Resolve panel. The audit
found code worth keeping: transcription, `keep_ranges`, the decision merge, the schema/validation
discipline, and the mock backend. It also found environment constraints on this Mac: Resolve 21.0.3, an
old Xcode SDK, and a broken ffmpeg link.

## Decision

Adopt the spec's architecture with the adaptations below.

```
Resolve Studio ── panel (Workflow Integration, React/TS) ──┐
                                                          │ localhost WebSocket JSON-RPC, token in a 0600 file
CLI `ca …` ───────────────────────────────────────────────┤
                                                          ▼
Engine daemon (Python, launchd user agent, low QoS)
  index → understand → find → plan (passes) → Edit IR → compile (resolve | ffmpeg | otio) → render → style check
  ai.run(task, inputs, schema) via Model Router: Tier 0 rules → Tier 1 Apple FM → Tier 2 MLX → Tier 3 cloud (off)
  job queue + caches in SQLite; artifacts on disk by content hash
```

### Adaptations from the audit

1. **The engine stays in `ai-clipper/`** as a flat-layout uv project (`package = false`). v2 code goes in
   new top-level packages (`edit_ir`, `ai`, `index`, `passes`, `compile`, `resolve_api`, `engine`,
   `styles`, `polish`) beside the legacy ones. Nothing legacy is moved until a v2 package replaces it.
   Moves happen then, in their own `refactor(...)` commits.
2. **User data lives outside the repo**, under `~/Library/Application Support/content-automator/`
   (`index/<vod_hash>/`, `edits/`, `styles/`, `library/`, `jobs.sqlite`). Logs go to
   `~/Library/Logs/content-automator/`. `eval/cache/` stays as the legacy CLIs' cache only.
3. **VOD identity is a fast content hash** (size + three 4 MB samples, SHA-256), not path+mtime. Renames
   stay cached and edits invalidate. Each derived artifact is keyed by (vod_hash, stage, params hash,
   tool version).
4. **Legacy keep-ranges enter the IR through one adapter**, `passes/trim.py`, which wraps
   `cutting.keep_ranges.build_keep_ranges` unchanged and converts seconds to rational frames once.
   `cutting/decision.py`'s `subtract`/`snap_to_word_edges`/`TimelineMap` back Pass 2 and ripple.
5. **Cloud is Tier 3 behind the router.** `analysis/client.py`'s backends get wrapped, not rewritten. The
   router never selects Tier 3 unless the user enabled it *and* set a key. The new prompts are new
   versions sized to ≤ 3k tokens over code-prepared candidates.
6. **Resolve access** goes through `resolve_api/` only (M2.1). The existing `execution/resolve_backend.py`
   and the three menu scripts stay as manual tools until the compiler replaces them. The menu-script
   route (running inside Resolve, using `bmd`) is kept as a fallback transport, in case external
   scripting is unavailable on the user's edition (see ADR 0002).
7. **Transport:** WebSocket JSON-RPC on 127.0.0.1, random port, bearer token in
   `~/Library/Application Support/content-automator/daemon.json` (mode 0600). The panel and the CLI are
   equal clients.
8. **Headless:** if a job needs Resolve and it isn't running, launch `Resolve -nogui`. Shorts can render
   without Resolve through the FFmpeg compiler, using VideoToolbox.
9. **Startup tool probe:** the daemon checks `ffmpeg`/`ffprobe` actually execute (not just exist) and
   reports a plain-language fix, because the broken-dylib case found in the audit fails at load time.

## Options considered

- *Rewrite into a fresh `src/content_automator/` package.* Rejected: the spec says evolve. A big move
  would also mix refactor and feature commits and break the working legacy CLIs Nyika uses today.
- *An HTTP REST daemon.* Rejected in favor of WebSocket JSON-RPC: job progress and live build view need
  server push, and one socket serves both.
- *Panel talks to Resolve directly and the engine only plans.* Rejected: headless and remote use would
  then need a second Resolve client. One owner of Resolve calls (`resolve_api/`, in the engine) keeps the
  capabilities probe and drift checks in one place. The panel may still use Resolve's JS API for
  UI-only reads (e.g. the current In/Out) if a spike shows that is faster.

## Consequences

- Two coexisting styles in `ai-clipper/` for a while. `CLAUDE.md` says which is which.
- Pyright strict covers only v2 packages. Legacy files join when they are next changed.
- All Resolve-dependent behavior is gated on `capabilities.json` from spike (g). Features degrade
  rather than fail on a non-Studio or pre-21.1 install.
