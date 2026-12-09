# OmniSense Runtime / OSIP

OmniSense Runtime is an open, modular, simulation-first Perception-to-Action runtime built around a domain-neutral OSIP Core, attachable Application Profiles, emergent goal hypotheses, and a controlled Experience & Learning Layer.

OSIP, the OmniSense Interchange Protocol, is the stable interface between
sensory models, context/world fusion, bounded actions, and later learning from
traceable decisions, actions, results, and outcomes.

The [core design decision](docs/core-concept.md#what-belongs-in-osip) explains
when to use OSIP instead of a direct rule, and which responsibilities belong to
WoT, ROS 2 or an offline dataset exporter.

The emergent autonomy design proposes auditable `goal.packet` generation from
surprise, epistemic value, and digital homeostasis. Generated goals are never
direct action permissions; they must pass profile policy, simulation, benchmark,
and Action Contract gates.

Application Profiles attach domain-specific vocabulary, scenarios, adapters, and
safety rules:

- `rooms`: intelligent rooms and smart environments; this is the first MVP
  demonstrator.
- `physical-ai`: bundled observation-only profile for simulation teams reviewing
  inconsistent or stale marker poses. No robot connection or motion contracts.
- `xxx`: template slot for future attachable domains.

The current gateway produces contract-bounded proposals, not physical effects.
The Experience & Learning Layer is a design for future offline datasets;
trace identifiers and a learned-fusion candidate gate exist today, not an
end-to-end training pipeline. The [concept review](docs/concept-review-2026-12-07.md)
compares the code, benchmarks and standards. The [roadmap](Masterplan.md#30-aktuelle-priorität)
lists the next acceptance tests.

## Robotics Pilot

For robotics perception and QA engineers: review two simulated pose producers
reporting the same stationary marker. Inspect the evidence when they disagree;
no commands are generated. From the repository root with Docker Compose:

```bash
docker compose -f compose.robotics.yaml up --build --wait
docker compose -f compose.robotics.yaml exec -T gateway python -m omnisense_gateway.pilot_review
```

The [pilot guide](docs/robotics-pilot.md) covers expected output, replaying your
own OSIP capture, teardown and the criteria for a field pilot. This is a local
evaluation build, not a released robot controller.

Only internal robots are in scope. The [comparison kit](docs/robotics-comparison.md)
measures missed conflicts, false alarms and human diagnosis time on the same
approved recording from an internal robot or its simulation. Reviewers do not
need live access to any robot.

Before hardware arrives, the [two-camera simulation](docs/robotics-simulation.md)
generates a capture, independent fault labels and a pose-error report on CPU:

```bash
docker compose -f compose.robotics-sim.yaml run --build --rm sim --seed 41
```

## Development Quickstart

Build the development container:

```bash
docker compose build dev
```

Check the Python environment:

```bash
docker compose run --rm dev uv run python scripts/dev_env_check.py
```

Run tests:

```bash
docker compose run --rm dev uv run pytest
```

Regenerate OSIP JSON Schemas:

```bash
docker compose run --rm dev uv run python scripts/export_osip_schemas.py
```

Run the in-memory bus tests:

```bash
docker compose run --rm dev uv run pytest tests/integration/test_in_memory_bus.py
```

Run scenario replay tests:

```bash
docker compose run --rm dev uv run pytest tests/integration/test_scenario_replay.py
```

Run context engine tests:

```bash
docker compose run --rm dev uv run pytest tests/integration/test_context_engine.py
```

Run decision runtime tests:

```bash
docker compose run --rm dev uv run pytest tests/integration/test_decision_runtime_flow.py
```

Run safety watchdog tests:

```bash
docker compose run --rm dev uv run pytest tests/unit/test_safety_watchdog.py
```

Run adapter contract tests:

```bash
docker compose run --rm dev uv run pytest tests/unit/test_jsonl_adapter.py tests/unit/test_mqtt_adapter.py
```

Run NATS adapter contract tests:

```bash
docker compose run --rm dev uv run pytest tests/unit/test_nats_adapter.py
```

Run gateway API tests:

```bash
docker compose run --rm dev uv run pytest tests/integration/test_gateway_api.py
```

Regenerate Gateway OpenAPI:

```bash
docker compose run --rm dev make openapi
```

Regenerate Event AsyncAPI:

```bash
docker compose run --rm dev make asyncapi
```

Run deterministic scenario benchmarks:

```bash
docker compose run --rm dev make benchmark
```

CI runs the same core gates on GitHub Actions: environment check, tests, lint,
typecheck, schema export reproducibility, OpenAPI/AsyncAPI export
reproducibility, and a deterministic benchmark run.

Open a shell:

```bash
docker compose run --rm dev bash
```

Optional NATS broker for later event-bus demos:

```bash
docker compose --profile broker up -d nats
docker compose --profile broker down
```

## Development Rules

- Read `Masterplan.md` and `AGENTS.md` before architecture or interface changes.
- Keep OSIP schemas, bus, context engine, decision runtime, simulator, gateway, adapters, and SDK modular.
- Keep learning, training, model registry access, and model promotion out of the Reflex/Fast Path.
- Keep generated goals out of direct action paths; route them through policies, benchmarks, and Action Contracts.
- Keep tests simulation-first; no real hardware or external broker should be required for core tests.
- Public interfaces need typed models, validation, fixtures, negative tests, and docs.

## Open Source

- License: Apache-2.0, see `LICENSE`.
- Contribution guide: `CONTRIBUTING.md`.
- Vulnerability reporting: `SECURITY.md`.
