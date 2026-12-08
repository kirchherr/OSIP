"""Command-line handoff for a local design-partner comparison."""

import argparse
import sys
from pathlib import Path

import httpx

from omnisense_pilot_study.study import _write, freeze, prepare, replay, score


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("prepare", "freeze", "replay", "score"):
        sub = commands.add_parser(name)
        sub.add_argument("folder", type=Path, help="Local directory containing capture.jsonl")
        if name == "freeze":
            sub.add_argument("--osip-version", required=True)
            sub.add_argument("--baseline-version", required=True)
            sub.add_argument("--timeout-s", type=int, required=True)
        if name in {"replay", "score"}:
            sub.add_argument("--seal", required=True, help="SHA-256 recorded at freeze")
    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            prepare(args.folder)
            print("Created labels.json. Annotate before running either tool.")
        elif args.command == "freeze":
            print(freeze(args.folder, args.osip_version, args.baseline_version, args.timeout_s))
        elif args.command == "replay":
            replay(args.folder, args.seal)
            print("Created osip-responses.jsonl and replay.json.")
        else:
            report = score(args.folder, args.seal)
            _write(args.folder / "report.json", report)
            print(f"Scored {report['scored']}/{report['frames']} frames.")
            for arm, metrics in report["tools"].items():
                print(
                    f"{arm}: FP={metrics['fp']} FN={metrics['fn']} "
                    f"incorrect diagnoses={metrics['incorrect_diagnoses']} "
                    f"timeouts={metrics['timeouts']}"
                )
            print(
                "Median paired baseline minus OSIP (s): "
                f"{report['median_paired_seconds_saved']} ({report['correct_pairs']} pairs)"
            )
    except (ValueError, OSError, httpx.HTTPError) as exc:
        print(f"Comparison failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
