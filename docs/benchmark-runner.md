# Benchmark runner

The runner replays each scenario through its registered context and decision
profile. Only the scenario's [decision facts](scenario-replay.md#scenario-format)
can satisfy preconditions. Reports distinguish proposals, contract blocks and
watchdog activations; a proposal does not imply execution or an outcome.

## Run and verify

From a clean checkout:

```bash
docker compose run --rm dev make -j2 benchmark-publication
```

This writes `latest.json` (functional results), `latest.md`, the optional
`latest.processing.json` and `latest.manifest.json` under `build/benchmarks/`.
Make waits for the run before checking its artifacts, even with parallel jobs.
To recheck an existing bundle without regenerating it:

```bash
docker compose run --rm dev make benchmark-publication-check
```

For exploratory runs on uncommitted changes, pass
`BENCHMARK_PUBLICATION_FLAGS=--allow-dirty`. With the Python CLI,
`--scenario` selects a scenario; `--timing-output` opts into processing
measurement (Make and CI request it). All output files must be distinct siblings.

## Three different times

| Field | What it measures | Interpretation |
| --- | --- | --- |
| `first_context_latency_ms`, `first_action_proposal_latency_ms` in the functional report | Virtual offset of the first matching context or first proposal since scenario start | Deterministic scenario progression. Only this clock drives scenario latency gates. |
| `reported_model_latency_ms` in the processing report | Value supplied by the packet producer (`latency_ms`), simulated in replay | An input, not a local inference measurement. |
| `ingest_to_decision_ns` in the processing report | Elapsed host time from immediately before context ingestion to immediately after decision evaluation | Includes in-process bus work, including decisions with zero proposals. Excludes replay generation, HTTP ingestion, model inference, hardware and report I/O. |

`benchmark-processing/0.1` uses [Python's performance counter](https://docs.python.org/3.12/library/time.html#time.perf_counter_ns).
Each raw sample carries scenario/percept IDs, virtual event offset and proposal
count. The summary gives sample count and nearest-rank p50/p95/p99 in ms; no
samples means null percentiles. One pass, one percept at a time, no dedicated
warm-up. Timings are descriptive, not CI pass/fail thresholds. To compare a
direct rule against OSIP, use the same inputs, record host hardware and load,
repeat runs, and count deadline misses against an explicitly chosen deadline.
Five Rooms scenarios do not establish hard real-time performance.

## Publication manifest

`benchmark-publication/0.2` records HEAD and [worktree status](https://git-scm.com/docs/git-status)
before writing outputs, along with scenario IDs, profile versions, gate
results, optional Sim2Real metadata, environment, acceptance criteria and
limitations. The checker requires a passing suite, a full commit ID matching
its own checkout and a clean tree both at generation and verification
(including non-ignored untracked files). Git assertions such as
`--git-commit "$GITHUB_SHA" --no-git-dirty` cannot override detection. Without
a Git checkout the run is marked unknown and dirty, not publishable by default.

Every listed report is bound by SHA-256 over its exact file bytes. The manifest
references itself by filename, without a circular hash. Move the bundle as a
unit without converting line endings. This detects stale or changed files; it
does not authenticate a publisher who can replace both manifest and reports,
nor prove the origin of external scenario inputs or installed dependencies.
Use tracked scenarios, the lockfile and a trusted clean checkout for release.

**Migration from 0.1:** archived examples in `docs/results/` remain historical.
Create a new run at a revision containing the new runner; do not relabel old
manifests or backfill guessed hashes. New reports use sibling filenames rather
than working-directory paths. OSIP messages and scenario gates did not change.
