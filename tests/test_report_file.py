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

RELEASE = Path(__file__).parents[1] / "paper" / "data"


def record(i: str, arm: str, usd: float, **extra: Any) -> Record:
    tokens = {"input_tokens": 100, "output_tokens": 10, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}
    return {"id": i, "arm": arm, "status": "done", "usd": usd, "wall_s": usd * 100} | tokens | extra


def write(path: Path, records: list[Any]) -> Path:
    path.write_text("".join(json.dumps(r) + "\n" for r in records))
    return path


@pytest.fixture(scope="module")
def subset() -> list[Record]:
    """Test 2's records from its first 12 templates: whole templates, both arms."""
    records = read_records(RELEASE / "test2.jsonl.gz")
    templates = list(dict.fromkeys(r["template_id"] for r in records))[:12]
    return [r for r in records if r["template_id"] in templates]


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ("{not json", "not JSON"),
        ("[1, 2]", "must be a JSON object"),
        (json.dumps({"id": "r1", "arm": "A"}), "missing 'status'"),
        (json.dumps(record("r1", "A", 0.1) | {"usd": "0.1"}), "'usd' must be int or float, got str"),
        (json.dumps(record("r1", "A", 0.1) | {"input_tokens": True}), "'input_tokens' must be int, got bool"),
        (json.dumps(record("r1", "A", 0.1) | {"success": 1}), "'success' must be bool, got int"),
        (json.dumps(record("r1", "A", 0.1) | {"action_required": "false"}), "'action_required' must be bool"),
        (json.dumps(record("r1", "A", 0.1) | {"config": "m"}), "'config' must be dict"),
        (json.dumps(record("r1", "A", 0.1) | {"model_calls": [1]}), "'model_calls' must be a list of objects"),
        (json.dumps(record("r1", "A", 0.1) | {"config": {"model": 5}}), "'config.model' must be str"),
        (json.dumps(record("r0", "A", 0.5)), "request r0 of arm A already appears on line 1"),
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


def test_the_released_test2_file_gives_the_papers_numbers() -> None:
    out = report_file(read_records(RELEASE / "test2.jsonl.gz"), "B0")
    primary = out["primary (action-required)"]
    assert out["arms"] == {"A": "P4", "B": "B0"}
    assert primary["n"] == 491
    assert (primary["usd_ratio"], primary["success_diff"]) == ((0.2035, 0.1604, 0.2522), (-0.002, -0.0217, 0.0167))
    assert {k: v["state changed"] for k, v in out["safety (do-nothing requests)"].items()} == {"A": 5, "B": 4}
    assert [v["reviewed"] for v in out["review (A)"].values()] == [12, 86]
    assert out["arm asymmetry"]["A"]["model-written code runs in"] == "the harness process, unsandboxed"
    assert out["verdict"]["descriptive only"] == "no win: safety"  # withheld: a file cannot show frozen code
    assert out["warnings"] == []


def test_graded_records_without_config_or_model_calls_still_compare(subset: list[Record]) -> None:
    records = [{k: v for k, v in r.items() if k not in ("config", "model_calls")} for r in subset]
    out = report_file(records, "B0")
    assert out["primary (action-required)"]["n"] > 0
    assert "n/a" in out["cache sensitivity (all pairs)"]
    assert out["warnings"][0].startswith("cache economics")  # no model to say the cache prices are Anthropic's
    assert out["arm asymmetry"]["B"] == {
        "model-written code runs in": "not recorded",
        "cost left out of usd": "not recorded",
        "times": "as recorded",
    }


def test_ungraded_records_never_get_a_winner(subset: list[Record]) -> None:
    records = [{k: v for k, v in r.items() if k not in GRADED} for r in subset]
    out = report_file(records[1:], "B0")  # drop one record: one pair left unpaired
    assert out["verdict"].startswith("none: the records are ungraded")
    assert "checks" not in out
    assert "success" not in out["A"]
    assert out["usd ratio"]["point"] < 1
    assert any(w.startswith("unpaired") for w in out["warnings"])


def test_requests_without_a_template_are_their_own_clusters(subset: list[Record]) -> None:
    records = [{k: v for k, v in r.items() if k != "template_id"} for r in subset]
    primary = report_file(records, "B0")["primary (action-required)"]
    assert primary["templates"] == primary["n"]


def test_cache_sensitivity_reprices_the_cached_tokens() -> None:
    price = PriceTable({"m": Price(input=1.0, output=0.0, cache_write=2.0, cache_read=0.1)})
    cached = {"input_tokens": 0, "output_tokens": 0, "cache_creation_input_tokens": 1e6, "cache_read_input_tokens": 1e6}
    a = {"r1": record("r1", "A", 2.1, config={"model": "m"}) | cached}
    b = {"r1": record("r1", "B", 1.0, config={"model": "m"})}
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


def test_report_command_reads_a_records_file(
    subset: list[Record], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as stop:
        main(["report", str(write(tmp_path / "ok.jsonl", subset))])
    assert stop.value.code == 0
    assert json.loads(capsys.readouterr().out)["arms"] == {"A": "P4", "B": "B0"}
    cut = tmp_path / "cut.jsonl.gz"
    cut.write_bytes((RELEASE / "test2.jsonl.gz").read_bytes()[:5000])  # a partial download
    for bad in (write(tmp_path / "bad.jsonl", [{"id": "r1"}]), tmp_path / "missing.jsonl", cut):
        with pytest.raises(SystemExit) as stop:
            main(["report", str(bad)])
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
