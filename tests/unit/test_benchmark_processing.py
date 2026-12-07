from pathlib import Path

import pytest
from omnisense_benchmarks import ScenarioBenchmarkRunner
from omnisense_benchmarks.processing import ProcessingReport, ProcessingSample
from pydantic import ValidationError

SCENARIOS = Path(__file__).resolve().parents[2] / "scenarios"


async def test_timing_keeps_all_percepts_and_does_not_change_replay(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    samples: list[ProcessingSample] = []
    ticks = iter(range(0, 1_000_000, 321))
    monkeypatch.setattr("omnisense_benchmarks.runner.perf_counter_ns", lambda: next(ticks))
    baseline = await ScenarioBenchmarkRunner(SCENARIOS).run_suite()
    measured = await ScenarioBenchmarkRunner(SCENARIOS, timing_samples=samples).run_suite()
    assert baseline.as_dict() == measured.as_dict()
    assert len(samples) == sum(scenario.percept_count for scenario in measured.scenarios)
    assert {s.ingest_to_decision_ns for s in samples} == {321}
    assert any(s.event_time_ms > 0 for s in samples)
    assert {bool(s.proposal_count) for s in samples} == {False, True}
    report = ProcessingReport.from_samples(samples)
    assert report.processing_ms.p95_ms == 0.000321
    assert report == ProcessingReport.model_validate_json(report.model_dump_json())
    with pytest.raises(ValidationError):
        ProcessingSample.model_validate(samples[0].model_dump() | {"ingest_to_decision_ns": -1})
