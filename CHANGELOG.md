# Changelog

## Unreleased: phase 1 (engine core)

- Edit IR v1 (`edit_ir/`): rational frame time, prefixed stable ids, provenance, typed effects,
  zoom/pan keys, immutable versions with `changes.log.jsonl`, item diff, committed JSON Schema.
- Index (`index/`, ADR 0009): resumable content-hashed stages: proxy, audio, transcript reuse,
  legacy silences, loudness and loud-spike events, onsets, shots, Apple Vision faces/OCR/labels/
  embeddings, facecam layout.
- Engine (`engine/`): SQLite job queue and worker, WebSocket JSON-RPC daemon with token auth,
  the `ca` CLI (`daemon`, `index`, `jobs`, `find`, `build`), Tier 0 clip finding.
- AI (`ai/`): the Model Router with Tier 0, Apple on-device (Tier 1), Qwen3.5-2B via MLX
  (Tier 2, optional venv), and a Tier 3 stub that stays off. Budgets, cache, repair-then-fallback.
- Fixed: the legacy energy silence detector decoded the whole video stream; it now reads audio only
  (`-vn`), with the same output.

## Unreleased: phase 0 (foundation)

- Audit of the pre-v2 code against the master prompt (`docs/AUDIT.md`).
- Tooling: uv project, ruff, pyright (strict on v2 packages), pytest with network blocked by default,
  pre-commit hooks, GitHub Actions on macOS.
- Fixed: transcription broke on a fresh install (PyAV 19 is incompatible with faster-whisper 1.2.1;
  pinned 18.0.0). A stale transcription smoke assertion predated the 6 s silence retune.
- `CLAUDE.md`, ADR 0001 (architecture), ADRs 0002–0008 (spikes), `THIRD_PARTY.md`.
- Spikes, all measured: Resolve Studio headless (connect, marks/markers, mapping, static and Fusion zoom,
  caption placement, render), caption cards, pre-rendered zoom, Apple on-device model (pick-from-options
  wins), Qwen3.5-2B via MLX, capabilities.json.
