"""Checks for the optional, pinned simulation image."""

import json
import math
import tempfile
import unittest
from pathlib import Path

import mujoco as mj
import numpy as np
from boundary import CASES, REPEATS, SEEDS, TILTS, generate_boundary, run_seed
from omnisense_pilot_study.study import freeze, replay
from refinement import HOLDOUT, paired
from run import SCENE, estimate, generate, run
from stress import ANGLES, SIGMAS, compare, quantiles, time_solves
from stress import SEEDS as STRESS_SEEDS


class MarkerLabTests(unittest.TestCase):
    def test_stress_inputs_and_timing(self):
        self.assertTrue(set(STRESS_SEEDS).isdisjoint(SEEDS + HOLDOUT))
        self.assertTrue(set(ANGLES).isdisjoint(TILTS))
        pixels = []
        _, _, rows = generate_boundary(
            STRESS_SEEDS[0],
            tilts=ANGLES,
            noise_px=SIGMAS["directional"],
            record_pixels=pixels.append,
        )
        replayed = []
        generate_boundary(
            STRESS_SEEDS[0],
            tilts=ANGLES,
            noise_px=SIGMAS["directional"],
            refine_lm=True,
            record_pixels=replayed.append,
        )
        self.assertEqual(pixels, replayed)
        self.assertEqual(len(pixels), 2 * len(rows))
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp)
            result = time_solves(pixels[:4], target)
            raw = np.load(target / "latency-ns.npy", allow_pickle=False)
            self.assertEqual(raw.shape, (result["rounds"], 4, 2))
            self.assertEqual(result["paired_delta"], quantiles(raw[:, :, 1] - raw[:, :, 0]))
            with self.assertRaises(ValueError):
                time_solves(pixels[:1], target)

    def test_stress_flip_identity(self):
        a = {
            "id": "p0000_b",
            "case": "5.1deg",
            "tilt_deg": 2,
            "outcome": "tp",
            "estimated_separation_deg": 5.2,
            "estimated_separation_m": 0.001,
        }
        b = {**a, "outcome": "fn", "estimated_separation_deg": 4.9}
        cells, changes = {}, []
        compare([a], [b], 2053, "high", cells, changes)
        self.assertEqual(cells["high/2/5.1deg"]["lm_fn"], 1)
        self.assertEqual(
            (
                changes[0]["id"],
                changes[0]["before"],
                changes[0]["after"],
                changes[0]["base_deg"],
                changes[0]["lm_deg"],
            ),
            ("p0000_b", "tp", "fn", 5.2, 4.9),
        )
        with self.assertRaises(ValueError):
            compare([a], [{**b, "id": "different"}], 2053, "high", cells, changes)

    def test_projection_and_pose_frames(self):
        model = mj.MjModel.from_xml_path(str(SCENE))
        data = mj.MjData(model)
        for slide in (-0.07, 0.0, 0.09):
            data.qpos[0] = slide
            mj.mj_forward(model, data)
            marker = data.body("pilot_marker")
            for cam in "ab":
                with self.subTest(slide=slide, cam=cam):
                    xyz, quat = estimate(model, data, cam, np.random.default_rng(1), 0.0, 0.0)
                    self.assertLess(math.dist(xyz, marker.xpos), 1e-6)
                    self.assertGreater(abs(np.dot(quat, np.roll(marker.xquat, -1))), 1 - 1e-7)

    def test_reproducibility_and_truth_separation(self):
        first = generate(17, 10)
        self.assertEqual(first, generate(17, 10))
        self.assertNotEqual(first[0], generate(23, 10)[0])
        capture, truth, labels = first
        packets = [
            row for row in map(json.loads, capture.splitlines()) if row["type"] == "percept.packet"
        ]
        self.assertEqual([p["id"] for p in packets], list(labels))
        self.assertEqual(
            [p["received_at"] for p in packets], sorted(p["received_at"] for p in packets)
        )
        for name in (
            "case",
            "position_error_m",
            "marker_position_m",
            "extrinsic_bias_m",
            "carriage_x_m",
        ):
            self.assertNotIn(f'"{name}"', capture)
        self.assertGreater(len({row["carriage_x_m"] for row in truth["frames"]}), 1)
        for row in truth["frames"]:
            self.assertEqual(row["id"] in labels, row["delivered"])
            if row["case"] == "common_bias":
                self.assertEqual(labels[row["id"]], "no_conflict")
                self.assertGreater(row["position_error_m"], 0.07)

    def test_comparison_handoff_and_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "lab"
            report = run(folder, 17, 10)
            for name, value in {
                "tp": 2,
                "tn": 16,
                "fp": 0,
                "fn": 0,
                "dropped": 2,
                "action_proposals": 0,
            }.items():
                self.assertEqual(report[name], value, name)
            self.assertEqual(report["unexpected_event_frames"], [])
            seal = freeze(folder, "lab", "untested-baseline", 60)
            replay(folder, seal)
            self.assertEqual(
                (folder / "osip-responses.jsonl").read_bytes(),
                (folder / "simulation-responses.jsonl").read_bytes(),
            )
            with self.assertRaises(FileExistsError):
                run(folder, 17, 10)

    def test_reject_invalid_run(self):
        for seed, cycles in ((-1, 25), (2**32, 25), (17, 4), (17, 251)):
            with self.subTest(seed=seed, cycles=cycles), self.assertRaises(ValueError):
                generate(seed, cycles)

    def test_boundary_geometry_without_noise(self):
        for seed in (613, 947):
            _, labels, pairs = generate_boundary(seed, noise_px=0)
            for pair in pairs:
                dx, yaw, expected = CASES[pair["case"]]
                self.assertAlmostEqual(pair["estimated_separation_m"], dx, delta=0.00001)
                self.assertAlmostEqual(pair["estimated_separation_deg"], yaw, delta=0.001)
                self.assertEqual(labels.frames[pair["id"]], expected)
                self.assertEqual(labels.frames[pair["id"][:-1] + "a"], "exclude")

    def test_boundary_capture_and_study_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "boundary"
            report = run_seed(folder, 613)
            raw, reference, pairs = generate_boundary(613)
            self.assertEqual((folder / "capture.jsonl").read_bytes(), raw)
            for key in ("case", "tilt_deg", "outcome"):
                self.assertNotIn(f'"{key}"'.encode(), raw)
            self.assertEqual(len(reference.frames), 2 * len(pairs))
            self.assertEqual(report["pairs"], len(TILTS) * len(CASES) * REPEATS)
            for counts in report["by_case"].values():
                self.assertEqual(sum(counts.values()), len(TILTS) * REPEATS)
            seal = freeze(folder, "boundary-test", "not-a-tool-result", 60)
            replay(folder, seal)
            self.assertEqual(
                (folder / "simulation-responses.jsonl").read_bytes(),
                (folder / "osip-responses.jsonl").read_bytes(),
            )

    def test_refined_geometry_and_split(self):
        self.assertTrue(set(SEEDS).isdisjoint(HOLDOUT))
        _, _, rows = generate_boundary(SEEDS[0], noise_px=0, refine_lm=True)
        for row in rows:
            dx, yaw, _ = CASES[row["case"]]
            self.assertAlmostEqual(row["estimated_separation_m"], dx, delta=0.00001)
            self.assertAlmostEqual(row["estimated_separation_deg"], yaw, delta=0.001)

    def test_paired_swapped_misses(self):
        a = {"id": "a", "tilt_deg": 25, "case": "5.1deg", "outcome": "fn"}
        b = {**a, "id": "b", "outcome": "tp"}
        result = paired([a, b], [{**a, "outcome": "tp"}, {**b, "outcome": "fn"}])["5.1deg"]
        self.assertEqual((result["fn"], result["lost"], result["recovered"]), (1, 1, 1))
        for bad in ([b, a], [a], [a, {**b, "outcome": "tn"}]):
            with self.assertRaises(ValueError):
                paired([a, b], bad)


if __name__ == "__main__":
    unittest.main()
