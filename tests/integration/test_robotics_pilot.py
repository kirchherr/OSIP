import io
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from omnisense_benchmarks import ScenarioBenchmarkRunner
from omnisense_gateway.pilot_review import SCENARIO, check, review_trace
from omnisense_gateway.robotics_pilot import create_pilot
from omnisense_profiles.physical_ai import MarkerPose
from pydantic import ValidationError

POSE = {
    "frame_id": "map",
    "child_frame_id": "pilot_marker",
    "position_m": [0, 0, 0],
    "orientation_xyzw": [0, 0, 0, 1],
}
CAPTURE = Path(__file__).resolve().parents[2] / "examples/robotics/marker.jsonl"


def test_robotics_acceptance_and_dirty_session_refusal() -> None:
    with TestClient(create_pilot()) as client:
        assert check(client)["passed"]
        with pytest.raises(ValueError, match="fresh disposable"):
            check(client)


async def test_robotics_replay() -> None:
    suite = await ScenarioBenchmarkRunner(SCENARIO.parent).run_suite()
    assert suite.passed and suite.summary.application_profiles == ("physical-ai",)
    assert suite.scenarios[0].proposed_actions == ()


def test_marker_frame_and_orientation() -> None:
    pose = MarkerPose.model_validate(POSE)
    assert not pose.disagrees(MarkerPose.model_validate(POSE | {"orientation_xyzw": [0, 0, 0, -1]}))
    assert pose.disagrees(MarkerPose.model_validate(POSE | {"orientation_xyzw": [1, 0, 0, 0]}))
    for bad in (
        {"frame_id": "odom"},
        {"orientation_xyzw": [0] * 4},
        {"position_m": [float("inf")] * 3},
    ):
        with pytest.raises(ValidationError):
            MarkerPose.model_validate(POSE | bad)


def test_review_operator_capture() -> None:
    with CAPTURE.open(encoding="utf-8") as source, TestClient(create_pilot()) as client:
        out = io.StringIO()
        review_trace(client, source, out)
        result = json.loads(out.getvalue())
        assert (
            result["context"]["events"][0]["evidence_refs"][0]["source_id"] == result["percept_id"]
        )
        assert not result["action_proposals"]


@pytest.mark.parametrize("fault", ["frame", "quality", "uncertainty", "ambiguous"])
def test_unusable_pose_never_yields_an_observation(fault: str) -> None:
    capability, packet = map(json.loads, CAPTURE.read_text(encoding="utf-8").splitlines())
    with TestClient(create_pilot()) as client:
        client.post("/v1/models/register", json=capability).raise_for_status()
        if fault == "frame":
            packet["claims"][0]["value"]["frame_id"] = "odom"
        elif fault == "quality":
            packet["quality"]["status"] = "degraded"
        elif fault == "uncertainty":
            del packet["claims"][0]["uncertainty"]
        else:
            client.post("/v1/percepts", json=packet).raise_for_status()
            packet["id"] = "different_packet_same_source_and_stamp"
        response = client.post("/v1/percepts", json=packet)
        response.raise_for_status()
        assert not response.json()["context"]["events"]
        assert not response.json()["action_proposals"]


def test_capture_rejects_reversed_arrival_before_ingest() -> None:
    cap, line = CAPTURE.read_text(encoding="utf-8").splitlines()
    packet = json.loads(line)
    packet["received_at"] = packet["timestamp"]
    with TestClient(create_pilot()) as client, pytest.raises(ValueError, match="timestamps"):
        review_trace(client, io.StringIO("\n".join([cap, line, json.dumps(packet)])), io.StringIO())


@pytest.mark.parametrize("capture", ['{"type":"action.command"}\n', "", "x" * 65537])
def test_review_refuses_non_observations(capture: str) -> None:
    with TestClient(create_pilot()) as client, pytest.raises(ValueError):
        review_trace(client, io.StringIO(capture), io.StringIO())
