# Changelog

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
