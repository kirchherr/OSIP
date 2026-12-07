"""Host-time observations, kept out of deterministic scenario reports."""

from pathlib import Path
from typing import Literal

from omnisense_osip.schemas import OSIPModel
from pydantic import Field

from omnisense_benchmarks.metrics import PercentileSummary, percentile_summary


class ProcessingSample(OSIPModel):
    scenario_id: str = Field(min_length=1)
    percept_id: str = Field(min_length=1)
    event_time_ms: int = Field(ge=0)
    reported_model_latency_ms: int = Field(ge=0)
    ingest_to_decision_ns: int = Field(ge=0)
    proposal_count: int = Field(ge=0)


class ProcessingReport(OSIPModel):
    version: Literal["benchmark-processing/0.1"] = "benchmark-processing/0.1"
    clock: Literal["perf_counter_ns"] = "perf_counter_ns"
    scope: Literal["in_process_ingest_to_decision"] = "in_process_ingest_to_decision"
    concurrent_percepts: Literal[1] = 1
    warmup_runs: Literal[0] = 0
    samples: tuple[ProcessingSample, ...]
    processing_ms: PercentileSummary

    def write(self, path: Path) -> None:
        path.write_text(self.model_dump_json(indent=2) + "\n", encoding="utf-8")

    @classmethod
    def from_samples(cls, samples: list[ProcessingSample]) -> "ProcessingReport":
        summary = percentile_summary(
            [sample.ingest_to_decision_ns / 1_000_000 for sample in samples]
        )
        return cls(samples=tuple(samples), processing_ms=summary)
