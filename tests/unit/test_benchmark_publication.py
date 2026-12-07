from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from omnisense_benchmarks import (
    BenchmarkArtifact,
    BenchmarkPublicationGate,
    BenchmarkPublicationGatePolicy,
    BenchmarkPublicationManifest,
    BenchmarkRuntimeEnvironment,
    ScenarioBenchmarkRunner,
    build_publication_manifest,
    write_publication_manifest,
)
from omnisense_benchmarks.provenance import Checkout, sha256_file
from pydantic import ValidationError

SCENARIO_DIR = Path(__file__).resolve().parents[2] / "scenarios"
HEAD = "a" * 40


@pytest.fixture
async def manifest(tmp_path: Path) -> BenchmarkPublicationManifest:
    result = await ScenarioBenchmarkRunner(SCENARIO_DIR).run_suite(["fall_candidate.yaml"])
    report = tmp_path / "report.json"
    report.write_text("{}", encoding="utf-8")
    markdown = tmp_path / "report.md"
    markdown.write_text("# Report", encoding="utf-8")
    manifest = build_publication_manifest(
        result,
        generated_at=datetime.now(UTC),
        git_commit=HEAD,
        git_dirty=False,
        project_version="0.1.0",
        artifacts=(
            BenchmarkArtifact(
                kind="json_report",
                path=report.name,
                media_type="application/json",
                sha256=sha256_file(report),
            ),
            BenchmarkArtifact(
                kind="markdown_report",
                path=markdown.name,
                media_type="text/markdown",
                sha256=sha256_file(markdown),
            ),
            BenchmarkArtifact(
                kind="publication_manifest", path="manifest.json", media_type="application/json"
            ),
        ),
        runtime_environment=BenchmarkRuntimeEnvironment(
            python="3.12.0", platform="test-platform", container="test-container"
        ),
        scenario_dir=SCENARIO_DIR,
        scenario_names=("fall_candidate.yaml",),
    )
    write_publication_manifest(manifest, tmp_path / "manifest.json")
    return manifest


def test_publication_evidence(manifest: BenchmarkPublicationManifest, tmp_path: Path) -> None:
    path = tmp_path / "manifest.json"
    assert BenchmarkPublicationManifest.model_validate_json(path.read_bytes()) == manifest
    assert manifest.manifest_version == "benchmark-publication/0.2"
    assert manifest.osip_schema_version == "osip/0.1"
    assert manifest.scenario_count == 1
    assert manifest.scenario_ids == ("fall_candidate",)
    assert manifest.application_profiles == ("rooms",)
    assert manifest.runtime_environment.container == "test-container"
    assert manifest.scenario_evidence[0].expected_contexts == ("context.possible_fall",)
    assert manifest.scenario_evidence[0].proposed_actions == (
        "action.room.speaker.ask_help_needed",
    )
    decision = BenchmarkPublicationGate().evaluate(
        manifest, manifest_path=path, checkout=Checkout(HEAD, False)
    )
    assert decision.ready and decision.reasons == ()
    assert "report_sha256" in decision.checked_criteria


def test_rejects_inconsistent_evidence(manifest: BenchmarkPublicationManifest) -> None:
    with pytest.raises(ValidationError, match="scenario_ids"):
        BenchmarkPublicationManifest.model_validate(manifest.model_dump() | {"scenario_ids": ["x"]})


@pytest.mark.parametrize("kind", ["changed", "missing"])
def test_blocks_invalid_report(
    manifest: BenchmarkPublicationManifest, tmp_path: Path, kind: str
) -> None:
    report = tmp_path / "report.json"
    if kind == "changed":
        report.write_bytes(b"modified")
    else:
        report.unlink()
    decision = BenchmarkPublicationGate().evaluate(
        manifest, manifest_path=tmp_path / "manifest.json", checkout=Checkout(HEAD, False)
    )
    assert not decision.ready and "missing or mismatched report: report.json" in decision.reasons


@pytest.mark.parametrize(
    ("recorded", "checkout", "reason"),
    [
        (Checkout(HEAD, True), Checkout(HEAD, False), "git worktree must be clean"),
        (Checkout(HEAD, False), Checkout(HEAD, True), "verification checkout must be clean"),
        (
            Checkout(HEAD, False),
            Checkout("b" * 40, False),
            "manifest revision differs from checkout HEAD",
        ),
        (Checkout("local", False), Checkout("local", False), "git_commit must be known"),
    ],
)
def test_blocks_invalid_revision(
    manifest: BenchmarkPublicationManifest,
    tmp_path: Path,
    recorded: Checkout,
    checkout: Checkout,
    reason: str,
) -> None:
    decision = BenchmarkPublicationGate().evaluate(
        manifest.model_copy(update={"git_commit": recorded.commit, "git_dirty": recorded.dirty}),
        manifest_path=tmp_path / "manifest.json",
        checkout=checkout,
    )
    assert not decision.ready and reason in decision.reasons


def test_local_review_still_requires_artifacts(
    manifest: BenchmarkPublicationManifest, tmp_path: Path
) -> None:
    manifest = manifest.model_copy(update={"git_commit": "unknown", "git_dirty": True})
    gate = BenchmarkPublicationGate(
        BenchmarkPublicationGatePolicy(require_clean_git=False, require_known_git_commit=False)
    )
    path = tmp_path / "manifest.json"
    checkout = Checkout("unknown", True)
    assert gate.evaluate(manifest, manifest_path=path, checkout=checkout).ready
    incomplete = manifest.model_copy(update={"artifacts": manifest.artifacts[:1]})
    assert not gate.evaluate(incomplete, manifest_path=path, checkout=checkout).ready


@pytest.mark.parametrize("path", ["../report.json", "/report.json", "C:\\report.json"])
def test_artifacts_cannot_reference_other_directories(path: str) -> None:
    with pytest.raises(ValidationError):
        BenchmarkArtifact(
            kind="json_report", path=path, media_type="application/json", sha256="0" * 64
        )
