"""WorkBench (Styles et al., 2024) as an mcp-costbench benchmark: office tasks over email, calendar, analytics,
CRM and project-management tools, graded on the final database state."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any

from fastmcp.client.transports import StdioTransport

from mcp_costbench.benchmark import Request
from mcp_costbench.benchmarks.workbench.sandbox import canon, graded_actions
from mcp_costbench.benchmarks.workbench.vendor import DEFAULT_ROOT, REPO_ROOT, load
from mcp_costbench.config import ProgramConfig

DEFAULT_SPLITS = REPO_ROOT / "benchmarks" / "workbench" / "splits"

# Test 1's program-writer rules: the generic rules plus two hints about WorkBench's tools (empty lookups return a
# message string; searches return at most 5 items). Test 2 dropped them for the generic rules plus shape memory.
TEST1_RULES = """You complete the user's request by writing ONE Python program, run once, with no human in the loop.
Each function below calls a tool and returns its parsed JSON result (list, dict or str); a failing call raises ToolError.
A lookup that finds nothing returns a message str, not a list: check isinstance(r, list) before indexing.
Look up what you need, decide with if/for in code, then act. Searches return at most 5 items, so narrow them (dates,
names) or page by date when you need more. `datetime`, `timedelta`, `re` and `json` are available; no imports.
Reply with only a ```python block: short code, no comments, no print. If nothing should be done, the program is `pass`."""

TEST1_PROGRAM = ProgramConfig(rules=TEST1_RULES, shape_memory=False, review=False, result_chars=400)
"""Test 1 as launched (commit 60133915): its repair prompt showed 400 characters of each tool result; Test 2's code,
and the as-run snapshot, show 1,000."""


class WorkBench:
    name = "workbench"
    fresh_state = True
    """Each request gets a new server process that loads WorkBench's starting data."""

    def __init__(self, root: Path = DEFAULT_ROOT, splits_dir: Path = DEFAULT_SPLITS):
        self.root, self.splits_dir = root, splits_dir
        self.wb = load(root)
        now = self.wb.current_time
        self.today: dt.date = now.date()
        # WorkBench Revisited's native tool-calling prompt with act_without_confirmation
        # (src/evals/inference.py datetime prefix + src/evals/agent.py ACT_WITHOUT_CONFIRMATION_SUFFIX).
        self.system_prompt = (
            f"Today's date is {now.strftime('%A')}, {now.date()} and the current time is {now.time()}. "
            "Remember the current date and time when completing tasks. "
            "Meetings must not start before 9am or end after 6pm."
            " Do not ask for confirmation before executing actions."
            " Execute actions immediately and continue until the task is fully complete."
            " Do not stop after a search or lookup step."
        )

    def server(self, call_log: Path, end_state: Path) -> StdioTransport:
        args = ["-m", "mcp_costbench.benchmarks.workbench.server", "--call-log", str(call_log)]
        args += ["--end-state", str(end_state), "--root", str(self.root)]
        # keep_alive=False: the server stops (and writes its end state) when the request's client closes, not
        # whenever the client is garbage-collected
        env = {"PATH": os.environ.get("PATH", "")}
        return StdioTransport(command=sys.executable, args=args, env=env, keep_alive=False)

    def grade(self, request: Request, call_log: Path, end_state: Path | None) -> dict[str, Any]:
        """WorkBench's own correctness and side-effect checks on the server-logged calls, plus a consistency check:
        the live end state must equal WorkBench's replay of those calls."""
        log = [json.loads(x) for x in call_log.read_text().splitlines()] if call_log.exists() else []
        actions = graded_actions(log)
        correct = bool(self.wb.is_correct(actions, request.expected, ""))
        out: dict[str, Any] = {
            "correct": correct,
            "side_effects": bool(self.wb.has_side_effects(actions, correct)),
            "n_tool_calls": len(log),
            "n_tool_errors": sum(e["is_error"] for e in log),
            "n_writes": sum(e["write"] and not e["is_error"] for e in log),
        }
        if end_state is not None:
            live = json.loads(end_state.read_text())
            _, replay = self.wb.replay_actions(actions)
            out["live_state_consistent"] = all(
                canon(live[n]["data"]) == canon(df.values.tolist()) for n, df in replay.items()
            )
        return out

    def requests(self, split: str) -> list[Request]:
        """Requests of one split file (`<splits_dir>/<split>.jsonl`), in file order."""
        rows = [json.loads(x) for x in (self.splits_dir / f"{split}.jsonl").read_text().splitlines()]
        return [to_request(r) for r in rows]

    def stream(self, splits: str) -> list[Request]:
        """The paper's request stream: the named splits (comma-separated) in sha256("stream:" + id) order. The test
        stream leaves out FDEV, the development subset drawn from it."""
        names = splits.split(",")
        fdev = {r.id for r in self.requests("fdev")} if "test" in names else set()
        rows = [r for s in names for r in self.requests(s) if not (s == "test" and r.id in fdev)]
        return sorted(rows, key=lambda r: hashlib.sha256(("stream:" + r.id).encode()).hexdigest())


def to_request(row: dict[str, Any]) -> Request:
    extra: dict[str, Any] = {k: row[k] for k in ("cls", "holdout", "domains") if k in row}
    return Request(
        id=row["id"],
        task=row["task"],
        template_id=row["template_id"],
        action_required=bool(row.get("action_required", row["outcome"])),
        expected=row["outcome"],
        split=row.get("split"),
        extra=extra,
    )
