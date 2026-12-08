from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml
from fastapi.testclient import TestClient
from omnisense_benchmarks import ScenarioBenchmarkRunner
from omnisense_decision import ActionContractRegistry, ContractMatch, DecisionProfile
from omnisense_gateway import GatewayState, create_app
from omnisense_model_plugins import ModelPluginManifest
from omnisense_osip import (
    ActionContract,
    ContextEvent,
    ContextUpdate,
    GlobalRisk,
    LatencyProfile,
    ModelCapabilityDescriptor,
    PerceptPacket,
)
from omnisense_osip.schemas import ActionPriority
from omnisense_profiles import (
    ApplicationProfileMetadata,
    ApplicationProfileRegistry,
    UnknownApplicationProfileIdError,
)
from omnisense_sdk import OmniSensePublisher
from omnisense_sim import ScenarioLoader
from omnisense_sim.clocks import SimulatedClock
from omnisense_sim.percept_generators import build_percept_packet
from prometheus_client.openmetrics.parser import text_string_to_metric_families

ROOT = Path(__file__).resolve().parents[2]
SCENARIO_DIR = ROOT / "scenarios"
FIXTURE_DIR = ROOT / "tests" / "fixtures" / "osip"


def load_model_capability() -> ModelCapabilityDescriptor:
    data = json.loads((FIXTURE_DIR / "model_capability.json").read_text(encoding="utf-8"))
    return ModelCapabilityDescriptor.model_validate(data)


def kitchen_percept_payloads() -> list[dict[str, Any]]:
    scenario = ScenarioLoader().load(SCENARIO_DIR / "kitchen_burning_food.yaml")
    clock = SimulatedClock()
    payloads: list[dict[str, Any]] = []
    for index, scenario_percept in enumerate(scenario.percepts, start=1):
        percept = build_percept_packet(
            scenario,
            scenario_percept,
            index=index,
            clock=clock,
        )
        payloads.append(percept.model_dump(mode="json", exclude_none=True))
    return payloads


def capabilities_for_payloads(
    payloads: list[dict[str, Any]],
) -> list[ModelCapabilityDescriptor]:
    by_model: dict[str, dict[str, set[str]]] = {}
    for payload in payloads:
        source_model = str(payload["source_model"])
        entry = by_model.setdefault(source_model, {"modalities": set(), "outputs": set()})
        entry["modalities"].add(str(payload["modality"]))
        for claim in payload["claims"]:
            entry["outputs"].add(str(claim["label"]))

    return [
        ModelCapabilityDescriptor(
            model_id=model_id,
            display_name=f"{model_id} capability",
            version="0.1.0",
            modalities=sorted(values["modalities"]),
            outputs=sorted(values["outputs"]),
            latency_profile=LatencyProfile(p50_ms=10, p95_ms=50, max_budget_ms=100),
            confidence_calibrated=False,
        )
        for model_id, values in sorted(by_model.items())
    ]


def register_capabilities(
    client: TestClient,
    payloads: list[dict[str, Any]],
) -> None:
    for capability in capabilities_for_payloads(payloads):
        response = client.post(
            "/v1/models/register",
            json=capability.model_dump(mode="json", exclude_none=True),
        )
        assert response.status_code == 200


class GatewayTestFusion:
    profile_id = "xxx"

    def fuse(
        self,
        percepts: list[PerceptPacket],
        *,
        context_id: str,
        timestamp: datetime,
        room: str,
        time_window_ms: int,
    ) -> ContextUpdate:
        return ContextUpdate(
            context_id=context_id,
            timestamp=timestamp,
            time_window_ms=time_window_ms,
            room=room,
            events=[
                ContextEvent(
                    label="context.test_signal",
                    confidence=claim.confidence,
                    urgency=0.2,
                    evidence=[claim.label],
                )
                for percept in percepts
                for claim in percept.claims
                if claim.label == "test.signal"
            ],
            global_risk=GlobalRisk(safety=0.0, comfort=0.0, maintenance=0.0),
        )


class GatewayTestPolicy:
    profile_id = "xxx"

    def matches(
        self, context: ContextUpdate, registry: ActionContractRegistry
    ) -> list[ContractMatch]:
        return [
            ContractMatch(event=event, contract=contract)
            for event in context.events
            for contract in registry.matching_context(event.label)
        ]

    def priority(self, event: ContextEvent, contract: ActionContract) -> ActionPriority:
        return "normal"

    def requires_confirmation(self, contract: ActionContract) -> bool:
        return True

    def reason(self, event: ContextEvent, contract: ActionContract) -> str:
        return "Test profile matched its own contract."


class GatewayTestProfile:
    profile_id = "xxx"
    metadata = ApplicationProfileMetadata(
        profile_id="xxx",
        display_name="Test profile",
        version="0.1",
        domain="Simulation",
        description="Profile wiring test without actuators.",
    )
    context_fusion = GatewayTestFusion()
    decision_profile = DecisionProfile(
        profile_id="xxx",
        policy=GatewayTestPolicy(),
        contracts=(
            ActionContract(
                action_id="action.test.report",
                target="test.reporter",
                operation="test.report",
                risk_class="low",
                allowed_contexts=["context.test_signal"],
                preconditions=["notification.available == true"],
                min_confidence=0.8,
                max_decision_latency_ms=100,
                cooldown_ms=0,
                safe_state="test.idle",
                idempotent=True,
            ),
        ),
    )


@pytest.mark.parametrize("provide_fact", [False, True])
async def test_gateway_and_replay_bind_custom_profile_without_rooms_demo_facts(
    provide_fact: bool, tmp_path: Path
) -> None:
    registry = ApplicationProfileRegistry.with_defaults()
    registry.register(GatewayTestProfile())
    facts = {"notification.available": True} if provide_fact else {}
    state = GatewayState(
        application_profile="xxx",
        profile_registry=registry,
        facts=facts,
    )
    client = TestClient(create_app(state))
    payload = kitchen_percept_payloads()[0] | {
        "claims": [{"label": "test.signal", "confidence": 0.95, "value": True}],
    }
    assert client.post("/v1/percepts", json=payload).status_code == 403
    register_capabilities(client, [payload])

    response = client.post("/v1/percepts", json=payload)

    assert response.status_code == 200
    assert state.application_profile == "xxx"
    assert state.context_engine.application_profile == state.decision_runtime.application_profile
    body = response.json()
    assert [event["label"] for event in body["context"]["events"]] == ["context.test_signal"]
    assert client.get("/v1/context/current").json() == body["context"]
    if provide_fact:
        (proposal,) = body["action_proposals"]
        assert proposal["action_id"] == "action.test.report"
        assert proposal["requires_confirmation"] is True
    else:
        assert body["action_proposals"] == []

    scenario_path = tmp_path / "test_signal.yaml"
    scenario = {
        "id": "test_signal",
        "name": "Explicit profile facts",
        "application_profile": "xxx",
        "room": "kitchen",
        "duration_ms": 100,
        "expected_contexts": ["context.test_signal"],
        "expected_actions": ["action.test.report"] if provide_fact else [],
        "percepts": [
            {
                "at_ms": 0,
                "source_model": payload["source_model"],
                "modality": payload["modality"],
                "location": payload["location"],
                "claims": payload["claims"],
            }
        ],
    }
    if provide_fact:
        scenario["decision_facts"] = facts
    scenario_path.write_text(yaml.safe_dump(scenario), encoding="utf-8")
    replay = await ScenarioBenchmarkRunner(tmp_path, profile_registry=registry).run_scenario(
        scenario_path
    )
    assert replay.passed
    assert replay.proposed_actions == tuple(p["action_id"] for p in body["action_proposals"])
    assert replay.action_contract_blocks == (0 if provide_fact else 1)


def test_gateway_rejects_unregistered_profile_at_startup() -> None:
    with pytest.raises(UnknownApplicationProfileIdError, match="not-registered"):
        GatewayState(application_profile="not-registered")
    with pytest.raises(UnknownApplicationProfileIdError, match="rooms"):
        GatewayState(profile_registry=ApplicationProfileRegistry())


def test_gateway_registers_models_ingests_percepts_and_serves_context() -> None:
    client = TestClient(create_app())
    percept_payloads = kitchen_percept_payloads()
    register_capabilities(client, percept_payloads)

    proposed_actions: list[str] = []
    last_context_id = ""
    for payload in percept_payloads:
        response = client.post("/v1/percepts", json=payload)
        assert response.status_code == 200
        body = response.json()
        last_context_id = body["context"]["context_id"]
        proposed_actions.extend(
            proposal["action_id"] for proposal in body["action_proposals"]
        )

    assert proposed_actions == ["action.notify.local", "action.hvac.ventilation_boost"]

    context_response = client.get("/v1/context/current", params={"room": "kitchen"})
    assert context_response.status_code == 200
    assert context_response.json()["context_id"] == last_context_id


def test_gateway_dashboard_snapshot_reports_runtime_state() -> None:
    client = TestClient(create_app())
    percept_payloads = kitchen_percept_payloads()
    register_capabilities(client, percept_payloads)

    empty_snapshot = client.get("/v1/dashboard/snapshot")
    assert empty_snapshot.status_code == 200
    assert empty_snapshot.json()["counters"]["models_registered"] == len(
        capabilities_for_payloads(percept_payloads)
    )
    assert empty_snapshot.json()["counters"]["percepts_ingested"] == 0
    assert empty_snapshot.json()["context_graph"]["total_updates"] == 0

    for payload in percept_payloads:
        response = client.post("/v1/percepts", json=payload)
        assert response.status_code == 200

    snapshot_response = client.get("/v1/dashboard/snapshot", params={"room": "kitchen"})
    snapshot = snapshot_response.json()

    assert snapshot_response.status_code == 200
    assert snapshot["counters"]["percepts_ingested"] == len(percept_payloads)
    assert snapshot["counters"]["contexts_emitted"] == len(percept_payloads)
    assert snapshot["counters"]["action_proposals_emitted"] == 2
    assert snapshot["context_graph"]["total_updates"] == len(percept_payloads)
    assert snapshot["current_context"]["room"] == "kitchen"
    assert len(snapshot["recent_percepts"]) == len(percept_payloads)
    assert snapshot["recent_percept_latency_ms"]["count"] == len(percept_payloads)
    assert snapshot["recent_percept_latency_ms"]["max_ms"] >= (
        snapshot["recent_percept_latency_ms"]["min_ms"]
    )
    assert [proposal["action_id"] for proposal in snapshot["recent_action_proposals"]] == [
        "action.notify.local",
        "action.hvac.ventilation_boost",
    ]


def scrape_gateway_metrics(client: TestClient) -> dict[str, tuple[str, float]]:
    response = client.get("/metrics")
    assert response.status_code == 200
    assert response.headers["content-type"] == (
        "application/openmetrics-text; version=1.0.0; charset=utf-8"
    )
    assert response.text.endswith("# EOF\n")
    samples: dict[str, tuple[str, float]] = {}
    for family in text_string_to_metric_families(response.text):  # type: ignore[no-untyped-call]
        for sample in family.samples:
            assert sample.labels == {}
            samples[sample.name] = family.type, sample.value
    return samples


def test_gateway_metrics_expose_only_completed_pipeline_activity() -> None:
    client = TestClient(create_app())
    payloads = kitchen_percept_payloads()
    expected = {
        "osip_gateway_models_registered": ("gauge", 0.0),
        "osip_gateway_model_plugins_registered": ("gauge", 0.0),
        "osip_gateway_percepts_ingested_total": ("counter", 0.0),
        "osip_gateway_contexts_emitted_total": ("counter", 0.0),
        "osip_gateway_action_proposals_emitted_total": ("counter", 0.0),
        "osip_gateway_recent_percept_latency_samples": ("gauge", 0.0),
    }
    assert scrape_gateway_metrics(client) == expected
    assert client.post("/v1/percepts", json=payloads[0]).status_code == 403
    assert scrape_gateway_metrics(client) == expected

    register_capabilities(client, payloads)
    capability = capabilities_for_payloads(payloads)[0]
    manifest = ModelPluginManifest(
        plugin_id=capability.model_id,
        display_name=capability.display_name,
        version=capability.version,
        capability=capability,
    )
    manifest_payload = manifest.model_dump(mode="json", exclude_none=True)
    for _ in range(2):
        assert client.post("/v1/model-plugins/register", json=manifest_payload).is_success

    latencies_ms = [10 * index for index in range(1, len(payloads) + 1)]
    for payload, latency_ms in zip(payloads, latencies_ms, strict=True):
        assert client.post("/v1/percepts", json=payload | {"latency_ms": latency_ms}).is_success

    samples = scrape_gateway_metrics(client)
    assert samples == {
        "osip_gateway_models_registered": ("gauge", len(capabilities_for_payloads(payloads))),
        "osip_gateway_model_plugins_registered": ("gauge", 1),
        "osip_gateway_percepts_ingested_total": ("counter", len(payloads)),
        "osip_gateway_contexts_emitted_total": ("counter", len(payloads)),
        "osip_gateway_action_proposals_emitted_total": ("counter", 2),
        "osip_gateway_recent_percept_latency_samples": ("gauge", len(payloads)),
        "osip_gateway_recent_percept_latency_min_seconds": ("gauge", 0.01),
        "osip_gateway_recent_percept_latency_max_seconds": ("gauge", 0.04),
        "osip_gateway_recent_percept_latency_avg_seconds": ("gauge", 0.025),
    }
    assert scrape_gateway_metrics(client) == samples


def test_gateway_metrics_scrape_is_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    state = GatewayState()
    client = TestClient(create_app(state))
    payload = kitchen_percept_payloads()[0]
    register_capabilities(client, [payload])

    for index in range(51):
        sample = payload | {"id": f"metric_percept_{index}", "latency_ms": index}
        assert client.post("/v1/percepts", json=sample).is_success

    def reject_graph_scan() -> None:
        pytest.fail("metrics scrape must not scan context history")

    monkeypatch.setattr(state.context_graph, "updates", reject_graph_scan)
    samples = scrape_gateway_metrics(client)
    assert samples["osip_gateway_percepts_ingested_total"] == ("counter", 51)
    assert samples["osip_gateway_recent_percept_latency_samples"] == ("gauge", 50)
    assert samples["osip_gateway_recent_percept_latency_min_seconds"] == ("gauge", 0.001)


def test_gateway_metrics_omit_unrepresentable_latency() -> None:
    client = TestClient(create_app())
    payload = kitchen_percept_payloads()[0]
    register_capabilities(client, [payload])
    assert client.post("/v1/percepts", json=payload | {"latency_ms": 10**310}).is_success

    samples = scrape_gateway_metrics(client)
    assert samples["osip_gateway_percepts_ingested_total"] == ("counter", 1)
    assert samples["osip_gateway_recent_percept_latency_samples"] == ("gauge", 0)
    assert "osip_gateway_recent_percept_latency_avg_seconds" not in samples


def test_gateway_registers_model_plugin_and_accepts_declared_percepts() -> None:
    client = TestClient(create_app())
    payload = kitchen_percept_payloads()[0]
    capability = capabilities_for_payloads([payload])[0]
    manifest = ModelPluginManifest(
        plugin_id=capability.model_id,
        display_name=f"{capability.model_id} plug-in",
        version="0.1.0",
        capability=capability,
        application_profiles=("rooms",),
    )

    register_response = client.post(
        "/v1/model-plugins/register",
        json=manifest.model_dump(mode="json", exclude_none=True),
    )
    ingest_response = client.post("/v1/percepts", json=payload)

    assert register_response.status_code == 200
    assert register_response.json() == {
        "plugin_id": capability.model_id,
        "model_id": capability.model_id,
        "status": "registered",
        "registered": True,
    }
    assert ingest_response.status_code == 200

    snapshot_response = client.get("/v1/dashboard/snapshot")

    assert snapshot_response.status_code == 200
    assert snapshot_response.json()["counters"]["model_plugins_registered"] == 1
    assert snapshot_response.json()["registered_plugins"] == [capability.model_id]


@pytest.mark.parametrize("allowed", [[], ["physical-ai", "rooms"]])
def test_plugin_registration_checks_scope_before_mutation(allowed: list[str]) -> None:
    state = GatewayState()
    client = TestClient(create_app(state))
    payload = kitchen_percept_payloads()[0]
    capability = capabilities_for_payloads([payload])[0]
    manifest = ModelPluginManifest(
        plugin_id=capability.model_id,
        display_name="Test plug-in",
        version="1",
        capability=capability,
    ).model_dump(mode="json", exclude_none=True)
    endpoint = "/v1/model-plugins/register"
    foreign = manifest | {"application_profiles": ["physical-ai"], "version": "2"}
    assert client.post(endpoint, json=foreign).status_code == 403
    assert not state.models and len(state.model_plugins) == 0
    assert client.post("/v1/percepts", json=payload).status_code == 403

    assert client.post(endpoint, json=manifest | {"application_profiles": allowed}).is_success
    previous = state.model_plugins.registration(capability.model_id)
    assert previous is not None
    assert client.post(endpoint, json=foreign).status_code == 403
    assert state.model_plugins.registration(capability.model_id) is previous
    assert state.models[capability.model_id] == capability
    assert client.post("/v1/percepts", json=payload).is_success


def test_gateway_rejects_percepts_from_unregistered_model() -> None:
    client = TestClient(create_app())
    payload = kitchen_percept_payloads()[0]

    response = client.post("/v1/percepts", json=payload)

    assert response.status_code == 403
    assert "is not registered" in response.json()["detail"][0]


def test_gateway_rejects_claims_not_declared_by_capability() -> None:
    client = TestClient(create_app())
    payload = kitchen_percept_payloads()[0]
    capability = ModelCapabilityDescriptor(
        model_id=payload["source_model"],
        display_name="Narrow test capability",
        version="0.1.0",
        modalities=[payload["modality"]],
        outputs=["test.unrelated_claim"],
        latency_profile=LatencyProfile(p50_ms=10, p95_ms=50, max_budget_ms=100),
        confidence_calibrated=False,
    )
    register_response = client.post(
        "/v1/models/register",
        json=capability.model_dump(mode="json", exclude_none=True),
    )
    assert register_response.status_code == 200

    response = client.post("/v1/percepts", json=payload)

    assert response.status_code == 403
    assert "is not declared" in response.json()["detail"][0]


def test_gateway_event_websocket_streams_registration_events() -> None:
    client = TestClient(create_app())

    with client.websocket_connect("/ws/events") as websocket:
        response = client.post(
            "/v1/models/register",
            json=load_model_capability().model_dump(mode="json", exclude_none=True),
        )
        assert response.status_code == 200
        event = websocket.receive_json()

    assert event["type"] == "model.capability_registered"
    assert event["payload"]["type"] == "model.capability"


async def test_sdk_publisher_can_register_publish_and_read_context() -> None:
    app = create_app()
    percept_payloads = kitchen_percept_payloads()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://testserver",
    ) as client:
        publisher = OmniSensePublisher("http://testserver", client=client)
        for capability in capabilities_for_payloads(percept_payloads):
            model_id = await publisher.register_model(capability)
            assert model_id

        for payload in percept_payloads:
            response = await publisher.publish_percept(
                build_percept_from_payload(payload)
            )
            assert response["percept_id"] == payload["id"]

        context = await publisher.current_context(room="kitchen")
        assert context.room == "kitchen"
        assert any(event.label == "context.possible_burning_food" for event in context.events)


def build_percept_from_payload(payload: dict[str, Any]) -> PerceptPacket:
    return PerceptPacket.model_validate(payload)
