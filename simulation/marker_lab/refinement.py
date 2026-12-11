"""Paired holdout experiment: IPPE vs IPPE + LM, with the same OSIP rule."""

import argparse
import json
import sys
from collections import Counter
from importlib.metadata import version
from pathlib import Path
from typing import Any

from boundary import CASES, NOISE_PX, REPEATS, SEEDS, TILTS, run_seed
from run import HERE, digest, write_json

HOLDOUT = (1201, 1207, 1213, 1217, 1223, 1229, 1231, 1237)
FIELDS = ("tp", "tn", "fp", "fn", "lost", "recovered")


def paired(before: list[dict], after: list[dict]) -> dict[str, Counter]:
    by_case = {case: Counter(dict.fromkeys(FIELDS, 0)) for case in CASES}
    seen = set()
    for a, b in zip(before, after, strict=True):
        if a["id"] in seen or any(a[k] != b[k] for k in ("id", "case", "tilt_deg")):
            raise ValueError("unpaired or repeated frame")
        seen.add(a["id"])
        counts = by_case[a["case"]]
        old, new = a["outcome"], b["outcome"]
        allowed = ("tp", "fn") if CASES[a["case"]][2] == "conflict" else ("tn", "fp")
        if old not in allowed or new not in allowed:
            raise ValueError("outcome does not match injected fault")
        counts[new] += 1
        counts["lost"] += old == "tp" and new == "fn"
        counts["recovered"] += old == "fn" and new == "tp"
    return by_case


def evaluate(folder: Path, seeds: tuple[int, ...]) -> dict[str, Any]:
    folder.mkdir(parents=True, exist_ok=False)
    baseline = {case: Counter() for case in CASES}
    candidate = {case: Counter() for case in CASES}
    runs = []
    for seed in seeds:
        base_dir, lm_dir = (folder / f"{seed}-{arm}" for arm in ("ippe", "lm"))
        base = run_seed(base_dir, seed)
        lm = run_seed(lm_dir, seed, refine_lm=True)
        if base["pixel_sha256"] != lm["pixel_sha256"]:
            raise ValueError("different source pixels between arms")
        changes = paired(*(json.loads((d / "pairs.json").read_bytes()) for d in (base_dir, lm_dir)))
        for case in CASES:
            baseline[case].update(base["by_case"][case])
            candidate[case].update(changes[case])
        runs.append({"baseline": base, "candidate": lm, "paired_by_case": changes})
    neg, pos = "4.9deg", "5.1deg"
    improved = candidate[neg]["fp"] < baseline[neg]["fp"]
    report = {
        "version": "marker-refinement/1",
        "seeds": seeds,
        "tilts_deg": TILTS,
        "repeats_per_cell": REPEATS,
        "pixel_noise_sigma": NOISE_PX,
        "cases": CASES,
        "baseline_by_case": baseline,
        "candidate_by_case": candidate,
        "fewer_fp_without_more_fn": improved and candidate[pos]["fn"] <= baseline[pos]["fn"],
        "fewer_fp_without_new_misses": improved and candidate[pos]["lost"] == 0,
        "versions": {p: version(p) for p in ("opencv-python-headless", "mujoco-core", "numpy")},
        "sources": {
            name: digest((HERE / name).read_bytes())
            for name in ("refinement.py", "boundary.py", "run.py", "scene.xml", "requirements.lock")
        },
        "runs": runs,
    }
    write_json(folder / "report.json", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("development", "holdout"), required=True)
    parser.add_argument("--output", type=Path, required=True, help="new experiment directory")
    args = parser.parse_args()
    try:
        report = evaluate(args.output, HOLDOUT if args.split == "holdout" else SEEDS)
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps({k: v for k, v in report.items() if k != "runs"}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
