# Gateway API v1

The Gateway API exposes the current OSIP MVP through HTTP and WebSocket
interfaces. It composes the in-memory bus, Context Engine, and Decision Runtime
inside one FastAPI application for local demos and tests.

## Application Profile

Each gateway instance binds one registered `ApplicationProfile` at construction.
Its context fusion, decision policy, and Action Contracts come from that same
bundle. A missing profile fails startup instead of falling back to Rooms. The
registry rejects bundles whose fusion or decision policy belongs to another
profile.

`create_app()` keeps the Rooms demo defaults. To mount a different profile, or
configure Rooms without simulated availability facts, pass an explicit registry:

```python
from omnisense_gateway import GatewayState, create_app
from omnisense_profiles import ApplicationProfileRegistry

app = create_app(GatewayState(profile_registry=ApplicationProfileRegistry.with_defaults()))
```

For a custom profile, register its bundle and pass its ID as
`application_profile`. With an explicit registry, contract precondition facts
must be supplied via `facts` rather than assumed available. Clients cannot switch
profiles per request. HTTP paths, payloads, and capability validation are
unchanged; the gateway still emits proposals only.

## Endpoints

- `GET /healthz`: returns `status: ready` and the bound `application_profile`
  after startup; no sensor or model registration is required. This checks the
  HTTP process, not external sensor health, frame freshness or physical safety.
- `POST /v1/models/register`: validates and stores a
  `ModelCapabilityDescriptor`, publishes it on the model capability bus topic,
  and streams a WebSocket event.
- `POST /v1/model-plugins/register`: validates and stores a declarative
  `ModelPluginManifest` only if its profile list is empty or includes the
  active profile (otherwise HTTP 403, including on replacement), then registers its contained
  `ModelCapabilityDescriptor` with the same capability gate.
- `POST /v1/percepts`: validates a `PerceptPacket`, checks it against the
  registered `ModelCapabilityDescriptor`, publishes it on the bus, runs context
  fusion, runs bounded decision evaluation, and returns the current
  `ContextUpdate` plus any `ActionProposal` messages.
- `GET /v1/context/current`: returns the latest context, optionally filtered by
  `?room=<room_id>`.
- `GET /v1/dashboard/snapshot`: returns a machine-readable dashboard snapshot
  with registered models, plug-ins, current context, context graph stats,
  recent percepts, recent action proposals, counters, and latency summary.
- `GET /metrics`: process-local gateway telemetry in OpenMetrics 1.0 text.
- `GET /openapi.json`: FastAPI-generated OpenAPI contract.
- `WS /ws/events`: streams gateway events such as model registrations, ingested
  percepts, context updates, and action proposals.

## SDK

`omnisense_sdk.OmniSensePublisher` is a small async publisher for:

- `register_model(capability)`
- `publish_percept(percept)`
- `current_context(room=...)`

It accepts an injected `httpx.AsyncClient`, which keeps tests network-free with
`httpx.ASGITransport`.

## Capability Gate

The gateway rejects percepts from unregistered source models. It also rejects
percepts whose modality or claim labels are not declared in the registered
`ModelCapabilityDescriptor`. This keeps open model ingestion bounded by an
explicit public capability contract before data reaches context fusion or action
proposal logic.

Model plug-in registration is a convenience boundary over the same gate. The
gateway stores the manifest but does not import code, start processes, call
HTTP endpoints, or access hardware.

Both registration routes are trusted configuration interfaces for local
simulation. The direct capability route has no manifest or profile allow-list;
callers can also replace a model capability. Do not expose registration to
untrusted producers without separate authentication and authorization.

## Dashboard Snapshot

The initial dashboard surface is an API contract, not a separate frontend build.
`/v1/dashboard/snapshot` is designed for a later web dashboard or CLI-TUI and
keeps tests hardware-free. It exposes:

- registered model and model plug-in ids,
- current context, optionally filtered by room,
- context graph update/entity/event counts,
- recent percepts and recent action proposals,
- runtime counters and recent percept latency summary.

## Runtime Metrics

Scrape `/metrics` on each gateway instance with an
[OpenMetrics 1.0](https://prometheus.io/docs/specs/om/open_metrics_spec/)-capable
collector. The endpoint always returns
`application/openmetrics-text; version=1.0.0; charset=utf-8`.

| Metric | Type | Meaning |
| --- | --- | --- |
| `osip_gateway_models_registered` | Gauge | Current model capabilities |
| `osip_gateway_model_plugins_registered` | Gauge | Current plug-in manifests |
| `osip_gateway_percepts_ingested_total` | Counter | Percepts that completed gateway processing |
| `osip_gateway_contexts_emitted_total` | Counter | Context updates from completed processing |
| `osip_gateway_action_proposals_emitted_total` | Counter | Proposals from completed processing, not executed actions |
| `osip_gateway_recent_percept_latency_samples` | Gauge | Reported latency samples in the latest 50-entry window |
| `osip_gateway_recent_percept_latency_{min,max,avg}_seconds` | Gauges | Minimum, maximum, and mean of reported `latency_ms`, converted to seconds |

The latency gauges summarize values reported by models or adapters, not gateway
processing time or an end-to-end deadline. Values outside the finite floating-point
range are omitted; the minimum, maximum, and mean are absent without usable
samples. Capability rejections do not enter the window or increment pipeline
counters. Counters reset on restart. Scrapes do not read context history or
expose payloads or identifiers as labels. The endpoint has no built-in
authentication; restrict it to the internal monitoring network.

## Safety Boundary

The gateway does not execute real actions. It can create proposals through the
Decision Runtime and can later dispatch commands through adapter boundaries, but
hardware, cloud services, robot SDKs, and building systems remain out of core
tests.

## OpenAPI Export

Regenerate the static OpenAPI artifact with:

```bash
docker compose run --rm dev make openapi
```

The generated file is written to `protocols/openapi/openapi.json`.
