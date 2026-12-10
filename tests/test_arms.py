"""The added arms: replay of released program-writer records, programmatic tool calling and FastMCP CodeMode."""

from __future__ import annotations

import argparse
import asyncio
import dataclasses
import json
from pathlib import Path
from typing import Any

import pytest
from fastmcp import Client, FastMCP
from fastmcp.client.transports import FastMCPTransport

from mcp_costbench.arms.codemode import CodeModeArm, _LoggedClient
from mcp_costbench.arms.program import ProgramArm
from mcp_costbench.arms.ptc import CODE_EXECUTION, PtcArm
from mcp_costbench.arms.replay import ReplayArm, release_rows
from mcp_costbench.benchmark import Request
from mcp_costbench.benchmarks.workbench import WorkBench
from mcp_costbench.cli import main, paired_arm
from mcp_costbench.config import PAPER_MODEL
from mcp_costbench.pricing import PriceTable
from mcp_costbench.records import Record, load_records, new_record
from mcp_costbench.runner import run_request
from tests.golden.fake import ScriptedModel

RELEASE = Path(__file__).parents[1] / "paper" / "data"
GRADED = ("correct", "side_effects", "n_tool_calls", "n_tool_errors", "n_writes", "status", "usd", "success")


@pytest.fixture(scope="module")
def workbench() -> WorkBench:
    return WorkBench()


@pytest.mark.parametrize(("name", "arm"), [("test1", "P2"), ("test2", "P4")])
def test_replay_rebuilds_the_released_grades(name: str, arm: str, workbench: WorkBench, tmp_path: Path) -> None:
    rows = release_rows(RELEASE / f"{name}.jsonl.gz", arm)
    ids = list(rows)[::100] + [i for i, r in rows.items() if r["status"] != "done"][:1]  # P2 has API-error rows
    replay = ReplayArm({i: rows[i] for i in ids}, label=arm)
    requests = {r.id: r for r in workbench.requests("test")}
    for i in ids:
        rec = asyncio.run(run_request(requests[i], replay, workbench, tmp_path))
        assert {k: rec[k] for k in GRADED} == {k: rows[i][k] for k in GRADED}, i
        assert rec["tool_calls"] == [
            c | {"s": c2["s"]} for c, c2 in zip(rows[i]["tool_calls"], rec["tool_calls"], strict=False)
        ]
        assert (rec["replayed"], rec["recorded_wall_s"], rec["replay_mismatches"]) == (True, rows[i]["wall_s"], 0)


def test_replay_refuses_loop_rows_which_lack_arguments() -> None:
    rows = release_rows(RELEASE / "test1.jsonl.gz", "B0")
    with pytest.raises(ValueError, match="without arguments"):
        ReplayArm(rows)


def adder() -> FastMCP:
    mcp = FastMCP("adder")

    @mcp.tool
    def add(a: int, b: int) -> int:
        """Add two integers."""
        return a + b

    return mcp


def run_arm(arm: Any, task: str = "add 1 and 2") -> Record:
    rec = new_record(Request(id="r1", task=task, template_id="t", action_required=False), arm.label, arm.cfg)

    async def go() -> None:
        async with Client(FastMCPTransport(adder())) as client:
            await arm.run(task, client, await client.list_tools(), rec, deadline=0.0)

    asyncio.run(go())
    return rec


CONTAINER = {"id": "container_1", "expires_at": "2026-12-10T12:00:00Z"}
CODE_CALLER = {"type": "code_execution_20260120", "tool_id": "srvtoolu_1"}


def test_ptc_returns_only_tool_results_to_paused_code_and_resumes_its_container() -> None:
    llm = ScriptedModel(
        [
            {
                "blocks": [
                    {"type": "text", "text": "Running code."},
                    {"type": "server_tool_use", "id": "srvtoolu_1", "name": "code_execution", "input": {"code": "..."}},
                    {"type": "tool_use", "name": "add", "input": {"a": 1, "b": 2}, "caller": CODE_CALLER},
                ],
                "container": CONTAINER,
                "usage": {
                    "server_tool_use": {"web_search_requests": 0, "web_fetch_requests": 0, "code_execution_requests": 1}
                },
            },
            {"blocks": [], "stop_reason": "pause_turn", "container": CONTAINER},
            {"blocks": [{"type": "text", "text": "3"}], "container": CONTAINER},
        ]
    )
    rec = run_arm(PtcArm(PAPER_MODEL, llm, "system"))

    tools = llm.requests[0]["tools"]
    assert tools[0] == {"type": CODE_EXECUTION, "name": "code_execution"}
    assert tools[1]["name"] == "add"
    assert tools[1]["allowed_callers"] == [CODE_EXECUTION]
    assert "container" not in llm.requests[0]
    assert [r["container"] for r in llm.requests[1:]] == ["container_1", "container_1"]
    reply = llm.requests[1]["messages"][-1]
    assert reply["role"] == "user"
    assert {b["type"] for b in reply["content"]} == {"tool_result"}
    assert reply["content"][0]["content"] == "3"
    assert llm.requests[2]["messages"] == llm.requests[1]["messages"] + [{"role": "assistant", "content": []}]
    assert [c["kind"] for c in rec["model_calls"]] == ["turn", "resume", "resume"]
    assert [c["code_execution_requests"] for c in rec["model_calls"]] == [1, 0, 0]
    assert [(c["name"], c["caller"], c["is_error"]) for c in rec["tool_calls"]] == [("add", "code", False)]
    assert (rec["status"], rec["final_text"], rec["container_id"]) == ("done", "3", "container_1")


def test_ptc_direct_calls_count_as_model_turns() -> None:
    llm = ScriptedModel([{"blocks": [{"type": "tool_use", "name": "add", "input": {"a": 1, "b": 2}}]}])
    rec = run_arm(PtcArm(dataclasses.replace(PAPER_MODEL, max_turns=2), llm, "system"))
    assert rec["status"] == "cap_turns"
    assert len(llm.requests) == 2
    assert [c["caller"] for c in rec["tool_calls"]] == ["direct", "direct"]


def test_ptc_new_code_in_a_resumed_call_counts_as_a_model_turn() -> None:
    new_code = [
        {"type": "server_tool_use", "id": "srvtoolu_1", "name": "code_execution", "input": {"code": "..."}},
        {"type": "tool_use", "name": "add", "input": {"a": 1, "b": 2}, "caller": CODE_CALLER},
    ]
    llm = ScriptedModel([{"blocks": new_code, "container": CONTAINER}])  # every reply starts more code
    rec = run_arm(PtcArm(dataclasses.replace(PAPER_MODEL, max_turns=2), llm, "system"))
    assert rec["status"] == "cap_turns"
    assert [c["kind"] for c in rec["model_calls"]] == ["turn", "resume", "resume"]
    assert len(rec["tool_calls"]) == 2  # the third call's code is not served


def test_ptc_refuses_sequential_tool_calls() -> None:
    with pytest.raises(ValueError, match="disable_parallel_tool_use"):
        PtcArm(dataclasses.replace(PAPER_MODEL, parallel_tools=False), ScriptedModel([]), "system")


EXECUTE = {"type": "tool_use", "name": "execute", "input": {"code": "return await call_tool('add', {'a': 1, 'b': 2})"}}


@pytest.mark.parametrize(("inline", "meta_tools"), [(False, ["search", "get_schema", "execute"]), (True, ["execute"])])
def test_codemode_runs_the_code_and_logs_each_backend_call(inline: bool, meta_tools: list[str]) -> None:
    llm = ScriptedModel([{"blocks": [EXECUTE]}, {"blocks": [{"type": "text", "text": "3"}]}])
    rec = run_arm(CodeModeArm(PAPER_MODEL, llm, "system", inline=inline))

    tools = llm.requests[0]["tools"]
    assert [t["name"] for t in tools] == meta_tools
    assert ('"name": "add"' in tools[-1]["description"]) is inline
    assert llm.requests[1]["messages"][-1]["content"][0]["content"] == '{"result":3}'
    assert [c["name"] for c in rec["tool_calls"]] == ["execute"]
    assert [(c["name"], c["args"], c["is_error"]) for c in rec["inner_calls"]] == [("add", {"a": 1, "b": 2}, False)]
    assert rec["status"] == "done"


def test_codemode_reaches_the_workbench_server(workbench: WorkBench, tmp_path: Path) -> None:
    code = "r = await call_tool('company_directory_find_email_address', {'name': 'akira'})\nreturn r"
    llm = ScriptedModel(
        [
            {"blocks": [{"type": "tool_use", "name": "execute", "input": {"code": code}}]},
            {"blocks": [{"type": "text", "text": "done"}]},
        ]
    )
    request = next(r for r in workbench.requests("test") if r.id == "email-00-002")
    rec = asyncio.run(run_request(request, CodeModeArm(PAPER_MODEL, llm, workbench.system_prompt), workbench, tmp_path))

    log = [json.loads(x) for x in (tmp_path / f"{request.id}.calls.jsonl").read_text().splitlines()]
    assert [(c["tool"], c["args"]) for c in log] == [("company_directory.find_email_address", {"name": "akira"})]
    assert [c["name"] for c in rec["inner_calls"]] == ["company_directory_find_email_address"]
    assert "akira" in llm.requests[1]["messages"][-1]["content"][0]["content"].lower()
    assert rec["status"] == "done"
    assert rec["n_tool_calls"] == 1


@pytest.mark.parametrize("program", ["p2", "p4"])
def test_local_exec_designs_refuse_to_start_without_unsafe_local(
    program: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as stop:
        main(["run", "--out", "unused", "--program", program, "--budget-usd", "1"])
    assert stop.value.code == 2
    assert "--unsafe-local" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("program", "no_review", "kind"),
    [
        ("p4", False, ProgramArm),
        ("p4", True, ProgramArm),
        ("ptc", False, PtcArm),
        ("codemode-inline", False, CodeModeArm),
    ],
)
def test_each_design_gets_its_arm(program: str, no_review: bool, kind: type, workbench: WorkBench) -> None:
    args = argparse.Namespace(program=program, no_review=no_review)
    arm = paired_arm(args, PAPER_MODEL, ScriptedModel([]), workbench, PriceTable())
    assert isinstance(arm, kind)
    assert arm.label == program.upper()
    if isinstance(arm, ProgramArm):
        assert arm.program.review is not no_review
    if isinstance(arm, CodeModeArm):
        assert arm.inline


def test_replay_command_writes_graded_records(tmp_path: Path) -> None:
    records = str(RELEASE / "test1.jsonl.gz")
    with pytest.raises(SystemExit) as stop:
        main(["replay", "--out", str(tmp_path), "--records", records, "--arm", "P2", "--limit", "3"])
    assert stop.value.code == 0
    assert len(load_records(tmp_path / "p2")) == 3


def test_codemode_logs_a_backend_call_that_raises() -> None:
    class Broken:
        async def call_tool_mcp(self, name: str, arguments: dict[str, Any]) -> Any:
            raise ConnectionError("server gone")

    rec: Record = {}
    with pytest.raises(ConnectionError):
        asyncio.run(_LoggedClient(Broken(), rec).call_tool_mcp("add", {"a": 1}))  # type: ignore[arg-type]
    assert [(c["name"], c["is_error"]) for c in rec["inner_calls"]] == [("add", True)]


def test_no_review_applies_only_to_program_writers(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stop:
        main(["run", "--out", "unused", "--program", "ptc", "--no-review", "--budget-usd", "1"])
    assert stop.value.code == 2
    assert "--no-review" in capsys.readouterr().err


def test_replay_command_refuses_rows_it_cannot_replay(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stop:
        main(["replay", "--out", str(tmp_path), "--records", str(RELEASE / "test1.jsonl.gz"), "--arm", "B0"])
    assert stop.value.code == 2
    assert "cannot replay" in capsys.readouterr().err
