"""The refactored arms behave exactly like the code that produced the paper's results (git tag `paper-as-run`).

Each fixture in tests/golden/ was recorded from the as-run arms under a scripted model against the real WorkBench
MCP server (`tests/golden/generate.py` in the archived as-run snapshot). Here the new arms run the same scenarios;
every API request, the record (timings aside) and the server's call log must be equal.
"""

import asyncio
import dataclasses
import json
from pathlib import Path

import pytest

from mcp_costbench.arms.loop import LoopArm
from mcp_costbench.arms.program import ProgramArm
from mcp_costbench.benchmarks.workbench import TEST1_PROGRAM, WorkBench
from mcp_costbench.config import PAPER_MODEL, TEST2_PROGRAM
from mcp_costbench.runner import run_request
from mcp_costbench.shapes import ShapeMemory
from tests.golden.fake import ScriptedModel, strip_timings, to_json

GOLDEN = sorted((Path(__file__).parent / "golden").glob("*.json"))
RETIRED_CONFIG_KEYS = ("tool_search", "project")  # experiment-only settings removed from ModelConfig


@pytest.fixture(scope="module")
def workbench() -> WorkBench:
    return WorkBench()


@pytest.fixture(scope="module")
def p4_shapes() -> ShapeMemory:
    """The P4 fixtures were recorded in one run, so shape memory carries over between them in file order."""
    return ShapeMemory()


@pytest.mark.parametrize("path", GOLDEN, ids=[p.stem for p in GOLDEN])
def test_same_requests_record_and_calls(path, workbench, p4_shapes, tmp_path):
    fx = json.loads(path.read_text())
    llm = ScriptedModel(fx["replies"])
    if fx["arm"] == "b0":
        arm = LoopArm(PAPER_MODEL, llm, workbench.system_prompt, label="B0")
    else:
        # The fixtures were recorded from the snapshot, whose P2 shows 1,000 result characters (Test 1 itself ran 400)
        program = dataclasses.replace(TEST1_PROGRAM, result_chars=1000) if fx["arm"] == "p2" else TEST2_PROGRAM
        arm = ProgramArm(
            PAPER_MODEL, llm, workbench.system_prompt, program=program, today=workbench.today, label=fx["arm"].upper()
        )
        if fx["arm"] == "p4":
            arm.shapes = p4_shapes
    request = next(r for r in workbench.requests("test") if r.id == fx["request_id"])

    rec = asyncio.run(run_request(request, arm, workbench, tmp_path))

    assert llm.requests == fx["requests"]
    expected = fx["record"]
    expected["config"] = {k: v for k, v in expected["config"].items() if k not in RETIRED_CONFIG_KEYS}
    assert strip_timings(to_json(rec)) == expected
    log = tmp_path / f"{request.id}.calls.jsonl"
    calls = [json.loads(x) for x in log.read_text().splitlines()] if log.exists() else []
    assert strip_timings(calls) == fx["calls"]
