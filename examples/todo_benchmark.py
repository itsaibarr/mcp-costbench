"""A new benchmark in one file: a to-do list served over MCP, compared on the loop and the program writer.

    ANTHROPIC_API_KEY=... uv run python examples/todo_benchmark.py --out runs/todo --budget-usd 0.50

A benchmark is any class with the members of `mcp_costbench.benchmark.Benchmark`: a system prompt, a "today", a
fresh MCP server per request that logs its tool calls and writes its end state, and a grader. This one runs the
server in-process; `mcp_costbench.benchmarks.workbench` shows the same contract with a subprocess server.
"""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import json
from pathlib import Path
from typing import Any

from fastmcp import FastMCP
from fastmcp.client.transports import ClientTransport, FastMCPTransport

from mcp_costbench.arms.loop import LoopArm
from mcp_costbench.arms.program import ProgramArm
from mcp_costbench.benchmark import Request
from mcp_costbench.budget import Budget
from mcp_costbench.config import PAPER_MODEL
from mcp_costbench.llm import anthropic_client
from mcp_costbench.runner import PairedRun

START = ["buy milk", "call the bank", "book dentist"]

REQUESTS = [
    Request(id="todo-1", task="Remove everything about the bank from my list.", template_id="remove",
            action_required=True, expected=["buy milk", "book dentist"]),
    Request(id="todo-2", task="Add 'pay rent' unless it is already on the list.", template_id="add",
            action_required=True, expected=[*START, "pay rent"]),
    Request(id="todo-3", task="Is the dentist on my list? Don't change anything.", template_id="ask",
            action_required=False, expected=START),
]  # fmt: skip


class TodoBenchmark:
    name = "todo"
    system_prompt = "You manage the user's to-do list with the tools given. Act without asking for confirmation."
    today = dt.date(2026, 1, 1)
    fresh_state = True  # server() builds a new list from START for every request

    def server(self, call_log: Path, end_state: Path) -> ClientTransport:
        items = list(START)
        server = FastMCP("todo")

        def log(tool: str, args: dict[str, Any]) -> None:
            with call_log.open("a") as f:
                f.write(json.dumps({"tool": tool, "args": args}) + "\n")
            end_state.write_text(json.dumps(items))  # in-process: no shutdown hook, so keep it current

        @server.tool(annotations={"readOnlyHint": True})
        def list_items() -> list[str]:
            """All items on the list, in order."""
            log("list_items", {})
            return items

        @server.tool
        def add_item(text: str) -> str:
            """Append an item to the list."""
            items.append(text)
            log("add_item", {"text": text})
            return "added"

        @server.tool
        def remove_item(text: str) -> str:
            """Remove the item with exactly this text."""
            if text not in items:
                raise ValueError(f"no item {text!r}")
            items.remove(text)
            log("remove_item", {"text": text})
            return "removed"

        end_state.write_text(json.dumps(items))
        return FastMCPTransport(server)

    def grade(self, request: Request, call_log: Path, end_state: Path | None) -> dict[str, Any]:
        final = json.loads(end_state.read_text()) if end_state else None
        log = [json.loads(x) for x in call_log.read_text().splitlines()] if call_log.exists() else []
        writes = sum(e["tool"] != "list_items" for e in log)  # failed calls raise before they are logged
        return {"correct": final == request.expected, "n_tool_calls": len(log), "n_writes": writes}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--budget-usd", type=float, required=True)
    a = p.parse_args()
    bench, llm = TodoBenchmark(), anthropic_client()
    arms = (
        LoopArm(PAPER_MODEL, llm, bench.system_prompt, label="loop"),
        ProgramArm(PAPER_MODEL, llm, bench.system_prompt, today=bench.today, label="program"),
    )
    run = PairedRun(bench, arms, a.out, Budget(a.budget_usd, a.out / "spend.jsonl"), pair_every=1)
    asyncio.run(run.run(REQUESTS))
    for label, records in zip(("loop", "program"), run.records(), strict=True):
        for r in records.values():
            print(f"{label:8} {r['id']}  success={r['success']}  ${r['usd']:.4f}  {r['wall_s']:.1f}s")


if __name__ == "__main__":
    main()
