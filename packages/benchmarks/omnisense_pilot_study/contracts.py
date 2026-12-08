"""Versioned local study files. No changes to public OSIP messages."""

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

type Id = Annotated[str, Field(min_length=1)]
type Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
type Truth = Literal["conflict", "no_conflict", "exclude"]
type Arm = Literal["osip", "baseline"]


class StudyFile(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    version: Literal["robotics-comparison/1"]


class Plan(StudyFile):
    capture_sha256: Digest
    labels_sha256: Digest
    osip_version: Id
    baseline_version: Id
    timeout_s: Annotated[int, Field(gt=0)]


class Labels(StudyFile):
    capture_sha256: Digest
    frames: dict[Id, Truth]


class Timing(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    reviewer: Id
    verdict: Literal["conflict", "no_conflict", "timeout"]
    elapsed_s: Annotated[float, Field(gt=0, allow_inf_nan=False)]


class Worksheet(StudyFile):
    plan_sha256: Digest
    arm: Arm
    timing: dict[Id, Timing]
    # A missing baseline row is not a negative prediction.
    alerts: dict[Id, bool] | None = None

    @model_validator(mode="after")
    def check_arm(self) -> Self:
        if (self.arm == "baseline") != (self.alerts is not None):
            raise ValueError("only the baseline worksheet supplies manually mapped alerts")
        return self


class Replay(StudyFile):
    plan_sha256: Digest
    # Exactly one review response per input percept, in capture order.
    response_sha256: Digest
