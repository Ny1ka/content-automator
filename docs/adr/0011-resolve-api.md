# ADR 0011: The `resolve_api/` layer (M2.1)

- Status: accepted (contract tests pass against Resolve Studio 21.0.3 and the fake, 2026-12-19)
- Code: `ai-clipper/resolve_api/`; tests: `ai-clipper/tests/test_resolve_contract.py`

## Decision

- One checked call site (`_call.call`): every scripting method goes through it, is logged (method,
  argument summary, ms, ok), and a `None`/`False` result or an exception raises `ResolveCallFailed`.
  A missing method raises `ResolveApiMissing`. Nothing outside `resolve_api/` imports
  `DaVinciResolveScript`.
- Typed handles (`ResolveApp`, `Project`, `MediaPool`, `Folder`, `MediaItem`, `Timeline`,
  `TimelineItem`) expose only what the compiler and polish need.
- **Frame conventions:** record frames at this boundary are relative to the timeline start and
  half-open, exactly like the IR. Source frames are in the media's own rate.
- **Projects:** `open_project(name, allow=…)` loads or creates the named project and refuses names the
  caller's guard rejects. Tests and spikes only use `content-automator-spike*` projects.
- **Fake:** `resolve_api.fake.FakeResolve` mimics the measured behaviour below. The contract suite runs
  every assertion against both; when they disagree, the fake is wrong.
- **Capabilities:** `engine/capabilities.py` writes `capabilities.json` (schema 2) at daemon start and
  on `ca caps`. The `resolve` section records the presence of every method the compiler needs
  (`compiler_ready`).

## Measured on Studio 21.0.3 (pinned by the contract tests)

| Behaviour | Result |
|---|---|
| `AppendToTimeline` `endFrame` | **exclusive** (source 0..300 → 300 frames; the Phase 0 spike assumed inclusive) |
| `TimelineItem.GetEnd()` | exclusive |
| Timeline start | 01:00:00:00, i.e. `3600 × fps` (216000 at 60 fps) |
| Timeline rate | `useCustomSettings=1` then `timelineFrameRate`/resolution per timeline works even after the project has media |
| Source at 60 fps on a 30 fps timeline | conformed: 300 → 150 frames, 299 → 149 (floor) |
| `mediaType: 1` in a clip info | video only, nothing on A1 |
| Zero-length append | returns `None` |
| Duplicate timeline name | `CreateEmptyTimeline` returns `None` |
| `SetProperty` unknown key | `False` |
| `GetMarkInOut` | absolute frames; Out is inclusive (we expose relative half-open) |
| `ImportMedia` of a file already in the bin | avoided: we match existing clips by `File Path` first |
| 1 s 640×360 render, headless | completes; file written |
