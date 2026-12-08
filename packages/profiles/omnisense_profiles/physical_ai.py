"""Observation-only reference profile for a stationary fiducial in simulation."""

import math
from dataclasses import dataclass, field
from datetime import datetime
from typing import Annotated, Literal, Never, Self

from omnisense_context.interfaces import ContextFusion
from omnisense_decision import ActionContractRegistry, ContractMatch, DecisionProfile
from omnisense_osip import ActionContract, ContextEvent, ContextUpdate, GlobalRisk, PerceptPacket
from omnisense_osip.schemas import EvidenceRef, OSIPModel, Uncertainty
from pydantic import Field, ValidationError, model_validator

from omnisense_profiles.interfaces import ApplicationProfileMetadata

POSE = "robotics.marker.pose"
OBSERVED = "context.marker_pose_observed"
CONFLICT = "context.marker_pose_conflict"
type Component = Annotated[float, Field(strict=True, allow_inf_nan=False)]


class MarkerPose(OSIPModel):
    """Pose of the pilot's single fixed marker; both units and frame are explicit."""

    frame_id: Literal["map"]
    child_frame_id: Literal["pilot_marker"]
    position_m: tuple[Component, Component, Component]
    orientation_xyzw: tuple[Component, Component, Component, Component]

    @model_validator(mode="after")
    def normalized(self) -> Self:
        if not math.isclose(math.hypot(*self.orientation_xyzw), 1.0, abs_tol=1e-6):
            raise ValueError("orientation_xyzw must be a unit quaternion")
        return self

    def disagrees(self, other: Self) -> bool:
        # q and -q denote the same orientation. Compare the shortest rotation.
        a, b = self.orientation_xyzw, other.orientation_xyzw
        cosine = abs(sum(x * y for x, y in zip(a, b, strict=True))) / (
            math.hypot(*a) * math.hypot(*b)
        )
        return math.dist(self.position_m, other.position_m) > 0.05 or 2 * math.acos(
            min(1.0, cosine)
        ) > math.radians(5)


class MarkerFusion:
    profile_id = "physical-ai"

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
            room=room,
            time_window_ms=time_window_ms,
            events=self._events(percepts),
            # The required v0.1 fields are placeholders, not estimated physical risk.
            global_risk=GlobalRisk(safety=0, comfort=0, maintenance=0),
        )

    def _events(self, percepts: list[PerceptPacket]) -> list[ContextEvent]:
        observations: list[tuple[MarkerPose, EvidenceRef]] = []
        latest: dict[str, PerceptPacket] = {}
        ambiguous: set[str] = set()
        for packet in percepts:
            if not any(claim.label == POSE for claim in packet.claims):
                continue
            previous = latest.get(packet.source_model)
            if previous is None or packet.timestamp > previous.timestamp:
                latest[packet.source_model] = packet
                ambiguous.discard(packet.source_model)
            elif packet.timestamp == previous.timestamp and packet != previous:
                ambiguous.add(packet.source_model)
        if ambiguous or len(latest) > 2:
            return []
        for packet in latest.values():
            if sum(claim.label == POSE for claim in packet.claims) != 1:
                return []
            for claim in packet.claims:
                if claim.label != POSE:
                    continue
                confidence = claim.uncertainty.confidence if claim.uncertainty else None
                if (
                    packet.modality != "pose"
                    or packet.quality.status != "usable"
                    or confidence is None
                    or min(confidence, claim.confidence) < 0.8
                ):
                    return []
                try:
                    pose = MarkerPose.model_validate(claim.value)
                except ValidationError:
                    return []
                observations.append(
                    (
                        pose,
                        EvidenceRef(
                            source_type="percept.packet",
                            source_id=packet.id,
                            claim_label=POSE,
                            source_model=packet.source_model,
                            timestamp=packet.timestamp,
                            confidence=min(confidence, claim.confidence),
                        ),
                    )
                )
        if not observations:
            return []
        refs = [ref for _, ref in observations]
        conflict = len(observations) == 2 and observations[0][0].disagrees(observations[1][0])
        confidence = min(ref.confidence for ref in refs if ref.confidence is not None)
        return [
            ContextEvent(
                label=CONFLICT if conflict else OBSERVED,
                confidence=confidence,
                urgency=0,
                evidence=[POSE],
                evidence_refs=refs,
                contradictions=[POSE] if conflict else [],
                contradiction_refs=refs if conflict else [],
                uncertainty=Uncertainty(confidence=confidence),
            )
        ]


class ObserveOnly:
    profile_id = "physical-ai"

    def matches(
        self, context: ContextUpdate, registry: ActionContractRegistry
    ) -> list[ContractMatch]:
        return []

    def priority(self, event: ContextEvent, contract: ActionContract) -> Never:
        raise RuntimeError("observation-only profile has no actions")

    def requires_confirmation(self, contract: ActionContract) -> Never:
        raise RuntimeError("observation-only profile has no actions")

    def reason(self, event: ContextEvent, contract: ActionContract) -> Never:
        raise RuntimeError("observation-only profile has no actions")


@dataclass(frozen=True, slots=True)
class PhysicalAIProfile:
    profile_id: str = "physical-ai"
    metadata: ApplicationProfileMetadata = ApplicationProfileMetadata(
        profile_id="physical-ai",
        display_name="Physical AI: marker observation",
        version="0.1",
        domain="Robot simulation",
        description="Audit stationary fiducial observations; no actuators.",
        standards=("ROS REP 103",),
    )
    context_fusion: ContextFusion = field(default_factory=MarkerFusion)
    decision_profile: DecisionProfile = field(
        default_factory=lambda: DecisionProfile(
            profile_id="physical-ai",
            policy=ObserveOnly(),
            contracts=(),
        )
    )
