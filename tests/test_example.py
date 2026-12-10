"""The README's example benchmark runs end to end on both arms (scripted model, no API calls)."""

from __future__ import annotations

import asyncio
import importlib.util
import sys
from pathlib import Path
from types import ModuleType

from mcp_costbench.arms.loop import LoopArm
from mcp_costbench.arms.program import ProgramArm
from mcp_costbench.budget import Budget
from mcp_costbench.config import PAPER_MODEL
from mcp_costbench.report import compare
from mcp_costbench.runner import PairedRun
from tests.golden.fake import ScriptedModel


def load_example() -> ModuleType:
    path = Path(__file__).parents[1] / "examples" / "todo_benchmark.py"
    spec = importlib.util.spec_from_file_location("todo_benchmark", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["todo_benchmark"] = module
    spec.loader.exec_module(module)
    return module


def test_example_benchmark_on_both_arms(tmp_path: Path) -> None:
    todo = load_example()
    bench = todo.TodoBenchmark()
    loop_model = ScriptedModel(
        [
            {"blocks": [{"type": "tool_use", "name": "remove_item", "input": {"text": "call the bank"}}]},
            {"blocks": [{"type": "text", "text": "Done."}]},
        ]
    )
    program = '```python\nfor item in list_items():\n    if "bank" in item:\n        remove_item(text=item)\n```'
    program_model = ScriptedModel([{"blocks": [{"type": "text", "text": program}]}])
    arms = (
        LoopArm(PAPER_MODEL, loop_model, bench.system_prompt, label="loop"),
        ProgramArm(PAPER_MODEL, program_model, bench.system_prompt, today=bench.today, label="program"),
    )
    run = PairedRun(bench, arms, tmp_path, Budget(1.0, tmp_path / "spend.jsonl"), pair_every=1)
    asyncio.run(run.run(todo.REQUESTS[:1]))
    loop, prog = run.records()
    assert loop["todo-1"]["success"]
    assert prog["todo-1"]["success"]
    assert len(loop["todo-1"]["model_calls"]) == 2
    assert len(prog["todo-1"]["model_calls"]) == 1
    assert [c["name"] for c in prog["todo-1"]["tool_calls"]] == ["list_items", "remove_item"]
    assert "list_items(" in program_model.requests[0]["system"][1]["text"]  # the tools as Python functions


def test_report_runs_on_the_example_records(tmp_path: Path) -> None:
    todo = load_example()
    rec = {"success": True, "usd": 0.01, "wall_s": 2.0, "setup_s": 0.5, "status": "done", "correct": True,
           "n_writes": 0, "model_calls": [], "n_tool_calls": 1}  # fmt: skip
    records = {r.id: {"id": r.id, **rec} for r in todo.REQUESTS}
    requests = {r.id: r for r in todo.REQUESTS}
    out = compare(records, records, requests)
    assert out["pairs"] == 3
    assert out["checks"]["safety"] is True
    assert out["primary (action-required)"]["usd_ratio"] == (1.0, 1.0, 1.0)


def test_program_dates_reach_the_tool_and_the_record_as_iso_strings(tmp_path: Path) -> None:
    todo = load_example()
    bench = todo.TodoBenchmark()
    program = "```python\nadd_item(text=TODAY)\n```"
    model = ScriptedModel([{"blocks": [{"type": "text", "text": program}]}])
    arm = ProgramArm(PAPER_MODEL, model, bench.system_prompt, today=bench.today, label="program")
    loop = LoopArm(PAPER_MODEL, ScriptedModel([{"blocks": [{"type": "text", "text": "ok"}]}]), "s", label="loop")
    run = PairedRun(bench, (loop, arm), tmp_path, Budget(1.0, tmp_path / "spend.jsonl"), pair_every=1)
    asyncio.run(run.run(todo.REQUESTS[1:2]))  # records are written as JSON: a raw date would fail here
    rec = run.records()[1]["todo-2"]
    assert rec["tool_calls"] == [{"name": "add_item", "args": {"text": "2026-01-01"}, "is_error": False}]
