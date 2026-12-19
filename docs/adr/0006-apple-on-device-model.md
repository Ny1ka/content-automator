# ADR 0006: Apple on-device model from Python (spike e, Tier 1)

- Status: **blocked on two approvals**. See "Ask Nyika".
- Date: 2026-12-19 · Probe: `ai-clipper/spikes/e_apple_fm/probe.py`

## Evidence

- `FoundationModels.framework` is on the OS (macOS 26.5.2, M3 Pro, a supported Mac).
- **Official `apple-fm-sdk` 0.2.3** (Apache-2.0, from Apple's GitHub) ships as source only and builds a
  Swift extension. On this Mac the build fails with *"Xcode version 15.4 found, but version 26.0 or
  higher is required."* A small Swift helper CLI has the same requirement (the SDK is 14.5).
- **Community `apple-foundation-models` 0.2.2** (MIT, github.com/btucker) has prebuilt
  `macosx_26_0` wheels, JSON-schema/pydantic structured output, and a documented **4,096-token
  context per session** (instructions + prompt + output). That confirms the spec's ≤ 3k-token
  input budget. Running its prebuilt binary was held for Nyika's approval, so availability, latency
  and schema validity are **unmeasured**.
- The probe runs a real router task (classify a clip candidate; boundaries, hook, title) N times,
  validates every output, and tries the official SDK first.

## Decision (proposed)

- Tier 1 uses the **official `apple-fm-sdk`** once Xcode 26 is installed (Apple-maintained, Apache-2.0).
  The community binding is acceptable only as a measured stop-gap.
- Prompts are written for ≤ 3,000 input tokens, leaving ≥ 1k for output. The router counts tokens
  before calling and falls back to Tier 0 rather than truncating.

## Ask Nyika

1. Install **Xcode 26** (free from the App Store, ~3 GB download) so the official SDK can build. Or
2. approve running the probe with the community wheel now:
   `uv venv /tmp/fm -p 3.13 && uv pip install -p /tmp/fm/bin/python apple-foundation-models pydantic && /tmp/fm/bin/python -I spikes/e_apple_fm/probe.py 5`
3. Confirm Apple Intelligence is turned on (System Settings › Apple Intelligence & Siri).
