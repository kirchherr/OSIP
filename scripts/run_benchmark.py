from __future__ import annotations

import argparse
import asyncio
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

from omnisense_benchmarks import (
    BenchmarkArtifact,
    ScenarioBenchmarkRunner,
    build_publication_manifest,
    default_runtime_environment,
    write_publication_manifest,
    write_reports,
)
from omnisense_benchmarks.processing import ProcessingReport, ProcessingSample
from omnisense_benchmarks.provenance import read_checkout, sha256_file
from omnisense_benchmarks.publication import BenchmarkArtifactKind

ROOT = Path(__file__).resolve().parents[1]


async def _run(args: argparse.Namespace) -> int:
    scenario_dir = Path(args.scenario_dir)
    json_path = Path(args.json_output)
    markdown_path = Path(args.markdown_output)
    manifest_path = Path(args.manifest_output)
    checkout = read_checkout(ROOT)
    if args.git_commit is not None and args.git_commit != checkout.commit:
        raise ValueError(f"--git-commit does not match detected HEAD ({checkout.commit})")
    if args.git_dirty is not None and args.git_dirty != checkout.dirty:
        raise ValueError(f"Git worktree assertion differs from detected dirty={checkout.dirty}")
    paths: list[tuple[BenchmarkArtifactKind, Path, str]] = [
        ("json_report", json_path, "application/json"),
        ("markdown_report", markdown_path, "text/markdown"),
        ("publication_manifest", manifest_path, "application/json"),
    ]
    samples: list[ProcessingSample] | None = None
    if args.timing_output:
        paths.append(("processing_report", Path(args.timing_output), "application/json"))
        samples = []
    if len({path.name.casefold() for _, path, _ in paths}) != len(paths) or any(
        path.parent.resolve() != manifest_path.parent.resolve() or path.is_symlink()
        for _, path, _ in paths
    ):
        raise ValueError("use distinct sibling files for all benchmark outputs")
    scenario_names = tuple(args.scenario) if args.scenario else None

    runner = ScenarioBenchmarkRunner(scenario_dir, timing_samples=samples)
    result = await runner.run_suite(args.scenario)
    if read_checkout(ROOT) != checkout:
        raise ValueError("checkout changed during benchmark; rerun from a stable checkout")
    write_reports(
        result,
        json_path=json_path,
        markdown_path=markdown_path,
    )
    if samples is not None:
        report = ProcessingReport.from_samples(samples)
        report.write(Path(args.timing_output))
    manifest = build_publication_manifest(
        result,
        generated_at=datetime.now(UTC),
        git_commit=checkout.commit,
        git_dirty=checkout.dirty,
        project_version=args.project_version,
        artifacts=tuple(
            BenchmarkArtifact(
                kind=kind,
                path=path.name,
                media_type=media_type,
                sha256=None if kind == "publication_manifest" else sha256_file(path),
            )
            for kind, path, media_type in paths
        ),
        runtime_environment=default_runtime_environment(container=args.container),
        runtime_config={
            "scenario_dir": str(scenario_dir),
            "selected_scenarios": ",".join(scenario_names) if scenario_names else None,
            "deterministic_clock": True,
        },
        scenario_dir=scenario_dir,
        scenario_names=scenario_names,
    )
    write_publication_manifest(manifest, manifest_path)
    print(f"wrote_json={args.json_output}")
    print(f"wrote_markdown={args.markdown_output}")
    if samples is not None:
        print(f"wrote_processing={args.timing_output}")
    print(f"wrote_manifest={args.manifest_output}")
    print(f"passed={str(result.passed).lower()}")
    return 0 if result.passed else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Run deterministic OSIP scenario benchmarks.")
    parser.add_argument("--scenario-dir", default="scenarios")
    parser.add_argument("--json-output", default="build/benchmarks/latest.json")
    parser.add_argument("--markdown-output", default="build/benchmarks/latest.md")
    parser.add_argument("--manifest-output", default="build/benchmarks/latest.manifest.json")
    parser.add_argument("--timing-output", help="Separate monotonic processing-time JSON report")
    parser.add_argument("--scenario", action="append", help="Scenario YAML filename to include")
    parser.add_argument(
        "--project-version", default=os.environ.get("OSIP_PROJECT_VERSION", "0.1.0")
    )
    parser.add_argument(
        "--git-commit",
        default=os.environ.get("OSIP_BENCHMARK_GIT_COMMIT") or os.environ.get("GITHUB_SHA"),
    )
    parser.add_argument(
        "--git-dirty",
        action=argparse.BooleanOptionalAction,
        default=_env_bool("OSIP_BENCHMARK_GIT_DIRTY"),
    )
    parser.add_argument("--container", default=os.environ.get("OSIP_BENCHMARK_CONTAINER"))
    try:
        return asyncio.run(_run(parser.parse_args()))
    except (ValueError, OSError) as exc:
        print(f"benchmark failed: {exc}", file=sys.stderr)
        return 2


def _env_bool(name: str) -> bool | None:
    value = os.environ.get(name)
    if value is None:
        return None
    if value.strip().lower() in {"1", "true", "yes", "dirty"}:
        return True
    if value.strip().lower() in {"0", "false", "no", "clean"}:
        return False
    raise ValueError(f"invalid boolean in {name}")


if __name__ == "__main__":
    raise SystemExit(main())
