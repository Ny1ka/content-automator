# CLAUDE.md: content-automator

An on-device stream-VOD editor that builds edits in DaVinci Resolve Studio (macOS, Apple Silicon).
The spec and single source of truth is **`docs/MASTER_PROMPT.md`**. Read it before starting any phase.
Decisions are recorded in `docs/adr/`. The audit of the pre-v2 code is in `docs/AUDIT.md`.

## Layout

- `ai-clipper/`: the Python engine (uv project; run every Python command from here).
  - Legacy layers (keep working, evolve; don't rewrite): `transcription/`, `analysis/` (cloud Tier 3),
    `cutting/` (`keep_ranges.py` = Pass 1), `execution/` (backends + `resolve_scripts/`), `cli/`, `eval/`.
  - v2 packages land as top-level dirs here: `edit_ir/`, `ai/`, `index/`, `passes/`, `compile/`,
    `resolve_api/`, `engine/`, `styles/`, `polish/`. Each one gets added to pyright's `include`.
  - `tests/`: pytest. `spikes/`: throwaway probes, one ADR each.
- `design/system/`: the UI design system (**read-only**; propose changes in `design/proposals/`).
- `panel/` (Phase 2): the Resolve Workflow Integration plugin (React + TS, pnpm).
- `docs/`: master prompt, audit, ADRs.

## Commands (from `ai-clipper/`)

```sh
uv sync                                   # install (dev group included)
uv run pytest -q                          # unit tests (network blocked by default)
uv run pytest -q -m integration           # needs working ffmpeg; downloads whisper tiny/small
uv run ruff check . && uv run ruff format --check .
uv run pyright                            # strict on v2 packages + tests
uv run pre-commit install                 # once per clone; hooks mirror CI
```

Panel (from `panel/`): `pnpm install`, `pnpm test` (units + token guard), `pnpm typecheck`, `pnpm e2e`
(screenshots, axe; installed Chrome), `pnpm package` (Workflow Integration plugin). See `panel/README.md`.

Legacy CLIs still run as modules, e.g. `uv run python -m cli.transcribe_cli <vod>`.

## Conventions

- Conventional Commits (`feat(index): …`). One concern per commit. Commit at each milestone and push the
  phase branch `phase-N/<name>` (Nyika asked for pushes at milestones). Never commit with failing tests.
- **Checkpoints are progress reports, not stops** (Nyika, 2026-12-19). Report what was built, what you
  tested yourself, and what only a human can verify; then continue to the next phase. Don't ask Nyika
  to test anything mid-spec: add human-only checks to `docs/HUMAN_TEST_PLAN.md` for the final test
  of the whole spec. Phase branches stack; merge to `main` after that final test.
- Pytest markers: `integration` (ffmpeg/models), `resolve` (Resolve open), `network` (opt out of the
  socket block). CI runs only the rest.
- Ask Nyika before: a dependency > 50 MB or any PyTorch, a new model, a new network call, an IR major
  version bump, deleting existing functionality, or changing tuned constants in `keep_ranges.py` /
  `silence.py`.
- Default config makes **zero** network AI calls. Cloud backends are opt-in Tier 3 only.
- Prompts are versioned files (`config/prompts/*_vN.md`). Never edit one after an eval used it.
- Time in the IR is rational frames. Never accumulate float seconds.
- Only `resolve_api/` imports the Resolve scripting module. Check every return value (`False`/`None` mean
  failure). Features check `capabilities.json`, not version strings.
- Structured JSONL logs, not `print`, in new code. Tuned constants live in one module, with the eval that
  justified each one.

## Gotchas

- Homebrew ffmpeg (9.1) has **no libass/drawtext**; captions are drawn with Pillow (ADR 0005).
- `av` is pinned to 18.0.0: faster-whisper 1.2.1 breaks on PyAV 19.
- Resolve scripts in `execution/resolve_scripts/` run only from Resolve's Workspace › Scripts menu (they
  use the injected `bmd` global).
- Resolve here is **Studio 21.0.3** (spec floor is 21.1; gate on capabilities, not on the version). Headless:
  `…/Contents/MacOS/Resolve -nogui`. New timelines default to the *project* fps (24): set the timeline fps
  before appending, or source frames get conformed (ADR 0002).
- Fusion keyframes: `tool.Size = comp.BezierSpline(); tool.Size[f] = v` and never `comp.Lock()`. Lock plus
  `SetInput` reads back fine but renders nothing (ADR 0004). Assert zooms in rendered pixels.
- Item `GetUniqueId()` changes on `DuplicateTimeline`; `customData` markers survive (ADR 0003).
- Xcode is 15.4: the official `apple-fm-sdk` and Swift `FoundationModels` code need Xcode 26. Tier 1 uses
  the community `apple-foundation-models` wheel until then (ADR 0006).

## Design system (UI work)

- Lives in `design/system/`: `README.md` (principles, content rules), `tokens.json` (source of truth; dark
  and light themes, type, spacing, radius, timing), `tokens.css`, `components/<Comp>/README.md` +
  `preview.html`, a reference React `bundle.js` on `window.CA`, `index.d.ts`, and screen mockups
  `ScreenJobs/Clips/Presets/Polish`.
- **Port, don't import:** `panel/src/ui/<Component>.tsx` re-implements each component with the same name,
  props, `ca-` class names and CSS variables, plus vitest tests. The panel's `tokens.css` is generated from
  `tokens.json` at build time.
- **Token guard:** a test fails if any panel `.tsx`/`.css` contains a raw hex color or a token-valued pixel
  size. Use the CSS variable.
- Resolve panel is always `data-theme="dark"`. It must work at 360px and cap content at 560px. Use sentence
  case and verb-first buttons. Use Resolve's vocabulary. Status is never shown by color alone. All motion
  stops under Reduce Motion.
- A screen with no mockup (Settings, first-run, Learn Style, Segments) gets a static HTML mockup for Nyika
  first. A missing component gets a proposal in `design/proposals/<Name>.md`.
- Prototype stage: Nyika asked to keep logo/branding effort minimal until the core works.

<!-- BEGIN:orchestratr -->
## Orchestratr: shared project coordination

content-automator is built by several people and agents at once. Orchestratr keeps the work from colliding. Use its MCP tools (server `orchestratr`) or the `orx` CLI:

- At the start of every session, call `get_project_context`.
- Never edit files outside a claimed task. Claim one with `claim_task` (or ask the human which one). Work in the task's worktree, on its `orx/...` branch.
- Before editing a path outside your lease, call `declare_files` with that path or glob.
- Call `check_conflicts` before each batch of commits and before finishing. If it reports an overlap or conflict, read who else is working there and adapt; resolve conflicts on your branch, never on `main`.
- When you change a shared interface (module exports, RemoteEvent or RemoteFunction names, a database schema, an API route), call `record_contract_change`.
- Use `log_progress` for a one-line status the team can see.
- Finish with `request_merge`. Never commit or push to `main` directly.
<!-- END:orchestratr -->
