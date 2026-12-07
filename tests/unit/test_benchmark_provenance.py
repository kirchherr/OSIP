import shutil
import subprocess  # noqa: S404
from pathlib import Path

from omnisense_benchmarks.provenance import Checkout, read_checkout


def test_checkout_tracks_real_head_and_untracked_changes(tmp_path: Path) -> None:
    assert read_checkout(tmp_path) == Checkout("unknown", True)
    executable = shutil.which("git")
    assert executable is not None, "benchmark publication tests require Git"

    def git(*args: str) -> str:
        return subprocess.check_output(  # noqa: S603
            [
                executable,
                "-c",
                "user.name=OSIP test",
                "-c",
                "user.email=osip@example.invalid",
                "-c",
                "commit.gpgSign=false",
                *args,
            ],
            cwd=tmp_path,
            text=True,
        ).strip()

    git("init", "--quiet")
    assert read_checkout(tmp_path) == Checkout("unknown", True)
    git("commit", "--allow-empty", "-m", "baseline")
    head = git("rev-parse", "HEAD")
    assert read_checkout(tmp_path) == Checkout(head, False)
    (tmp_path / "input.txt").write_text("untracked input", encoding="utf-8")
    assert read_checkout(tmp_path) == Checkout(head, True)
    git("add", "input.txt")
    assert read_checkout(tmp_path) == Checkout(head, True)
