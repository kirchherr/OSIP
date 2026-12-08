# Robotics perception review pilot

**Use case:** a robotics team needs to diagnose why two pose estimators on an
internal robot or its simulation disagree about the same fixed marker. The deliverable is an
offline review tool: one attributable context result per input packet. The pilot
does not estimate ground truth, fuse a best pose, control a robot, or determine
that a workspace is safe.

## Run the acceptance case

Use an isolated developer machine with Docker Engine 28+ and Compose v2 with
`up --wait`. Start in the repository root. The first build needs registry and
dependency access; the running pilot needs neither a cloud account nor hardware.

```bash
docker compose -f compose.robotics.yaml up --build --wait
docker compose -f compose.robotics.yaml exec -T gateway python -m omnisense_gateway.pilot_review
```

The checker first sends an unregistered percept (must return 403), then registers
the two simulated capabilities and reviews three packets over HTTP:

| Packet | Expected context | Evidence IDs | Action proposals |
| --- | --- | --- | --- |
| `marker_a` | `context.marker_pose_observed` | `marker_a` | none |
| `marker_b` | `context.marker_pose_conflict` | `marker_a`, `marker_b` | none |
| `marker_late` | no event (arrived 150 ms after sampling, valid for 100 ms) | none | none |

Exit 0 and `"passed": true` mean the expected outcomes matched. Inspect
[`/v1/dashboard/snapshot`](http://127.0.0.1:8765/v1/dashboard/snapshot) for
the recent inputs and their poses. [Health](http://127.0.0.1:8765/healthz)
reports the active profile. For a busy host port, set `OSIP_PILOT_PORT`.
To produce a revision-bound benchmark bundle separately on a clean checkout:

```bash
docker compose run --rm dev make benchmark-publication BENCHMARK_SCENARIO_DIR=scenarios/physical-ai BENCHMARK_MANIFEST=build/robotics/latest.manifest.json BENCHMARK_JSON=build/robotics/latest.json BENCHMARK_MD=build/robotics/latest.md
```

## Review a team capture

Start a fresh session with `docker compose -f compose.robotics.yaml restart gateway`
and wait for `up --wait`. Send UTF-8 JSONL: one OSIP `model.capability` per
producer, then its `percept.packet` records in increasing arrival order. Only
these two types are allowed. The output is one full gateway response per
accepted percept. Replace the sample path with a converted team capture:

```bash
docker compose -f compose.robotics.yaml exec -T gateway python -m omnisense_gateway.pilot_review --trace-stdin < examples/robotics/marker.jsonl
```

PowerShell: `Get-Content examples/robotics/marker.jsonl -Encoding utf8 | docker compose -f compose.robotics.yaml exec -T gateway python -m omnisense_gateway.pilot_review --trace-stdin`.
The helper stops at the first error; previous records are not rolled back.
Limit: 1,000 records, 65,536 characters per line. This is a trusted-input
capture tool, not a rosbag reader or a live ROS node. Restart between runs.

**Input contract (profile 0.1).** Use modality `pose`, label
`robotics.marker.pose`, and the same `location.room` (simulation cell) for both
sources. This v0.1 routing field is **not** a coordinate frame. The claim value
gives `frame_id: map`, `child_frame_id: pilot_marker`, three finite
`position_m` components and a unit `orientation_xyzw` quaternion. Units and
orientation follow [ROS REP 103](https://github.com/ros-infrastructure/rep/blob/master/rep-0103.rst)
and [geometry_msgs/Quaternion](https://github.com/ros2/common_interfaces/blob/rolling/geometry_msgs/msg/Quaternion.msg);
transform into the shared frame before import. This is not a ROS wire message.

The pilot takes the newest active packet of each of at most two producers.
The evaluation clock is recorded packet arrival time, not the current machine
clock. Packet validity and the 1 s context window both apply. Profile checks
require usable quality and both claim confidence and explicit uncertainty
confidence of at least 0.8. Disagreement means separation above 5 cm or a
rotation difference above 5 degrees. These are fixture thresholds, not
calibrated sensor tolerances. An ambiguous same-source timestamp, missing
uncertainty, unsupported frame, invalid pose or excess sources yields no pose
event. No event does not distinguish every cause; inspect the original packet.
The mandatory Core global-risk fields are placeholders, not measured risks.

## Operating boundary

Single operator, synthetic fixtures or approved de-identified offline recordings
from internal robots or their simulations, one worker, in-memory
state. No authentication, tenant isolation, durable audit storage, live sensor
freshness guarantee or SLA. No public ingress, port forwarding or untrusted
containers on the pilot network. The Compose service publishes only to host
loopback, runs non-root with read-only filesystem and a memory limit. See
[Docker port publishing](https://docs.docker.com/engine/network/port-publishing/).
Use `docker compose -f compose.robotics.yaml logs gateway` for diagnosis and
`docker compose -f compose.robotics.yaml down` to stop. A restart loses the
session. Retain the source capture, output, configuration, commit and image ID
with the evaluation; to roll back, rebuild the last reviewed revision and replay.

## Release decision

For a team comparing tools on an approved internal recording, use the
[paired study kit](robotics-comparison.md): freeze independent reference labels,
run both tools, record human diagnosis times and score by percept ID.

| Gate | Required evidence | Status |
| --- | --- | --- |
| Local evaluation | Build from clean checkout; HTTP acceptance, invalid inputs, zero actions, replay the open fixture. | Automated in CI; no external validation implied. |
| Independent evaluation | Review an approved two-estimator capture from an internal robot or its simulation. Label disagreements before viewing either output. Record missed/extra conflicts and diagnosis time on the same frames. External reviewers, if used, need neither their own robots nor access to ours. | Open; no measured time saving claimed. |
| Follow-on pilot | The project owner uses the comparison and integration effort to decide whether to test another internal recording. Agree scope, data handling, evaluation limits and rollback before widening the pilot. | Open; stop or revise if the existing tool solves the task as well. |
| Shared deployment | Threat model, producer identity and authorization, admission and retention bounds, recovery/load tests on named hardware, vulnerability review, signed versioned image with SBOM, release and support owners. | Blocked pending evidence. No hardware control in this product scope. |
