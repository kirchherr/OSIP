import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from omnisense_pilot_study.__main__ import main
from omnisense_pilot_study.study import freeze, prepare, replay, score

EXAMPLE = Path(__file__).resolve().parents[2] / "examples/robotics/comparison/capture.jsonl"


def load(folder: Path, stem: str) -> dict[str, Any]:
    result = json.loads((folder / f"{stem}.json").read_bytes())
    assert isinstance(result, dict)
    return result


def save(folder: Path, stem: str, data: dict[str, Any]) -> None:
    (folder / f"{stem}.json").write_text(json.dumps(data), encoding="utf-8")


@pytest.fixture
def trial(tmp_path: Path) -> tuple[Path, str]:
    shutil.copyfile(EXAMPLE, tmp_path / "capture.jsonl")
    prepare(tmp_path)
    labels = load(tmp_path, "labels")
    labels["frames"] = dict(
        frame_1="no_conflict", frame_2="no_conflict", frame_3="conflict", frame_4="exclude"
    )
    save(tmp_path, "labels", labels)
    seal = freeze(tmp_path, "test-revision", "mock-baseline-1", 60)
    replay(tmp_path, seal)
    for arm in ("osip", "baseline"):
        sheet = load(tmp_path, arm)
        for i, row in enumerate(sheet["timing"].values(), 1):
            row.update(
                reviewer="R1", elapsed_s=10 * i, verdict="conflict" if i == 3 else "no_conflict"
            )
        if arm == "baseline":
            sheet["alerts"] = dict(frame_1=True, frame_2=False, frame_3=False, frame_4=False)
            sheet["timing"]["frame_1"]["elapsed_s"] = 17
            sheet["timing"]["frame_2"].update(verdict="timeout", elapsed_s=60)
            sheet["timing"]["frame_3"].update(verdict="no_conflict", elapsed_s=5)
        save(tmp_path, arm, sheet)
    return tmp_path, seal


def test_score_example(trial: tuple[Path, str]) -> None:
    folder, seal = trial
    assert main(["score", str(folder), "--seal", seal]) == 0
    report = load(folder, "report")
    assert score(folder, seal) == report
    assert (report["frames"], report["scored"], report["excluded"]) == (4, 3, 1)
    osip, baseline = (report["tools"][arm] for arm in ("osip", "baseline"))
    assert (osip["tp"], osip["tn"], osip["fp"], osip["fn"]) == (1, 2, 0, 0)
    assert (baseline["tp"], baseline["tn"], baseline["fp"], baseline["fn"]) == (0, 1, 1, 1)
    assert (baseline["false_alarm_rate"], baseline["miss_rate"]) == (0.5, 1)
    assert (baseline["timeouts"], baseline["incorrect_diagnoses"]) == (1, 1)
    assert report["median_paired_seconds_saved"] == 7 and report["correct_pairs"] == 1
    assert main(["score", str(folder), "--seal", seal]) != 0  # no overwrite


@pytest.mark.parametrize(
    "filename", ["capture.jsonl", "labels.json", "plan.json", "osip-responses.jsonl"]
)
def test_rejects_changed_inputs(trial: tuple[Path, str], filename: str) -> None:
    folder, seal = trial
    with (folder / filename).open("ab") as out:
        out.write(b" ")
    assert main(["score", str(folder), "--seal", seal]) != 0
    assert not (folder / "report.json").exists()


@pytest.mark.parametrize(
    "fault", ["missing", "extra", "null", "wrong_arm", "other_plan", "bad_timeout", "zero", "nan"]
)
def test_invalid_worksheets(trial: tuple[Path, str], fault: str) -> None:
    folder, seal = trial
    data = load(folder, "baseline")
    if fault == "missing":
        del data["alerts"]["frame_3"]
    elif fault == "extra":
        data["timing"]["other"] = data["timing"]["frame_3"]
    elif fault == "null":
        data["alerts"]["frame_3"] = None
    elif fault == "wrong_arm":
        data["arm"] = "osip"
    elif fault == "other_plan":
        data["plan_sha256"] = "a" * 64
    else:
        data["timing"]["frame_2"]["elapsed_s"] = {
            "bad_timeout": 59,
            "zero": 0,
            "nan": float("nan"),
        }[fault]
    save(folder, "baseline", data)
    assert main(["score", str(folder), "--seal", seal]) != 0


def test_duplicate_ids_and_unfinished_labels(tmp_path: Path) -> None:
    capture = tmp_path / "capture.jsonl"
    shutil.copyfile(EXAMPLE, capture)
    prepare(tmp_path)
    with pytest.raises(ValueError):
        freeze(tmp_path, "osip", "baseline", 60)
    assert not (tmp_path / "plan.json").exists()
    with capture.open("a", encoding="utf-8") as out:
        out.write(EXAMPLE.read_text(encoding="utf-8").splitlines()[-1] + "\n")
    with pytest.raises(ValueError, match="duplicate percept ID"):
        prepare(tmp_path)


def test_no_denominator_or_correct_pairs(tmp_path: Path) -> None:
    shutil.copyfile(EXAMPLE.parent.parent / "marker.jsonl", tmp_path / "capture.jsonl")
    prepare(tmp_path)
    labels = load(tmp_path, "labels")
    (key,) = labels["frames"]
    labels["frames"][key] = "no_conflict"
    save(tmp_path, "labels", labels)
    seal = freeze(tmp_path, "test", "test", 10)
    replay(tmp_path, seal)
    for arm in ("osip", "baseline"):
        sheet = load(tmp_path, arm)
        sheet["timing"][key] = {"reviewer": "test", "elapsed_s": 10, "verdict": "timeout"}
        if arm == "baseline":
            sheet["alerts"][key] = False
        save(tmp_path, arm, sheet)
    report = score(tmp_path, seal)
    assert report["tools"]["osip"]["miss_rate"] is None
    assert report["correct_pairs"] == 0 and report["median_paired_seconds_saved"] is None
