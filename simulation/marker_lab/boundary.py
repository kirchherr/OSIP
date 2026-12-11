"""Fixed, simulation-only pose tolerance experiment; no profile tuning."""

import argparse
import hashlib
import io
import json
import math
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

import mujoco as mj
import numpy as np
from fastapi.testclient import TestClient
from omnisense_gateway.app import PerceptIngestResponse
from omnisense_gateway.pilot_review import review_trace
from omnisense_gateway.robotics_pilot import create_pilot
from omnisense_pilot_study.contracts import Labels
from omnisense_sim import SimulatedClock
from run import HERE, SCENE, descriptors, digest, estimate, pose_packet, write_json

VERSION = "marker-boundary/1"
SEEDS = (613, 947)
TILTS = (6, 25, 40)
REPEATS = 8
NOISE_PX = 0.18
# (injected world-x offset in metres, marker-local yaw in degrees, reference).
# Fixed independently of estimated poses, runtime thresholds and replay output.
CASES = {
    "control": (0.0, 0.0, "no_conflict"),
    "49mm": (0.049, 0.0, "no_conflict"),
    "51mm": (0.051, 0.0, "conflict"),
    "4.9deg": (0.0, 4.9, "no_conflict"),
    "5.1deg": (0.0, 5.1, "conflict"),
}


def scene(tilt: int) -> mj.MjModel:
    root = ET.parse(SCENE).getroot()  # noqa: S314 - fixed MJCF bundled with this image, no user XML
    marker = root.find(".//body[@name='pilot_marker']")
    if marker is None:
        raise ValueError("missing marker body")
    marker.set("euler", f"{tilt} 0 0")
    return mj.MjModel.from_xml_string(ET.tostring(root, encoding="unicode"))


def local_yaw(quat: list[float], degrees: float) -> list[float]:
    half = math.radians(degrees) / 2
    result = np.empty(4)
    mj.mju_mulQuat(result, np.roll(quat, 1), np.array([math.cos(half), 0, 0, math.sin(half)]))
    return np.roll(result, -1).tolist()


def generate_boundary(
    seed: int,
    *,
    noise_px: float | tuple[float, float] = NOISE_PX,
    tilts: tuple[int, ...] = TILTS,
    refine_lm: bool = False,
    record_pixels: Callable[[bytes], None] | None = None,
) -> tuple[bytes, Labels, list[dict[str, Any]]]:
    rng = np.random.default_rng(seed)
    clock = SimulatedClock()
    records = descriptors()
    frames = []
    labels = {}
    models = {tilt: scene(tilt) for tilt in tilts}
    states = {tilt: mj.MjData(model) for tilt, model in models.items()}
    for data in states.values():
        data.qpos[0] = 0.08
    schedule = [(tilt, case) for tilt in tilts for case in CASES] * REPEATS
    rng.shuffle(schedule)
    for i, (tilt, case) in enumerate(schedule):
        model, data = models[tilt], states[tilt]
        mj.mj_step(model, data, nstep=40)
        mj.mj_forward(model, data)
        offset, yaw, truth = CASES[case]
        poses = []
        for cam in "ab":
            xyz, quat = estimate(
                model,
                data,
                cam,
                rng,
                noise_px,
                offset if cam == "b" else 0,
                refine_lm=refine_lm,
                record_pixels=record_pixels,
            )
            if cam == "b":
                quat = local_yaw(quat, yaw)
            poses.append((xyz, quat))
            key = f"p{i:04d}_{cam}"
            records.append(pose_packet(clock, i * 80, 2 if cam == "a" else 5, cam, key, xyz, quat))
            labels[key] = "exclude" if cam == "a" else truth
        (xa, qa), (xb, qb) = poses
        frames.append(
            {
                "id": f"p{i:04d}_b",
                "tilt_deg": tilt,
                "case": case,
                "estimated_separation_m": math.dist(xa, xb),
                "estimated_separation_deg": math.degrees(
                    2 * math.acos(min(1.0, abs(np.dot(qa, qb))))
                ),
            }
        )
    raw = "".join(json.dumps(row, allow_nan=False) + "\n" for row in records).encode()
    return (
        raw,
        Labels(version="robotics-comparison/1", capture_sha256=digest(raw), frames=labels),
        frames,
    )


def run_seed(
    folder: Path,
    seed: int,
    *,
    refine_lm: bool = False,
    noise_px: float | tuple[float, float] = NOISE_PX,
    tilts: tuple[int, ...] = TILTS,
    pixel_sink: Callable[[bytes], None] | None = None,
) -> dict[str, Any]:
    pixels = hashlib.sha256()

    def remember(raw_pixels: bytes) -> None:
        pixels.update(raw_pixels)
        if pixel_sink is not None:
            pixel_sink(raw_pixels)

    raw, labels, frames = generate_boundary(
        seed, refine_lm=refine_lm, record_pixels=remember, noise_px=noise_px, tilts=tilts
    )
    output = io.StringIO()
    with TestClient(create_pilot()) as client:
        review_trace(client, io.StringIO(raw.decode()), output)
    counts = {case: Counter(tp=0, tn=0, fp=0, fn=0) for case in CASES}
    lookup = {frame["id"]: frame for frame in frames}
    for (key, truth), line in zip(
        labels.frames.items(), output.getvalue().splitlines(), strict=True
    ):
        response = PerceptIngestResponse.model_validate_json(line)
        if response.percept_id != key or response.action_proposals:
            raise ValueError("unexpected response identity or proposals")
        events = [e.label for e in response.context.events]
        if events not in (["context.marker_pose_observed"], ["context.marker_pose_conflict"]):
            raise ValueError(f"{key}: expected one marker event")
        alert = events == ["context.marker_pose_conflict"]
        if truth == "exclude":
            if alert:
                raise ValueError(f"{key}: single-observation conflict")
            continue
        outcome = ("tp" if alert else "fn") if truth == "conflict" else ("fp" if alert else "tn")
        lookup[key]["outcome"] = outcome
        counts[lookup[key]["case"]][outcome] += 1
    folder.mkdir()
    (folder / "capture.jsonl").write_bytes(raw)
    write_json(folder / "labels.json", labels.model_dump())
    write_json(folder / "pairs.json", frames)
    (folder / "simulation-responses.jsonl").write_bytes(output.getvalue().encode())
    return {
        "seed": seed,
        "pairs": len(frames),
        "pixel_sha256": pixels.hexdigest(),
        "by_case": counts,
        "files": {p.name: digest(p.read_bytes()) for p in sorted(folder.iterdir())},
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("/output/boundary-v1"),
        help="new directory for both captures and report",
    )
    folder = parser.parse_args().output
    try:
        folder.mkdir(parents=True, exist_ok=False)
        report = {
            "version": VERSION,
            "seeds": SEEDS,
            "marker_tilt_deg": TILTS,
            "repeats_per_cell": REPEATS,
            "pixel_noise_sigma": NOISE_PX,
            "cases": CASES,
            "sources": {
                name: digest((HERE / name).read_bytes())
                for name in ("boundary.py", "run.py", "scene.xml", "requirements.lock")
            },
            "runs": [run_seed(folder / f"seed-{seed}", seed) for seed in SEEDS],
        }
        write_json(folder / "report.json", report)
        print(json.dumps(report, indent=2))
        return 0
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
