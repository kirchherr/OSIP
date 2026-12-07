"""Local evidence for benchmark publication, never used in the runtime path."""

import hashlib
import subprocess  # noqa: S404
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Checkout:
    commit: str
    dirty: bool


def read_checkout(root: Path) -> Checkout:
    root = root.resolve()
    if not (root / ".git").exists():
        return Checkout("unknown", True)
    git = ["git", "-c", f"safe.directory={root.as_posix()}", "--no-optional-locks"]
    try:
        commit = subprocess.check_output(  # noqa: S603
            [*git, "rev-parse", "--verify", "HEAD^{commit}"],
            cwd=root,
            stderr=subprocess.PIPE,
            timeout=15,
        )
        status = subprocess.check_output(  # noqa: S603
            [
                *git,
                "status",
                "--porcelain=v1",
                "--untracked-files=normal",
                "--ignore-submodules=none",
            ],
            cwd=root,
            stderr=subprocess.PIPE,
            timeout=30,
        )
        return Checkout(commit.decode("ascii").strip(), bool(status))
    except (OSError, UnicodeError, subprocess.SubprocessError):
        return Checkout("unknown", True)


def sha256_file(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()
