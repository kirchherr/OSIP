"""Verify the bundled three-frame sequence over HTTP on a fresh pilot."""

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, TextIO

import httpx
from omnisense_osip import LatencyProfile, ModelCapabilityDescriptor, PerceptPacket
from omnisense_sim import ScenarioLoader, SimulatedClock, build_percept_packet

from omnisense_gateway.app import PerceptIngestResponse

SCENARIO = Path(__file__).resolve().parents[3] / "scenarios" / "physical-ai" / "marker_review.yaml"
EXPECTED = [
    ("marker_a", ["context.marker_pose_observed"], ["marker_a"]),
    ("marker_b", ["context.marker_pose_conflict"], ["marker_a", "marker_b"]),
    ("marker_late", [], []),
]


def require_fresh_pilot(client: httpx.Client) -> None:
    health = client.get("/healthz")
    health.raise_for_status()
    if health.json() != {"status": "ready", "application_profile": "physical-ai"}:
        raise ValueError("not a ready Physical AI pilot")
    snapshot = client.get("/v1/dashboard/snapshot")
    snapshot.raise_for_status()
    counters = snapshot.json()["counters"]
    if counters["percepts_ingested"] or counters["models_registered"]:
        raise ValueError("use a fresh disposable pilot for review; no data was sent")


def check(client: httpx.Client) -> dict[str, Any]:
    require_fresh_pilot(client)
    scenario = ScenarioLoader().load(SCENARIO)
    packets = [
        build_percept_packet(scenario, p, index=i, clock=SimulatedClock())
        for i, p in enumerate(scenario.percepts, start=1)
    ]
    if client.post("/v1/percepts", json=packets[0].model_dump(mode="json")).status_code != 403:
        raise ValueError("unregistered producer was not refused")
    for model in sorted({p.source_model for p in packets}):
        capability = ModelCapabilityDescriptor(
            model_id=model,
            display_name=model,
            version="0.1.0",
            modalities=["pose"],
            outputs=["robotics.marker.pose"],
            spatial_reference="map",
            latency_profile=LatencyProfile(p50_ms=10, p95_ms=150, max_budget_ms=200),
            confidence_calibrated=False,
        )
        response = client.post("/v1/models/register", json=capability.model_dump(mode="json"))
        response.raise_for_status()
    frames = []
    for packet, (expected_id, labels, refs) in zip(packets, EXPECTED, strict=True):
        response = client.post("/v1/percepts", json=packet.model_dump(mode="json"))
        response.raise_for_status()
        result = PerceptIngestResponse.model_validate(response.json())
        events = result.context.events
        observed_refs = sorted(ref.source_id for e in events for ref in e.evidence_refs)
        if (
            result.percept_id != expected_id
            or [e.label for e in events] != labels
            or observed_refs != refs
            or result.action_proposals
        ):
            raise ValueError(f"unexpected context, evidence or action for {packet.id}")
        frames.append(
            {
                "percept": packet.id,
                "events": labels,
                "evidence": observed_refs,
                "action_proposals": [],
            }
        )
    return {"scenario": scenario.id, "profile": "physical-ai", "frames": frames, "passed": True}


def review_trace(client: httpx.Client, source: TextIO, output: TextIO) -> None:
    """Review a small ordered OSIP JSONL capture; never accept command records."""
    require_fresh_pilot(client)
    percepts = 0
    last_arrival: datetime | None = None
    for line_no in range(1, 1002):
        line = source.readline(65_537)
        if not line:
            break
        if len(line) > 65_536 or line_no > 1000:
            raise ValueError(f"line {line_no}: pilot capture limit exceeded")
        record = json.loads(line)
        kind = record.get("type") if isinstance(record, dict) else None
        if kind == "model.capability":
            capability = ModelCapabilityDescriptor.model_validate(record)
            client.post(
                "/v1/models/register", json=capability.model_dump(mode="json")
            ).raise_for_status()
        elif kind == "percept.packet":
            packet = PerceptPacket.model_validate(record)
            arrival = packet.received_at or packet.timestamp
            if arrival < packet.timestamp or (last_arrival is not None and arrival < last_arrival):
                raise ValueError(f"line {line_no}: inconsistent capture timestamps")
            last_arrival = arrival
            response = client.post("/v1/percepts", json=packet.model_dump(mode="json"))
            response.raise_for_status()
            result = PerceptIngestResponse.model_validate(response.json())
            if result.action_proposals:
                raise ValueError("observation-only invariant violated")
            print(result.model_dump_json(), file=output)
            percepts += 1
        else:
            raise ValueError(f"line {line_no}: expected model.capability or percept.packet")
    if not percepts:
        raise ValueError("no percepts in capture")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trace-stdin", action="store_true", help="Review an OSIP JSONL capture")
    args = parser.parse_args()
    try:
        with httpx.Client(base_url="http://127.0.0.1:8000", timeout=5, trust_env=False) as client:
            if args.trace_stdin:
                review_trace(client, sys.stdin, sys.stdout)
            else:
                print(json.dumps(check(client), indent=2))
    except (httpx.HTTPError, ValueError) as exc:
        print(f"Physical AI check failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
