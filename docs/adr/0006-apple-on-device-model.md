# ADR 0006: Apple on-device model from Python (spike e, Tier 1)

- Status: **accepted** (measured 2026-12-19). The binding choice is temporary until Xcode 26.
- Probe: `ai-clipper/spikes/e_apple_fm/probe.py`. Result: `spikes/results/apple_fm_probe.json`

## Evidence

- The official `apple-fm-sdk` 0.2.3 (Apache-2.0) won't build here: *"Xcode version 15.4 found, but version
  26.0 or higher is required."*
- The community `apple-foundation-models` 0.2.2 (MIT, prebuilt macOS 26 wheel) works.
  **Apple Intelligence is available** on this Mac. Context is 4,096 tokens per session.
- Same clip-candidate input, two formulations, 5 runs each:

| Formulation | Median latency | Valid | Consistency | Quality |
|---|---|---|---|---|
| Free-form numbers (model writes start/end offsets) | 1.1–1.3 s | 3–4/5 | type flips funny↔informational | **misreads "1:12:04" as 12.04 s**; proposes a 0.37 s clip |
| **Pick from code-prepared options** (enum A/B/C + type), temperature 0 | **0.85 s** | **5/5** | identical every run (B, funny) | sensible pick (setup + reveal + laugh) |

## Decision

- Tier 1 = the Apple on-device model, via the community binding now and `apple-fm-sdk` once Xcode 26 is
  installed. Both sit behind one `ai/tier1_apple.py` adapter.
- **Every Tier 1 task is a choice over code-prepared options** (enums, ids, option letters) at temperature 0.
  Numbers (times, sizes) come from code, never from the model. That is the spec's "AI does the least work"
  rule, and the measurements show it's also what makes this model reliable.
- Free text (hook, title, search query) is allowed but length-capped, and validated by code.
- Inputs stay ≤ 3,000 tokens. The router counts before calling and falls back to Tier 0.
