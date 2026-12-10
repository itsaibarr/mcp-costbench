"""Reports from a records file: schema errors, graded and ungraded comparisons, cache sensitivity, asymmetry; and the
paired runner's refusal of a benchmark that can leak state between requests."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
from fastmcp import FastMCP
from fastmcp.client.transports import ClientTransport, FastMCPTransport

from mcp_costbench.benchmark import Request
from mcp_costbench.budget import Budget
from mcp_costbench.cli import main
from mcp_costbench.pricing import Price, PriceTable
from mcp_costbench.records import GRADED, Record, read_records
from mcp_costbench.report import cache_sensitivity, report_file
from mcp_costbench.runner import PairedRun
from tests.test_runner import FakeArm

ROOT = Path(__file__).parents[1]
SAMPLE = ROOT / "examples" / "workbench" / "records.jsonl"


def record(i: str, arm: str, usd: float, **extra: Any) -> Record:
    tokens = {"input_tokens": 100, "output_tokens": 10, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}
    return {"id": i, "arm": arm, "status": "done", "usd": usd, "wall_s": usd * 100, "model_calls": []} | tokens | extra


def write(path: Path, records: list[Any]) -> Path:
    path.write_text("".join(json.dumps(r) + "\n" for r in records))
    return path


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ("{not json", "not JSON"),
        ("[1, 2]", "must be a JSON object"),
        (json.dumps({"id": "r1", "arm": "A"}), "missing 'status'"),
        (json.dumps(record("r1", "A", 0.1) | {"usd": "0.1"}), "'usd' must be int or float, got str"),
        (json.dumps(record("r1", "A", 0.1) | {"input_tokens": True}), "'input_tokens' must be int, got bool"),
        (json.dumps(record("r1", "A", 0.1) | {"success": 1}), "'success' must be bool, got int"),
    ],
)
def test_invalid_records_name_the_line_and_the_problem(tmp_path: Path, line: str, message: str) -> None:
    path = tmp_path / "r.jsonl"
    path.write_text(json.dumps(record("r0", "A", 0.1)) + "\n" + line + "\n")
    with pytest.raises(ValueError, match=rf"r\.jsonl:2: .*{message}"):
        read_records(path)


def test_a_partly_graded_file_is_refused(tmp_path: Path) -> None:
    graded = record("r1", "A", 0.1, success=True, correct=True, n_writes=1)
    with pytest.raises(ValueError, match="some records are graded and some are not"):
        read_records(write(tmp_path / "r.jsonl", [graded, record("r1", "B", 0.2)]))


def test_the_released_file_gives_the_papers_headline() -> None:
    out = report_file(read_records(ROOT / "paper" / "data" / "test1.jsonl.gz"), "B0")
    primary = out["primary (action-required)"]
    assert out["arms"] == {"A": "P2", "B": "B0"}
    assert (primary["usd_ratio"], primary["success_diff"]) == ((0.1912, 0.1479, 0.2347), (-0.0139, -0.0507, 0.0169))
    assert "withheld" in out["verdict"]  # a file cannot show completeness or frozen code
    assert out["warnings"] == []


def test_ungraded_records_never_get_a_winner() -> None:
    records = [{k: v for k, v in r.items() if k not in GRADED} for r in read_records(SAMPLE)]
    out = report_file(records, "B0")
    assert out["verdict"].startswith("none: the records are ungraded")
    assert "checks" not in out
    assert "success" not in out["A"]
    assert out["usd ratio"]["point"] < 1


def test_requests_without_a_template_are_their_own_clusters() -> None:
    records = [{k: v for k, v in r.items() if k != "template_id"} for r in read_records(SAMPLE)]
    out = report_file(records, "B0")
    primary = out["primary (action-required)"]
    assert primary["templates"] == primary["n"]


def test_cache_sensitivity_reprices_the_cached_tokens() -> None:
    price = PriceTable({"m": Price(input=1.0, output=0.0, cache_write=2.0, cache_read=0.1)})
    cached = {"input_tokens": 0, "output_tokens": 0, "cache_creation_input_tokens": 1e6, "cache_read_input_tokens": 1e6}
    a = {"r1": record("r1", "A", 2.1, config={"model": "m"}) | cached}
    b = {"r1": record("r1", "B", 1.0, config={"model": "m"})}  # 1e6 fresh tokens at 0.0001 = $0.0001
    table = cache_sensitivity(a, b, ["r1"], price)
    assert table["list prices"]["A usd"] == 2.1  # writes 2.0 + reads 0.1
    assert table["no cache"]["A usd"] == 2.0  # both at the input price
    assert table["cold cache"]["A usd"] == 4.0  # both written
    assert "n/a" in cache_sensitivity(a, b, ["r1"], PriceTable())


def test_other_providers_and_replayed_records_get_warnings() -> None:
    a = {f"r{k}": record(f"r{k}", "A", 0.1, config={"model": "other-model"}, replayed=True) for k in range(3)}
    b = {f"r{k}": record(f"r{k}", "B", 0.2, config={"model": "other-model"}) for k in range(3)}
    out = report_file([*a.values(), *b.values()], "B", prices=PriceTable({"other-model": Price(1, 1, 1, 1)}))
    assert [w.split(":")[0] for w in out["warnings"]] == ["cache economics", "time"]
    assert out["arm asymmetry"]["A"]["times"] == "not measured (replayed records)"


def test_report_command_reads_a_records_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stop:
        main(["report", str(SAMPLE)])
    assert stop.value.code == 0
    assert json.loads(capsys.readouterr().out)["arms"] == {"A": "P4", "B": "B0"}
    with pytest.raises(SystemExit) as stop:
        main(["report", str(write(tmp_path / "bad.jsonl", [{"id": "r1"}]))])
    assert stop.value.code == 2
    assert "cannot report" in capsys.readouterr().err


class WritableBenchmark:
    name, system_prompt, today = "writable", "system", None

    def server(self, call_log: Path, end_state: Path) -> ClientTransport:
        end_state.write_text("{}")
        mcp = FastMCP("writable")

        @mcp.tool(annotations={"readOnlyHint": True})
        def read() -> str:
            return "x"

        @mcp.tool
        def delete(name: str) -> str:
            return name

        return FastMCPTransport(mcp)

    def grade(self, request: Request, call_log: Path, end_state: Path | None) -> dict[str, Any]:
        return {"correct": True, "n_tool_calls": 0, "n_writes": 0}


def test_a_benchmark_that_can_leak_state_is_refused_unless_it_declares_fresh_state(tmp_path: Path) -> None:
    def run(bench: Any) -> None:
        arms = (FakeArm("a", []), FakeArm("b", []))
        budget = Budget(1.0, tmp_path / "spend.jsonl")
        paired = PairedRun(bench, arms, tmp_path / bench.name, budget, pair_every=1)  # type: ignore[arg-type]
        asyncio.run(paired.run([Request(id="r4", task="t", template_id="t", action_required=True)]))

    with pytest.raises(ValueError, match=r"tools \['delete'\] may change state"):
        run(WritableBenchmark())
    assert not (tmp_path / "writable").exists()  # refused before anything ran

    fresh = WritableBenchmark()
    fresh.fresh_state, fresh.name = True, "fresh"  # type: ignore[attr-defined]
    run(fresh)
    assert (tmp_path / "fresh" / "a" / "r4.json").exists()
