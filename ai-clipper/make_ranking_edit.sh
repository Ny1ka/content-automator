#!/usr/bin/env bash
# One command from a finished transcript to a decision.json Resolve can run.
#
#   ./make_ranking_edit.sh [extra flags passed to build_keep_ranges_cli]
#
# Everything here just calls the existing CLIs in order — nothing new happens
# in this file, it only saves you typing four commands and re-deriving the
# duration. Every step is cached, so re-running after a tweak is cheap.
#
# Examples:
#   ./make_ranking_edit.sh                      # as specified: beats kept in full
#   ./make_ranking_edit.sh --dead-air-gap 10    # also cut dead stretches over 10s
#   ./make_ranking_edit.sh --tighten-pad 0.15   # looser pacing (0.3s pauses)
set -euo pipefail
cd "$(dirname "$0")"

VOD="${VOD:-eval/vods/RANKING STREAMERS(pre-edit).mp4}"
TRANSCRIPT="${TRANSCRIPT:-eval/cache/ranking_streamers_transcript.json}"
OUT_DIR="${OUT_DIR:-eval/decisions}"
TOPIC="${TOPIC:-Nyika and Devin rank streamers into tiers on stream, debating and defending each placement. The video is the ranking itself: who the streamers are, stories and opinions about them, where they land, and the arguments over it.}"
PY="${PY:-.venv/bin/python}"

mkdir -p "$OUT_DIR"
[ -f "$TRANSCRIPT" ] || { echo "No transcript at $TRANSCRIPT — run transcribe_cli first." >&2; exit 1; }

DUR=$("$PY" -c "import json,sys;print(json.load(open(sys.argv[1]))['duration'])" "$TRANSCRIPT")
echo "=== VOD is ${DUR}s ($(printf '%.0f' "$(echo "$DUR/60" | bc -l)")min) ==="

echo
echo "=== 1/3  pause tightening (mechanical, no LLM) ==="
"$PY" -m cli.build_keep_ranges_cli "$VOD" "$TRANSCRIPT" 0 "$DUR" \
    "$OUT_DIR/ranking_keep_ranges.json" --pause-mode tighten "$@"

echo
echo "=== 2/3  off-topic detection (Mode D) ==="
# Per-window cached: if this dies on a transient API error, just re-run.
"$PY" -m cli.analyze_cli "$TRANSCRIPT" d \
    --out "$OUT_DIR/ranking_offtopic.json" --topic "$TOPIC"

echo
echo "=== 3/3  merge into one decision + report + Resolve pointer ==="
"$PY" -m cli.build_decision_cli "$TRANSCRIPT" \
    "$OUT_DIR/ranking_keep_ranges.json" \
    "$OUT_DIR/ranking_decision.json" \
    --offtopic-json "$OUT_DIR/ranking_offtopic.json"

echo
echo "Done. In Resolve: open a project, then Workspace > Scripts > Edit > 01_cut_segments"
echo "Report: $OUT_DIR/ranking_decision_report.md"
