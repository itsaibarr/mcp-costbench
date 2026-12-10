"""PairedRun: the paper's stream order and pairing, alternating order, resume, outage stop and budget."""

from __future__ import annotations

import asyncio
import dataclasses
import datetime as dt
import gzip
import json
import time
from pathlib import Path
from typing import Any

import anthropic
import httpx2
import pytest
from fastmcp import Client, FastMCP
from fastmcp.client.transports import ClientTransport, FastMCPTransport
from mcp.types import Tool

from mcp_costbench.arms.loop import LoopArm, tool_definitions
from mcp_costbench.arms.program import ProgramArm, ProgramDeadline, run_program
from mcp_costbench.benchmark import Request
from mcp_costbench.benchmarks.workbench import WorkBench
from mcp_costbench.budget import Budget, BudgetExceeded
from mcp_costbench.cli import launch_value
from mcp_costbench.config import PAPER_MODEL, ModelConfig, ProgramConfig
from mcp_costbench.pricing import USAGE_KEYS, PriceTable
from mcp_costbench.provenance import REPO_ROOT
from mcp_costbench.records import Record
from mcp_costbench.runner import PairedRun, run_request
from tests.golden.fake import ScriptedModel

RELEASE = Path(__file__).parents[1] / "paper" / "data"


@pytest.mark.parametrize(("name", "offset"), [("test1", 0), ("test2", 2)])
def test_stream_and_pairing_match_the_paper_runs(name: str, offset: int) -> None:
    stream = WorkBench().stream("test")
    run = PairedRun(None, (FakeArm("a", []), FakeArm("b", [])), Path(), None, pair_offset=offset)  # type: ignore[arg-type]
    positions = {k: r.id for k, r in run.positions(stream)}
    with gzip.open(RELEASE / f"{name}.jsonl.gz") as f:
        released = [json.loads(x) for x in f]
    for arm in {r["arm"] for r in released}:
        assert {r["order"]: r["id"] for r in released if r["arm"] == arm} == positions


class FakeBenchmark:
    name = "fake"
    system_prompt = "system"
    today = None

    def server(self, call_log: Path, end_state: Path) -> ClientTransport:
        end_state.write_text("{}")
        return FastMCPTransport(FastMCP("fake"))

    def grade(self, request: Request, call_log: Path, end_state: Path | None) -> dict[str, Any]:
        return {"correct": True}


class FakeArm:
    def __init__(self, label: str, calls: list[tuple[str, str]], fail_on: str | None = None):
        self.label, self.cfg, self.calls, self.fail_on = label, PAPER_MODEL, calls, fail_on
        self.prices = PriceTable()
        self.saved = 0

    async def run(self, task: str, client: Client[Any], tools: list[Tool], rec: Record, deadline: float) -> None:
        self.calls.append((self.label, task))
        if task == self.fail_on:
            raise anthropic.APIConnectionError(request=httpx2.Request("POST", "https://api.anthropic.com"))
        rec["status"] = "done"
        rec["model_calls"].append(dict.fromkeys(USAGE_KEYS, 0) | {"usd": 0.01})

    def save_state(self, folder: Path) -> None:
        self.saved += 1


def requests(n: int) -> list[Request]:
    return [Request(id=f"r{k}", task=f"r{k}", template_id="t", action_required=True) for k in range(1, n + 1)]


def paired_run(tmp_path: Path, calls: list[tuple[str, str]], fail_on: str | None = None, **kw: Any) -> PairedRun:
    arms = (FakeArm("A", calls), FakeArm("B", calls, fail_on))
    budget = kw.pop("budget", None) or Budget(10.0, tmp_path / "spend.jsonl")
    return PairedRun(FakeBenchmark(), arms, tmp_path, budget, **kw)  # type: ignore[arg-type]


def test_pairs_alternate_which_arm_goes_first(tmp_path: Path) -> None:
    calls: list[tuple[str, str]] = []
    asyncio.run(paired_run(tmp_path, calls).run(requests(16)))
    # positions 4, 8, 12, 16; the first arm goes first on even pairs (k // 4 even), the second on odd ones
    expected = ["B4", "A4", "A8", "B8", "B12", "A12", "A16", "B16"]
    assert [f"{arm}{task[1:]}" for arm, task in calls] == expected
    rec = json.loads((tmp_path / "a" / "r8.json").read_text())
    assert (rec["order"], rec["paired"], rec["status"], rec["success"]) == (8, True, "done", True)
    assert json.loads((tmp_path / "resume.json").read_text()) == {"k": 16}
    assert len((tmp_path / "meta.jsonl").read_text().splitlines()) == 1


def test_outage_stops_and_resume_reruns_only_what_is_missing(tmp_path: Path) -> None:
    calls: list[tuple[str, str]] = []
    run = paired_run(tmp_path, calls, fail_on="r8")
    asyncio.run(run.run(requests(12)))
    assert calls[-1] == ("B", "r8")  # stopped right after the failed request
    assert json.loads((tmp_path / "resume.json").read_text()) == {"k": 4}
    assert not (tmp_path / "b" / "r8.json").exists()
    (outage,) = (tmp_path / "b" / "outage").glob("r8.*.json")  # kept aside, used in no result
    assert json.loads(outage.read_text())["conn_error"] is True

    calls.clear()
    asyncio.run(paired_run(tmp_path, calls).run(requests(12), resume=True))
    assert calls == [("B", "r8"), ("B", "r12"), ("A", "r12")]  # A's r8 record is kept
    assert len((tmp_path / "meta.jsonl").read_text().splitlines()) == 2


def test_budget_refuses_a_run_that_cannot_fit_and_stops_near_the_cap(tmp_path: Path) -> None:
    budget = Budget(0.1, tmp_path / "spend.jsonl")
    with pytest.raises(BudgetExceeded):
        asyncio.run(paired_run(tmp_path / "x", [], budget=budget, estimate_usd=0.05).run(requests(12)))

    calls: list[tuple[str, str]] = []
    budget = Budget(0.13, tmp_path / "spend2.jsonl")
    asyncio.run(paired_run(tmp_path / "y", calls, budget=budget, estimate_usd=0.0).run(requests(12)))
    assert len(calls) == 4  # 0.04 spent after two positions: 0.09 left, below the 0.1 floor
    assert budget.spent() == pytest.approx(0.04)


def test_model_config_is_the_paper_setting() -> None:
    paper = ModelConfig(model="claude-sonnet-5-5", effort="low", thinking="disabled", parallel_tools=True, max_turns=8)
    assert paper == PAPER_MODEL


class SlowModel(ScriptedModel):
    def create(self, **kwargs: Any) -> Any:
        time.sleep(0.5)
        return super().create(**kwargs)


def test_a_call_cut_off_by_the_deadline_is_still_priced(tmp_path: Path) -> None:
    cfg = dataclasses.replace(PAPER_MODEL, timeout_s=0.2)
    arm = LoopArm(cfg, SlowModel([{"blocks": [{"type": "text", "text": "done"}]}]), "system")
    rec = asyncio.run(run_request(requests(1)[0], arm, FakeBenchmark(), tmp_path))  # type: ignore[arg-type]
    assert rec["status"] == "cap_timeout"
    assert rec["wall_s"] < 0.45  # the user waited until the deadline, not for the late reply
    (call,) = rec["model_calls"]
    assert call["after_deadline"] is True
    assert rec["usd"] == call["usd"] > 0


def test_stream_drops_fdev_only_from_the_test_split() -> None:
    wb = WorkBench()
    assert len(wb.stream("test,fdev")) == len(wb.stream("test")) + len(wb.requests("fdev"))


def test_tool_definitions_for_no_tools_and_undocumented_tools() -> None:
    assert tool_definitions([]) == []
    (d,) = tool_definitions([Tool(name="t", inputSchema={"type": "object"})])
    assert "description" not in d
    assert d["cache_control"] == {"type": "ephemeral"}


def test_an_arm_for_an_unpriced_model_is_refused_before_any_call() -> None:
    cfg = dataclasses.replace(PAPER_MODEL, model="claude-unknown-9")
    with pytest.raises(KeyError, match="no price"):
        LoopArm(cfg, ScriptedModel([]), "system")


def test_two_arms_with_one_label_are_refused(tmp_path: Path) -> None:
    arms = (FakeArm("program", []), FakeArm("Program", []))
    with pytest.raises(ValueError, match="share one folder"):
        PairedRun(FakeBenchmark(), arms, tmp_path, Budget(1.0, tmp_path / "s.jsonl"))  # type: ignore[arg-type]


def test_a_second_workbench_checkout_in_one_process_is_refused(tmp_path: Path) -> None:
    WorkBench()
    with pytest.raises(RuntimeError, match="already loaded"):
        WorkBench(root=tmp_path)


@pytest.mark.parametrize("code", ["exit()", "quit()", "raise SystemExit(0)", "raise KeyboardInterrupt"])
def test_a_program_that_exits_is_a_program_error_not_the_end_of_the_run(code: str) -> None:
    with pytest.raises(RuntimeError, match="program raised"):
        run_program(code, {}, time.perf_counter() + 5)


def test_a_pair_offset_outside_the_pair_is_refused(tmp_path: Path) -> None:
    arms = (FakeArm("a", []), FakeArm("b", []))
    with pytest.raises(ValueError, match="pair_offset"):
        PairedRun(FakeBenchmark(), arms, tmp_path, Budget(1.0, tmp_path / "s.jsonl"), pair_every=4, pair_offset=4)  # type: ignore[arg-type]


def test_launch_paths_inside_the_repo_are_recorded_relative() -> None:
    assert launch_value(REPO_ROOT / "benchmarks") == "benchmarks"
    assert launch_value(Path("/elsewhere/prices.json")) == "/elsewhere/prices.json"
    assert launch_value(4) == 4


def test_a_program_that_catches_the_deadline_then_fails_still_times_out() -> None:
    code = (
        "def f():\n    while True:\n        pass\n"
        + "try:\n    f()\nexcept BaseException:\n    pass\nraise ValueError('after')"
    )
    with pytest.raises(ProgramDeadline):
        run_program(code, {}, time.perf_counter() + 0.05)


def test_a_program_that_swallows_the_deadline_still_times_out() -> None:
    code = "n = 0\nwhile n < 3_000_000:\n    try:\n        n += 1\n    except BaseException:\n        pass"
    with pytest.raises(ProgramDeadline):
        run_program(code, {}, time.perf_counter() + 0.05)


@pytest.mark.parametrize(
    "code",
    [
        "raise GeneratorExit()",
        "class Stop(BaseException): pass\nraise Stop()",
        "import asyncio\nraise asyncio.CancelledError()",
    ],
)
def test_a_program_raising_a_base_exception_is_a_priced_program_error(code: str, tmp_path: Path) -> None:
    llm = ScriptedModel([{"blocks": [{"type": "text", "text": f"```python\n{code}\n```"}]}])
    program = ProgramConfig(repairs=0, review=False)
    arm = ProgramArm(PAPER_MODEL, llm, "system", today=dt.date(2026, 1, 1), program=program)
    rec = asyncio.run(run_request(requests(1)[0], arm, FakeBenchmark(), tmp_path))  # type: ignore[arg-type]
    assert rec["status"] == "program_error"
    assert rec["usd"] > 0


def test_a_program_that_exits_after_the_deadline_is_a_timeout() -> None:
    code = "\n".join(
        [
            "def f():",
            "    while True:",
            "        pass",
            "try:",
            "    f()",
            "except BaseException:",
            "    pass",
            "exit()",
        ]
    )
    with pytest.raises(ProgramDeadline):
        run_program(code, {}, time.perf_counter() + 0.05)
