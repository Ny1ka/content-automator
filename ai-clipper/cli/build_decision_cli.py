"""Merge a keep_ranges decision with Mode D off-topic ranges into the final
decision.json that 01_cut_segments.py consumes, plus a markdown edit report.

    python -m cli.build_decision_cli <transcript_json> <keep_ranges_json> <output_decision_json> \
        [--offtopic-json FILE] [--report FILE] [--no-markers]

The output covers the full VOD (0 -> duration) as long as the keep_ranges file
does — pass `0 <duration>` to build_keep_ranges_cli and this stays true.

Writes the output path to execution/resolve_scripts/decision_path.txt as well,
which is where 01_cut_segments.py looks by default — so the Resolve script
never needs hand-editing between runs.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cutting.decision import JOIN_PAD, MAX_SNAP, build_decision, format_report  # noqa: E402

POINTER_FILE = Path(__file__).resolve().parent.parent / "execution" / "resolve_scripts" / "decision_path.txt"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("transcript_json", help="transcript from transcribe_cli (needed for word edges + duration)")
    parser.add_argument("keep_ranges_json", help="output of build_keep_ranges_cli")
    parser.add_argument("output_json", help="where to write the merged decision")
    parser.add_argument("--offtopic-json", help="output of `analyze_cli <transcript> d --topic ...`; omit to merge nothing and just normalize")
    parser.add_argument("--report", help="write the markdown report here (default: alongside output_json as *_report.md)")
    parser.add_argument("--join-pad", type=float, default=JOIN_PAD, help=f"air left each side of an off-topic join (default {JOIN_PAD})")
    parser.add_argument("--max-snap", type=float, default=MAX_SNAP, help=f"furthest a model boundary may travel when snapped to word edges (default {MAX_SNAP})")
    parser.add_argument("--no-markers", action="store_true", help="skip timeline markers in the output")
    parser.add_argument("--no-pointer", action="store_true", help="don't update execution/resolve_scripts/decision_path.txt")
    args = parser.parse_args()

    transcript = json.loads(Path(args.transcript_json).read_text())
    keep_result = json.loads(Path(args.keep_ranges_json).read_text())

    offtopic_ranges = []
    if args.offtopic_json:
        offtopic_ranges = json.loads(Path(args.offtopic_json).read_text()).get("ranges", [])

    decision = build_decision(
        keep_result,
        offtopic_ranges,
        transcript["segments"],
        duration=transcript["duration"],
        join_pad=args.join_pad,
        max_snap=args.max_snap,
        markers=not args.no_markers,
        offtopic_ran=bool(args.offtopic_json),
    )

    out_path = Path(args.output_json)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(decision, indent=2))

    report_path = Path(args.report) if args.report else out_path.with_name(out_path.stem + "_report.md")
    report_path.write_text(format_report(decision))

    rep = decision["report"]
    print(f"[build_decision_cli] wrote {out_path}")
    print(f"[build_decision_cli] wrote {report_path}")
    print(
        f"[build_decision_cli] {rep['source_duration_sec'] / 60:.1f}min source -> "
        f"{rep['final_duration_sec'] / 60:.1f}min final "
        f"({rep['keep_range_count']} keep ranges, {len(decision['markers'])} markers)"
    )
    print(
        f"[build_decision_cli] {rep['pause_trims']} pause trims (-{rep['pause_removed_sec'] / 60:.1f}min), "
        f"{rep['offtopic_cut_count']} off-topic cuts (-{rep['offtopic_removed_sec'] / 60:.1f}min), "
        f"{rep['review_count']} ranges flagged for review"
    )

    if not args.no_pointer:
        POINTER_FILE.parent.mkdir(parents=True, exist_ok=True)
        POINTER_FILE.write_text(str(out_path.resolve()) + "\n")
        print(f"[build_decision_cli] pointed the Resolve script at it via {POINTER_FILE}")


if __name__ == "__main__":
    main()
