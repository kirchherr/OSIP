"""Headless, observation-only sensor simulation for the OSIP marker pilot."""

import argparse
import hashlib
import io
import json
import math
import platform
import sys
from collections import Counter
from collections.abc import Callable
from importlib.metadata import version
from pathlib import Path
from statistics import mean
from typing import Any

import cv2
import mujoco as mj
import numpy as np
from fastapi.testclient import TestClient
from omnisense_gateway.app import PerceptIngestResponse
from omnisense_gateway.pilot_review import review_trace
from omnisense_gateway.robotics_pilot import create_pilot
from omnisense_osip import LatencyProfile, ModelCapabilityDescriptor
from omnisense_pilot_study.contracts import Labels
from omnisense_sim import SimulatedClock

HERE = Path(__file__).resolve().parent
SCENE = HERE / "scene.xml"
CASES = ("nominal", "extrinsic_bias", "late", "dropout", "common_bias")
CLAIM = "robotics.marker.pose"
TTL_MS = 40


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def write_json(path: Path, obj: Any) -> None:
    path.write_text(json.dumps(obj, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def marker_geometry(model: mj.MjModel, cam: str):
    camera = model.camera(cam)
    width, height = model.cam_resolution[camera.id]
    focal = height / (2 * math.tan(math.radians(float(camera.fovy[0])) / 2))
    intrinsics = np.array([[focal, 0, width / 2], [0, focal, height / 2], [0, 0, 1.0]])
    corners = np.array([model.site(f"c{i}").pos for i in range(4)])
    return corners, intrinsics


def solve_marker(corners: np.ndarray, pixels: np.ndarray, intrinsics: np.ndarray, refine_lm: bool):
    ok, rvec, tvec = cv2.solvePnP(corners, pixels, intrinsics, None, flags=cv2.SOLVEPNP_IPPE_SQUARE)
    if not ok or tvec[2, 0] <= 0:
        raise ValueError("no positive-depth marker pose")
    if refine_lm:
        rvec, tvec = cv2.solvePnPRefineLM(corners, pixels, intrinsics, None, rvec, tvec)
        if not (np.isfinite(rvec).all() and np.isfinite(tvec).all() and tvec[2, 0] > 0):
            raise ValueError("invalid refined marker pose")
    return rvec, tvec


def estimate(
    model: mj.MjModel,
    data: mj.MjData,
    cam: str,
    rng: np.random.Generator,
    noise_px: float | tuple[float, float],
    map_bias_m: float,
    *,
    refine_lm: bool = False,
    record_pixels: Callable[[bytes], None] | None = None,
) -> tuple[list[float], list[float]]:
    width, height = model.cam_resolution[model.camera(cam).id]
    corners, intrinsics = marker_geometry(model, cam)
    pixels = np.array([data.sensor(f"{cam}{i}").data.copy() for i in range(4)])
    # camprojection also projects points behind the camera. They are not observations.
    world_from_gl = data.camera(cam).xmat.reshape(3, 3)
    origin = data.camera(cam).xpos
    if any((data.site(f"c{i}").xpos - origin) @ world_from_gl[:, 2] >= 0 for i in range(4)):
        raise ValueError("marker behind camera in reference scene")
    pixels += rng.normal(0, noise_px, size=pixels.shape)
    if np.any(pixels < 0) or np.any(pixels >= [width, height]):
        raise ValueError("marker outside camera image in reference scene")
    if record_pixels is not None:
        record_pixels(pixels.astype("<f8").tobytes())
    rvec, tvec = solve_marker(corners, pixels, intrinsics, refine_lm)
    world_from_cv = world_from_gl @ np.diag([1.0, -1.0, -1.0])
    xyz = origin + world_from_cv @ tvec.ravel() + [map_bias_m, 0, 0]
    rot = world_from_cv @ cv2.Rodrigues(rvec)[0]
    wxyz = np.zeros(4)
    mj.mju_mat2Quat(wxyz, rot.ravel())
    return xyz.tolist(), np.roll(wxyz, -1).tolist()


def descriptors() -> list[dict[str, Any]]:
    return [
        ModelCapabilityDescriptor(
            model_id=f"sim.pose_{cam}",
            display_name=f"Simulated camera {cam}",
            version="0.1.0",
            modalities=["pose"],
            outputs=[CLAIM],
            spatial_reference="map",
            latency_profile=LatencyProfile(p50_ms=4, p95_ms=65, max_budget_ms=70),
            confidence_calibrated=False,
        ).model_dump(mode="json", exclude_none=True)
        for cam in "ab"
    ]


def pose_packet(
    clock: SimulatedClock,
    at: int,
    delay: int,
    cam: str,
    key: str,
    xyz: list[float],
    quat: list[float],
) -> dict[str, Any]:
    return {
        "type": "percept.packet",
        "id": key,
        "source_model": f"sim.pose_{cam}",
        "modality": "pose",
        "timestamp": clock.datetime_at(at).isoformat(),
        "received_at": clock.datetime_at(at + delay).isoformat(),
        "latency_ms": delay,
        "valid_for_ms": TTL_MS,
        "location": {"room": "sim_cell"},
        "quality": {"status": "usable"},
        "claims": [
            {
                "label": CLAIM,
                "confidence": 0.9,
                "uncertainty": {"confidence": 0.9},
                "value": {
                    "frame_id": "map",
                    "child_frame_id": "pilot_marker",
                    "position_m": xyz,
                    "orientation_xyzw": quat,
                },
            }
        ],
    }


def generate(seed: int, cycles: int) -> tuple[str, dict[str, Any], dict[str, str]]:
    if not 0 <= seed <= 2**32 - 1 or not 5 <= cycles <= 250:
        raise ValueError("seed must be uint32 and cycles must be between 5 and 250")
    rng = np.random.default_rng(seed)
    model = mj.MjModel.from_xml_path(str(SCENE))
    data = mj.MjData(model)
    clock = SimulatedClock()
    initial_x = float(rng.uniform(0.03, 0.10))
    data.qpos[0] = initial_x
    sigma = float(rng.uniform(0.08, 0.22))
    bias = float(rng.uniform(0.08, 0.12))
    modes = (list(CASES) * ((cycles + 4) // 5))[:cycles]
    rng.shuffle(modes)
    records = descriptors()
    truth: list[dict[str, Any]] = []
    labels = {}
    for cycle, mode in enumerate(modes):
        if cycle:
            mj.mj_step(model, data, nstep=40)
        mj.mj_forward(model, data)
        at = round(data.time * 1000)
        for cam in "ab":
            key = f"p{cycle:04d}_{cam}"
            row: dict[str, Any] = {
                "id": key,
                "case": mode,
                "sample_ms": at,
                "carriage_x_m": float(data.qpos[0]),
                "marker_position_m": data.body("pilot_marker").xpos.tolist(),
                "marker_orientation_xyzw": np.roll(data.body("pilot_marker").xquat, -1).tolist(),
            }
            truth.append(row)
            if mode == "dropout" and cam == "b":
                row["delivered"] = False
                continue
            offset = (
                bias if mode == "common_bias" or (mode == "extrinsic_bias" and cam == "b") else 0
            )
            xyz, quat = estimate(model, data, cam, rng, sigma, offset)
            delay = int(rng.integers(1, 4) if cam == "a" else rng.integers(4, 8))
            if cam == "b" and mode == "late":
                delay += 55
            # Fault schedule is the oracle, not the OSIP detector or its thresholds.
            labels[key] = "conflict" if mode == "extrinsic_bias" and cam == "b" else "no_conflict"
            row.update(
                delivered=True,
                arrival_ms=at + delay,
                extrinsic_bias_m=offset,
                position_error_m=math.dist(xyz, row["marker_position_m"]),
                orientation_error_deg=math.degrees(
                    2 * math.acos(min(1.0, abs(np.dot(quat, row["marker_orientation_xyzw"]))))
                ),
            )
            records.append(pose_packet(clock, at, delay, cam, key, xyz, quat))
    capture = "".join(json.dumps(r, allow_nan=False) + "\n" for r in records)
    return (
        capture,
        {
            "pixel_noise_sigma": sigma,
            "bias_m": bias,
            "initial_slide_m": initial_x,
            "cycles": cycles,
            "seed": seed,
            "frames": truth,
        },
        labels,
    )


def run(folder: Path, seed: int, cycles: int) -> dict[str, Any]:
    capture, truth, labels = generate(seed, cycles)
    capture_hash = digest(capture.encode())
    reference = Labels(version="robotics-comparison/1", capture_sha256=capture_hash, frames=labels)
    responses = io.StringIO()
    with TestClient(create_pilot()) as client:
        review_trace(client, io.StringIO(capture), responses)
    counts = dict.fromkeys(("tp", "tn", "fp", "fn"), 0)
    unexpected_states: list[str] = []
    by_id = {row["id"]: row for row in truth["frames"]}
    for key, line in zip(labels, responses.getvalue().splitlines(), strict=True):
        response = PerceptIngestResponse.model_validate_json(line)
        if response.percept_id != key or response.action_proposals:
            raise ValueError("unexpected response identity or nonempty proposals")
        events = [e.label for e in response.context.events]
        alert = "context.marker_pose_conflict" in events
        positive = labels[key] == "conflict"
        counts[("tp" if alert else "fn") if positive else ("fp" if alert else "tn")] += 1
        row = by_id[key]
        expired = row["arrival_ms"] - row["sample_ms"] > TTL_MS
        expected = (
            []
            if expired
            else ["context.marker_pose_conflict" if positive else "context.marker_pose_observed"]
        )
        if events != expected:
            unexpected_states.append(key)

    folder.mkdir(parents=True, exist_ok=False)
    (folder / "capture.jsonl").write_bytes(capture.encode())
    write_json(folder / "labels.json", reference.model_dump())
    write_json(folder / "truth.json", truth)
    (folder / "simulation-responses.jsonl").write_bytes(responses.getvalue().encode())
    report = {
        "version": "osip-marker-simulation/1",
        "seed": seed,
        "cycles": cycles,
        "engine": version("mujoco-core"),
        "opencv": version("opencv-python-headless"),
        "numpy": np.__version__,
        "platform": platform.platform(),
        "python": platform.python_version(),
        "scene_sha256": digest(SCENE.read_bytes()),
        "generator_sha256": digest(Path(__file__).read_bytes()),
        "lock_sha256": digest((HERE / "requirements.lock").read_bytes()),
        "artifacts": {p.name: digest(p.read_bytes()) for p in sorted(folder.iterdir())},
        "delivered": len(labels),
        "dropped": sum(not r["delivered"] for r in truth["frames"]),
        "attempts_by_case": dict(Counter(r["case"] for r in truth["frames"])),
        "mean_position_error_m": {
            case: mean(
                r["position_error_m"]
                for r in truth["frames"]
                if r["delivered"] and r["case"] == case
            )
            for case in CASES
        },
        **counts,
        "unexpected_event_frames": unexpected_states,
        "action_proposals": 0,
    }
    write_json(folder / "simulation.json", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=17)
    parser.add_argument("--cycles", type=int, default=25)
    parser.add_argument("--output", type=Path, default=Path("/output"))
    args = parser.parse_args()
    try:
        report = run(args.output / f"seed-{args.seed}", args.seed, args.cycles)
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    return int(bool(report["unexpected_event_frames"]))


if __name__ == "__main__":
    raise SystemExit(main())
