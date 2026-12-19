# Phase 0 spikes

Throwaway probes. Each one has an ADR in `docs/adr/`, and results land in `spikes/results/`.
Run from `ai-clipper/`. All but the WI plugin load were run headless on 2026-12-19; see the ADRs.

| Spike | Script | Needs | Status |
|---|---|---|---|
| (a) Resolve from external Python | `resolve_probe.py` | Resolve open | **measured** (Studio 21.0.3, headless) |
| (a) Workflow Integration hello world | `a_wi_hello/install.sh` | Resolve GUI, admin | written; loads in M2.3 |
| (b) In/Out + markers, IR mapping | `resolve_probe.py`, `--read-current` | Resolve open | **measured** (manual-trim check in Phase 6) |
| (c) animated zoom, pre-render | `c_zoom/prerender_zoom.py` | ffmpeg | **measured** |
| (c) zoom, native (static + Fusion) | `resolve_probe.py`, `resolve_render_check.py` | Resolve open | **measured** (rendered) |
| (d) caption cards | `d_captions/render_cards.py` | ffmpeg, Pillow | **measured** |
| (d) caption placement in Resolve | `resolve_probe.py --captions DIR` | Resolve open | **measured** (rendered) |
| (e) Apple on-device model | `e_apple_fm/probe.py` | community wheel (Xcode 26 for official SDK) | **measured** |
| (f) MLX VLM | `f_mlx_vlm/probe.py` | ~1.6 GB model download | **measured** |
| (g) capabilities.json | `g_capabilities/probe.py` | nothing | **done** |

## Your checkpoint run (about 10 minutes)

```sh
cd ai-clipper

# 1. Render caption cards to place in Resolve
uv run --with pillow python spikes/d_captions/render_cards.py /tmp/ca_caps 40 --band --jobs 8

# 2. Open DaVinci Resolve (it creates its own 'content-automator-spike-…' project; yours are untouched)
uv run python spikes/resolve_probe.py --create-project --captions /tmp/ca_caps --out spikes/results/resolve_probe.json
#    optional, slow: add --run-ai to try DetectSceneCuts / CreateSubtitlesFromAudio / SmartReframe

# 3. In that project: set In/Out on the CA_spike timeline, add a duration marker with a note, then
uv run python spikes/resolve_probe.py --read-current --out spikes/results/resolve_read_current.json
#    Also trim one V1 clip by hand and run --read-current again (tests what survives manual edits).
#    Look at the clip with the Fusion zoom and the yellow captions on V4: do they look right?

# 4. Capabilities with Resolve running
uv run python spikes/g_capabilities/probe.py --out spikes/results/capabilities.json

# 5. Workflow Integration plugin (Studio only; asks for your password)
spikes/a_wi_hello/install.sh      # restart Resolve, then Workspace › Workflow Integrations
python3 -m http.server 8765 --bind 127.0.0.1   # then click "Probe Resolve" and "Ping engine"
```
