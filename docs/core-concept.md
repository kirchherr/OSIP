# OSIP Core Concept

**Decision, 7 December 2026: retain the contract boundary; drop the assumption
that every system must be built from separate specialist models.** OSIP's job
is to answer a narrower question: given this observation, in this profile,
under these stated conditions, which contract may the runtime propose, or why
must it abstain? Neither the model nor the transport decides permission.
These are not all implemented stages. The [December 2026 review](concept-review-2026-12-07.md)
records which claims are backed by tests.

```text
Implemented gateway: validated percept -> profile context -> contract checks -> proposal or block
Research paths: context -> optional goal hypothesis -> same contract checks
                action result + later observations -> offline outcome evaluation -> dataset
```

## What belongs in OSIP?

| Existing approach | Design decision |
| --- | --- |
| [W3C WoT Thing Description 1.1](https://www.w3.org/TR/wot-thing-description11/#actionaffordance) describes invocable device actions, inputs and outputs. | Reuse that description at a device adapter. Being able to invoke an action does not establish that the current evidence and profile permit OSIP to propose it. Do not build another device catalog in Core. |
| [ROS 2 Actions](https://design.ros2.org/articles/actions.html#goal-states) separates acceptance, execution, cancellation, feedback and result. | Leave this lifecycle to the execution adapter. An OSIP proposal is not an accepted ROS goal; even a successful device result is not proof of the desired environmental outcome. |
| [OpenVLA](https://arxiv.org/abs/2406.09246) demonstrates a learned vision-language-action policy; the [GEN-1 report](https://generalistai.com/blog/gen-1) describes a later general-purpose policy from its developer. | The interface separates responsibilities, not neural networks. A future adapter may translate model output into evidence or a candidate for an existing contract. Unsupported output must have no effect. Neither work establishes OSIP latency or safety. No VLA runtime is shipped here. |
| [Open X-Embodiment](https://github.com/google-deepmind/open_x_embodiment#dataset-structure) uses RLDS episodes across datasets. | Prefer an offline episode export over a new training storage format. Preserve OSIP-specific contract, rejection, evidence and feedback metadata. Never convert a proposal into a demonstration of an executed action. |

**When to use it.** A single sensor triggering one fixed operation may be better
served by a local rule. OSIP earns its extra layer when independent producers or
profiles must share evidence, replay the decision and explain a refusal. Hard
real-time motion control remains outside it; learning and goal generation are
optional consumers, not prerequisites for a useful runtime.

**How to challenge the decision.** Replay the same observations and explicit
facts through the gateway and the benchmark. Removing a required fact must block
the proposal without erasing the detected context. This is now tested with a
non-Rooms test bundle. Next, compare a direct profile rule with the OSIP path
on the same Rooms and observation-only Physical AI inputs: record decision
disagreements, missing evidence links and measured processing overhead separately.
If the second profile needs fictitious room semantics, or a direct rule supplies
the same audit trail at lower cost, narrow the shared interface instead of
claiming a universal robotics runtime. Today the scenario's room is not
automatically attached to a percept with no location.

## Core Responsibilities

- Define versioned message contracts.
- Validate payloads through JSON Schema and the Python reference models.
- Keep payload semantics independent from HTTP, NATS, MQTT, ROS 2, DDS, or any
  vendor SDK.
- Represent uncertainty, latency, validity windows, quality, evidence,
  contradictions, calibration, and action boundaries.
- Provide deterministic replay and benchmark hooks.
- Provide persistable context/world-model snapshots without making a database
  part of OSIP Core.
- Provide declarative model plug-in manifests before any model code is loaded
  or executed.
- Provide dashboard-ready runtime snapshots without coupling OSIP Core to a
  frontend framework.
- Provide hooks for goal hypotheses derived from surprise, epistemic value, and
  system health without turning them into direct action authority.
- Provide trace hooks for later experience datasets, model evaluation, and
  controlled model promotion.
- Keep tests simulation-first and hardware-free.

## Emergent Autonomy

Emergent autonomy is a bounded goal-generation layer between context/world
modeling and decision making. Its proposed output is an auditable `goal.packet` derived
from:

- prediction error or surprise,
- epistemic value or information gain,
- digital homeostasis or agency maintenance.

Generated goals are not permissions. They must be evaluated by Application
Profiles, policies, simulation/benchmark gates, and Action Contracts before any
proposal or command is emitted.

Surprise should usually produce an investigation goal first. For example, an
unexpected sensor shift can ask for more evidence or human confirmation before
it attempts to change the physical environment.

## Experience & Learning Layer

The proposed Learning Layer would turn OSIP runtime behavior into reviewable
training and evaluation material by linking `PerceptPacket`, `ContextUpdate`,
`ActionProposal`, `ActionCommand`, `ActionResult`, and later outcome or feedback
signals into versioned traces.

Learning is not part of the fast Reflex Layer. Learned models may improve future
fusion, calibration, anomaly detection, or action-success prediction only after
dataset documentation, provenance, benchmark replay, shadow-mode evaluation,
model-card documentation, registry approval, and rollback are defined.

Closed-loop sensory feedback is the proposed learning source. The exporter must link the state
before an action, the selected or blocked Action Contract, the post-action
percepts, the evaluated outcome, and the derived reward signal into one
experience tuple. That tuple can later feed three distinct model families:

- distilled student models for faster bounded reflex decisions,
- predictive world models for action dry-runs,
- reward or inverse-reinforcement models for reviewable profile objectives.

Reward signals remain explicit, uncertain artifacts. They are not treated as
ground truth until their source, delay, evaluator version, and confounders are
documented.

## Application Profiles

Applications attach to OSIP Core as profiles:

- `rooms`: intelligent rooms, buildings, ambient sensing, HVAC, lights, speakers,
  safety and comfort workflows.
- `physical-ai`: robots, embodied agents, mobile platforms, manipulators,
  autonomous systems, Sim2Real workflows, and physical safety bounds.
- `xxx`: a future profile slot for any domain that can be modeled as
  Perception -> Context -> Bounded Action.

Each profile owns:

- an `ApplicationProfile` implementation with metadata and profile id,
- domain vocabulary,
- example fixtures,
- scenarios and benchmarks,
- adapter recommendations,
- safety and governance notes,
- optional schema extensions,
- context fusion implementations registered through profile registries,
- profile decision policies and Action Contract bundles,
- acceptance tests.

## Core Boundary

OSIP Core must not absorb profile-specific implementation details.

Good core additions:

- generic message fields,
- versioning rules,
- validation helpers,
- model capability and plug-in manifest metadata,
- dashboard snapshot metadata,
- transport-neutral topics,
- action-contract primitives,
- goal packet primitives,
- replay metadata hooks.
- context graph snapshot metadata,
- experience trace metadata,
- dataset and model lifecycle primitives.

Profile-only additions:

- Brick-specific room labels,
- robot joint naming conventions,
- simulator-specific scene formats,
- vendor device APIs,
- context-fusion rules for one domain,
- decision-policy heuristics for one domain,
- learned models,
- model runtime loaders and plugin execution,
- profile-specific labels and outcomes for learning,
- profile-specific autonomy priorities and preference envelopes,
- hardware drivers.

When in doubt, put the detail in an application profile first. Promote it to
Core only when at least two profiles need the same concept.
