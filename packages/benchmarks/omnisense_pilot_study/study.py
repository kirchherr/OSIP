"""Prepare, seal and score an offline, paired frame-level evaluation."""

import hashlib
import io
import json
from pathlib import Path
from statistics import median
from typing import Any, Final

from fastapi.testclient import TestClient
from omnisense_gateway.app import PerceptIngestResponse
from omnisense_gateway.pilot_review import review_trace
from omnisense_gateway.robotics_pilot import create_pilot

from omnisense_pilot_study.contracts import Arm, Labels, Plan, Replay, Worksheet

VERSION: Final = "robotics-comparison/1"


def _unique(items: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in items:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _parse(raw: bytes | str) -> Any:
    return json.loads(raw, object_pairs_hook=_unique)


def _digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _require_hash(raw: bytes, expected: str, name: str) -> None:
    if _digest(raw) != expected:
        raise ValueError(f"{name} changed or belongs to a different study")


def _write(path: Path, payload: object) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as out:
        json.dump(payload, out, indent=2, allow_nan=False)
        out.write("\n")


def _capture(folder: Path) -> tuple[bytes, list[str]]:
    path = folder / "capture.jsonl"
    if path.stat().st_size > 64 * 1024 * 1024:
        raise ValueError("pilot capture exceeds 64 MiB")
    raw = path.read_bytes()
    ids: list[str] = []
    seen: set[str] = set()
    for index, line in enumerate(io.StringIO(raw.decode("utf-8-sig")), 1):
        if index > 1000 or len(line) > 65536:
            raise ValueError("pilot capture exceeds record limits")
        record = _parse(line)
        kind = record.get("type") if isinstance(record, dict) else None
        if kind == "model.capability":
            continue
        if kind != "percept.packet":
            raise ValueError(f"line {index}: expected model.capability or percept.packet")
        key = record.get("id")
        if not isinstance(key, str) or not key or key in seen:
            raise ValueError(f"line {index}: missing or duplicate percept ID")
        ids.append(key)
        seen.add(key)
    if not ids:
        raise ValueError("capture must contain percept packets")
    return raw, ids


def _coverage(keys: set[str], ids: list[str], name: str) -> None:
    if keys != set(ids):
        raise ValueError(f"{name} must cover exactly the expected percept IDs")


def prepare(folder: Path) -> None:
    raw, ids = _capture(folder)
    _write(
        folder / "labels.json",
        {
            "version": VERSION,
            "capture_sha256": _digest(raw),
            "frames": dict.fromkeys(ids),
        },
    )


def _labels(raw: bytes, capture: bytes, ids: list[str]) -> Labels:
    labels = Labels.model_validate(_parse(raw))
    _require_hash(capture, labels.capture_sha256, "capture")
    _coverage(set(labels.frames), ids, "reference labels")
    if all(label == "exclude" for label in labels.frames.values()):
        raise ValueError("no scorable frames")
    return labels


def freeze(folder: Path, osip: str, baseline: str, timeout_s: int) -> str:
    capture, ids = _capture(folder)
    raw = (folder / "labels.json").read_bytes()
    _labels(raw, capture, ids)
    plan = Plan(
        version=VERSION,
        capture_sha256=_digest(capture),
        labels_sha256=_digest(raw),
        osip_version=osip,
        baseline_version=baseline,
        timeout_s=timeout_s,
    )
    files = [folder / f"{stem}.json" for stem in ("plan", "osip", "baseline")]
    if any(path.exists() for path in files):
        raise ValueError("freeze outputs already exist; do not overwrite a study")
    _write(files[0], plan.model_dump())
    seal = _digest(files[0].read_bytes())
    for arm in ("osip", "baseline"):
        sheet: dict[str, Any] = {
            "version": VERSION,
            "plan_sha256": seal,
            "arm": arm,
            "timing": {key: {"reviewer": "", "verdict": None, "elapsed_s": None} for key in ids},
        }
        if arm == "baseline":
            sheet["alerts"] = dict.fromkeys(ids)
        _write(folder / f"{arm}.json", sheet)
    return seal


def _plan(folder: Path, seal: str) -> Plan:
    raw = (folder / "plan.json").read_bytes()
    _require_hash(raw, seal, "plan")
    return Plan.model_validate(_parse(raw))


def replay(folder: Path, seal: str) -> None:
    plan = _plan(folder, seal)
    raw, _ = _capture(folder)
    _require_hash(raw, plan.capture_sha256, "capture")
    # A new app per capture: same HTTP handlers and import checks, no live
    # operator session to reset. Do not read labels or worksheets here.
    output = io.StringIO()
    with TestClient(create_pilot()) as client:
        review_trace(client, io.StringIO(raw.decode("utf-8-sig")), output)
    responses = output.getvalue().encode("utf-8")
    receipt = Replay(version=VERSION, plan_sha256=seal, response_sha256=_digest(responses))
    if (folder / "replay.json").exists():
        raise ValueError("replay receipt already exists")
    with (folder / "osip-responses.jsonl").open("xb") as stream:
        stream.write(responses)
    _write(folder / "replay.json", receipt.model_dump())


def _osip_alerts(folder: Path, seal: str, ids: list[str]) -> dict[str, bool]:
    receipt = Replay.model_validate(_parse((folder / "replay.json").read_bytes()))
    if receipt.plan_sha256 != seal:
        raise ValueError("wrong replay plan")
    raw = (folder / "osip-responses.jsonl").read_bytes()
    _require_hash(raw, receipt.response_sha256, "OSIP responses")
    alerts = {}
    for key, line in zip(ids, raw.splitlines(), strict=True):
        response = PerceptIngestResponse.model_validate(_parse(line))
        if response.percept_id != key or response.action_proposals:
            raise ValueError(f"invalid observation-only replay at {key}")
        alerts[key] = any(
            e.label == "context.marker_pose_conflict" for e in response.context.events
        )
    return alerts


def score(folder: Path, seal: str) -> dict[str, Any]:
    plan = _plan(folder, seal)
    capture, ids = _capture(folder)
    _require_hash(capture, plan.capture_sha256, "capture")
    raw = (folder / "labels.json").read_bytes()
    _require_hash(raw, plan.labels_sha256, "labels")
    labels = _labels(raw, capture, ids)
    osip_alerts = _osip_alerts(folder, seal, ids)
    included = [key for key in ids if labels.frames[key] != "exclude"]
    cases: dict[str, dict[str, Any]] = {k: {"reference": labels.frames[k]} for k in ids}
    tools = {}
    arms: tuple[Arm, Arm] = ("osip", "baseline")
    for arm in arms:
        sheet_raw = (folder / f"{arm}.json").read_bytes()
        sheet = Worksheet.model_validate(_parse(sheet_raw))
        if sheet.plan_sha256 != seal or sheet.arm != arm:
            raise ValueError(f"wrong plan or arm in {arm} worksheet")
        _coverage(set(sheet.timing), ids, f"{arm} timing")
        alerts = sheet.alerts if sheet.alerts is not None else osip_alerts
        _coverage(set(alerts), ids, f"{arm} alerts")
        counts = dict.fromkeys(("tp", "fp", "tn", "fn"), 0)
        seconds = []
        timeouts = wrong = 0
        for key in ids:
            timing = sheet.timing[key]
            if timing.elapsed_s > plan.timeout_s or (
                timing.verdict == "timeout" and timing.elapsed_s != plan.timeout_s
            ):
                raise ValueError(f"{arm}/{key}: time exceeds cap or timeout differs from cap")
            label = labels.frames[key]
            outcome = None
            if label != "exclude":
                outcome = (
                    ("tp" if alerts[key] else "fn")
                    if label == "conflict"
                    else ("fp" if alerts[key] else "tn")
                )
                counts[outcome] += 1
                if label == timing.verdict:
                    seconds.append(timing.elapsed_s)
                elif timing.verdict == "timeout":
                    timeouts += 1
                else:
                    wrong += 1
            cases[key][arm] = {"alert": alerts[key], "outcome": outcome, **timing.model_dump()}
        negatives = counts["fp"] + counts["tn"]
        positives = counts["fn"] + counts["tp"]
        tools[arm] = {
            "worksheet_sha256": _digest(sheet_raw),
            **counts,
            "false_alarm_rate": counts["fp"] / negatives if negatives else None,
            "miss_rate": counts["fn"] / positives if positives else None,
            "correct_diagnoses": len(seconds),
            "incorrect_diagnoses": wrong,
            "timeouts": timeouts,
            "median_correct_diagnosis_s": median(seconds) if seconds else None,
        }
    savings = []
    for key in included:
        a, b = cases[key]["osip"], cases[key]["baseline"]
        if a["verdict"] == b["verdict"] == labels.frames[key]:
            delta = b["elapsed_s"] - a["elapsed_s"]
            savings.append(delta)
            cases[key]["baseline_minus_osip_s"] = delta
    return {
        "version": VERSION,
        "plan_sha256": seal,
        "plan": plan.model_dump(),
        "osip_response_sha256": _digest((folder / "osip-responses.jsonl").read_bytes()),
        "frames": len(ids),
        "scored": len(included),
        "excluded": len(ids) - len(included),
        "tools": tools,
        "correct_pairs": len(savings),
        "median_paired_seconds_saved": median(savings) if savings else None,
        "cases": cases,
    }
