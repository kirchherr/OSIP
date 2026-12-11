"""Paired pose perturbations and CPU microbenchmark, offline only."""

import argparse
import json
import platform
from collections import Counter
from importlib.metadata import version
from pathlib import Path
from time import perf_counter_ns

import cv2
import numpy as np
from boundary import CASES, REPEATS, run_seed, scene
from refinement import paired
from run import HERE, digest, marker_geometry, solve_marker, write_json

ANGLES = (-18, 2, 55)
SEEDS = (2053, 2063, 2069, 2081)
SIGMAS = {"low": (0.08, 0.08), "high": (0.5, 0.5), "directional": (0.12, 0.60)}
ROUNDS = 6


def quantiles(ns: np.ndarray) -> dict:
    return dict(
        zip(("p50", "p95", "p99"), (np.percentile(ns, [50, 95, 99]) / 1000).tolist(), strict=True)
    )


def time_solves(pixel_rows: list[bytes], folder: Path) -> dict:
    # All scenes share marker geometry and intrinsics; the image points carry the viewpoint.
    model = scene(ANGLES[0])
    geometry = [marker_geometry(model, cam) for cam in "ab"]
    points = [np.frombuffer(raw, dtype="<f8").reshape(4, 2) for raw in pixel_rows]
    samples = np.zeros((ROUNDS, len(points), 2), dtype=np.int64)
    if not points or len(points) % 2:
        raise ValueError("expected complete pairs of images")
    for i in range(128):
        j = i % len(points)
        corners, k = geometry[j % 2]
        for lm in (False, True):
            solve_marker(corners, points[j], k, lm)
    rng = np.random.default_rng(42)
    for repeat in range(ROUNDS):
        for j in rng.permutation(len(points)):
            corners, k = geometry[j % 2]
            image = points[j]
            for arm in (0, 1) if (repeat + j) % 2 == 0 else (1, 0):
                start = perf_counter_ns()
                solve_marker(corners, image, k, bool(arm))
                samples[repeat, j, arm] = perf_counter_ns() - start
    path = folder / "latency-ns.npy"
    np.save(path, samples, allow_pickle=False)
    base, lm = samples[:, :, 0], samples[:, :, 1]
    cpu = next(
        (
            s.split(":", 1)[1].strip()
            for s in Path("/proc/cpuinfo").read_text().splitlines()
            if s.startswith("model name")
        ),
        "unknown",
    )
    return {
        "unit": "us per one-camera solve",
        "clock": "perf_counter_ns",
        "opencv_threads": cv2.getNumThreads(),
        "cpu": cpu,
        "platform": platform.platform(),
        "rounds": ROUNDS,
        "warmup_per_arm": 128,
        "observations": len(points),
        "samples_per_arm": base.size,
        "raw_sha256": digest(path.read_bytes()),
        "baseline": quantiles(base),
        "refined": quantiles(lm),
        "paired_delta": quantiles(lm - base),
        "round_delta_p50_us": [quantiles(row)["p50"] for row in lm - base],
    }


def compare(before: list, after: list, seed: int, noise: str, cells: dict, flips: list) -> None:
    paired(before, after)  # Reject misaligned pairs and inconsistent ground truth.
    for a, b in zip(before, after, strict=True):
        old, new = a["outcome"], b["outcome"]
        counts = cells.setdefault(f"{noise}/{a['tilt_deg']}/{a['case']}", Counter())
        counts["pairs"] += 1
        counts[f"base_{old}"] += 1
        counts[f"lm_{new}"] += 1
        if old != new:
            flips.append(
                {
                    "noise": noise,
                    "seed": seed,
                    "id": a["id"],
                    "tilt_deg": a["tilt_deg"],
                    "case": a["case"],
                    "before": old,
                    "after": new,
                    "base_deg": a["estimated_separation_deg"],
                    "lm_deg": b["estimated_separation_deg"],
                    "base_m": a["estimated_separation_m"],
                    "lm_m": b["estimated_separation_m"],
                }
            )


def experiment(folder: Path) -> dict:
    folder.mkdir(parents=True, exist_ok=False)
    cv2.setNumThreads(1)
    pixel_rows, flips, runs = [], [], []
    cells = {}
    for noise, sigma in SIGMAS.items():
        for seed in SEEDS:
            dirs = [folder / f"{noise}-{seed}-{arm}" for arm in ("ippe", "lm")]
            cuts = [
                run_seed(
                    d,
                    seed,
                    refine_lm=bool(i),
                    tilts=ANGLES,
                    noise_px=sigma,
                    pixel_sink=None if i else pixel_rows.append,
                )
                for i, d in enumerate(dirs)
            ]
            if cuts[0]["pixel_sha256"] != cuts[1]["pixel_sha256"]:
                raise ValueError("paired arms saw different pixels")
            before, after = [json.loads((d / "pairs.json").read_bytes()) for d in dirs]
            compare(before, after, seed, noise, cells, flips)
            runs.append({"noise": noise, "seed": seed, "base": cuts[0], "lm": cuts[1]})
    write_json(folder / "changed-verdicts.json", flips)
    report = {
        "version": "marker-refinement-stress/1",
        "seeds": SEEDS,
        "relative_marker_tilt_deg": ANGLES,
        "sigmas_xy_px": SIGMAS,
        "cases": CASES,
        "repeats_per_cell": REPEATS,
        "cells": cells,
        "flips_sha256": digest((folder / "changed-verdicts.json").read_bytes()),
        "lost": sum(row["before"] == "tp" for row in flips),
        "recovered": sum(row["before"] == "fn" for row in flips),
        "pairs": sum(c["pairs"] for c in cells.values()),
        "timing": time_solves(pixel_rows, folder),
        "versions": {p: version(p) for p in ("opencv-python-headless", "mujoco-core", "numpy")},
        "sources": {
            name: digest((HERE / name).read_bytes())
            for name in (
                "stress.py",
                "refinement.py",
                "boundary.py",
                "run.py",
                "scene.xml",
                "requirements.lock",
            )
        },
        "runs": runs,
    }
    write_json(folder / "report.json", report)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="new directory")
    try:
        report = experiment(parser.parse_args().output)
    except (OSError, ValueError) as exc:
        parser.exit(2, f"{exc}\n")
    print(
        json.dumps({key: report[key] for key in ("pairs", "lost", "recovered", "timing")}, indent=2)
    )


if __name__ == "__main__":
    main()
