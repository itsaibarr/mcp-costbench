"""Which code a run ran: recorded at every launch, checked against a freeze commit by the report."""

from __future__ import annotations

import datetime as dt
import json
import subprocess
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
"""The source checkout this package runs from (git calls run here, whatever the working directory)."""

CODE_PATHS = ("src", "vendor", "benchmarks", "pyproject.toml", "uv.lock")
"""Everything that decides a run's result: the harness, the benchmark and its grader, the request sets and the
locked dependencies. Docs and spend logs may change after a freeze."""


def git(*args: str, repo: Path = REPO_ROOT) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=False)


def log_launch(out: Path, args: dict[str, Any], repo: Path = REPO_ROOT) -> None:
    """Append one line per launch (resumes included) to `<out>/meta.jsonl`: the commit, whether the code paths had
    uncommitted changes, and the launch arguments."""
    commit, dirty = "", True  # unknown: a confirmatory report will call the launch not frozen
    try:
        top = git("rev-parse", "--show-toplevel", repo=repo).stdout.strip()
        if top and Path(top).resolve() == repo.resolve():  # not some other repository the package sits inside
            commit = git("rev-parse", "HEAD", repo=repo).stdout.strip()
            status = git("status", "--porcelain", "--untracked-files=all", "--", *CODE_PATHS, repo=repo)
            dirty = bool(status.stdout.strip())
    except OSError:  # no git installed
        pass
    line = {"commit": commit, "dirty": dirty, "args": args, "started": dt.datetime.now().isoformat()}
    with (out / "meta.jsonl").open("a") as f:
        f.write(json.dumps(line) + "\n")


def load_launches(run: Path) -> list[dict[str, Any]]:
    path = run / "meta.jsonl"
    return [json.loads(x) for x in path.read_text().splitlines()] if path.exists() else []


def same_code(freeze: str, commit: str, repo: Path = REPO_ROOT) -> bool:
    """The launch ran the frozen code: the same commit, or no change to the code paths between the two."""
    if commit == freeze:
        return True
    return (
        bool(commit)
        and git("diff", "--quiet", "--end-of-options", freeze, commit, "--", *CODE_PATHS, repo=repo).returncode == 0
    )
