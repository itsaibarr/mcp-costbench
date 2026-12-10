"""Run requests through arms: one request at a time on a fresh MCP server, or a paired comparison over a stream."""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import tempfile
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from fastmcp import Client
from mcp.types import Tool

from mcp_costbench.benchmark import Benchmark, Request
from mcp_costbench.budget import Budget
from mcp_costbench.config import ModelConfig
from mcp_costbench.llm import IN_FLIGHT, InFlight, finish_in_flight, is_connection_failure, usage
from mcp_costbench.pricing import PriceTable
from mcp_costbench.provenance import log_launch
from mcp_costbench.records import Record, add_totals, load_records, new_record, write_json


class Arm(Protocol):
    label: str
    """Written to each record's `arm` field."""
    cfg: ModelConfig
    prices: PriceTable
    """Prices every model call, including one still running when the request's deadline cuts it off."""

    async def run(self, task: str, client: Client[Any], tools: list[Tool], rec: Record, deadline: float) -> None: ...


async def run_request(request: Request, arm: Arm, benchmark: Benchmark, out_dir: Path, seed: int = 0) -> Record:
    """One request, one arm, a fresh server. Never raises for an API or tool failure: the record says what happened.

    Writes the server's call log and end state next to the record; the record itself is returned, not written.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    call_log, end_state = out_dir / f"{request.id}.calls.jsonl", out_dir / f"{request.id}.state.json"
    call_log.unlink(missing_ok=True)
    end_state.unlink(missing_ok=True)  # a re-run must not be graded on an earlier run's end state
    rec = new_record(request, arm.label, arm.cfg, seed)
    in_flight: InFlight = []
    token = IN_FLIGHT.set(in_flight)
    t0 = time.perf_counter()

    async def session() -> None:
        async with Client(benchmark.server(call_log, end_state)) as client:
            tools = await client.list_tools()
            rec["setup_s"] = round(time.perf_counter() - t0, 3)  # server spawn, connect and tool listing
            await arm.run(request.task, client, tools, rec, deadline=t0 + arm.cfg.timeout_s)

    try:
        await asyncio.wait_for(session(), arm.cfg.timeout_s)
    except TimeoutError:
        rec["status"] = "cap_timeout"
    except Exception as e:  # an API or transport failure counts as a failed request
        rec["status"], rec["error"] = "error", f"{type(e).__name__}: {e}"
        rec["conn_error"] = is_connection_failure(e)
    finally:
        IN_FLIGHT.reset(token)
    rec["wall_s"] = round(time.perf_counter() - t0, 3)
    for resp, seconds in await finish_in_flight(in_flight):  # billed although the request was cut off
        u = usage(resp)
        call = {"s": round(seconds, 3), "stop_reason": resp.stop_reason, "after_deadline": True}
        rec["model_calls"].append(u | call | {"usd": arm.prices.call_usd(arm.cfg.model, u)})
    for _ in range(50):  # the server writes its end state as it shuts down
        if end_state.exists():
            break
        await asyncio.sleep(0.05)
    grade = benchmark.grade(request, call_log, end_state if end_state.exists() else None)
    rec |= grade
    rec["success"] = bool(grade["correct"] and rec["status"] == "done")
    add_totals(rec)
    return rec


async def check_fresh_state(benchmark: Benchmark) -> None:
    """Refuse a benchmark that can change state between requests (a tool without `readOnlyHint`) unless it declares
    `fresh_state`. Starts one server to read its tool list."""
    if getattr(benchmark, "fresh_state", False):
        return
    with tempfile.TemporaryDirectory() as tmp:
        async with Client(benchmark.server(Path(tmp) / "calls.jsonl", Path(tmp) / "state.json")) as client:
            tools = await client.list_tools()
    writers = [t.name for t in tools if not (t.annotations and t.annotations.read_only_hint)]
    if writers:
        raise ValueError(
            f"{benchmark.name}: tools {writers} may change state, and the benchmark does not declare fresh_state. Set"
            " fresh_state = True only if server() gives every request the same starting state (a fixture copied"
            " fresh, or a reset), or mark read-only tools with readOnlyHint."
        )


@dataclass
class PairedRun:
    """Two arms on every `pair_every`-th request of a stream (positions k with k % pair_every == pair_offset, k from 1).
    The arm that goes first alternates between consecutive pairs, so drift in model latency over the run hits both
    arms alike. Records go to `<out>/<arm label lowercased>/<request id>.json`.

    The run can be stopped and resumed: finished records are kept, `resume.json` holds the last finished position,
    and an arm with learned state (`save_state`/`load_state`, e.g. the program writer's shape memory) saves it
    after each of its requests. A request that fails on an API connection error (an outage, not a slow reply) is
    kept aside in `<arm>/outage/` and stops the run; resuming runs it again.
    """

    benchmark: Benchmark
    arms: tuple[Arm, Arm]
    out: Path
    budget: Budget
    """Required: every live run has a hard spending cap."""
    pair_every: int = 4
    pair_offset: int = 0
    estimate_usd: float = 0.018
    """Estimated cost of one position (both arms), used to refuse a run that cannot fit in the budget. The default
    is the one the paper's runs used (Sonnet 5.5 on WorkBench); set it for another model or benchmark."""
    stop_below_usd: float = 0.1
    """Checked before every request: stop when less than this is left. A run can pass the cap by at most one
    request's cost minus this, so raise it for a model or benchmark with costlier requests."""

    def __post_init__(self) -> None:
        a, b = self.arms
        if a.label.lower() == b.label.lower():
            raise ValueError(f"both arms are labelled {a.label!r}; records would share one folder")
        if self.estimate_usd < 0:
            raise ValueError(f"estimate_usd must not be negative, got {self.estimate_usd}")
        if not 0 <= self.pair_offset < self.pair_every:
            raise ValueError(f"pair_offset must be in [0, pair_every), got {self.pair_offset} and {self.pair_every}")

    def positions(self, stream: Sequence[Request]) -> list[tuple[int, Request]]:
        return [(k, r) for k, r in enumerate(stream, 1) if k % self.pair_every == self.pair_offset]

    def order(self, k: int) -> tuple[Arm, Arm]:
        """First arm first on even pairs, second arm first on odd pairs."""
        a, b = self.arms
        return (b, a) if (k // self.pair_every) % 2 else (a, b)

    def folder(self, arm: Arm) -> Path:
        return self.out / arm.label.lower()

    async def run(self, stream: Sequence[Request], resume: bool = False, args: dict[str, Any] | None = None) -> None:
        await check_fresh_state(self.benchmark)
        self.out.mkdir(parents=True, exist_ok=True)
        log_launch(self.out, args or {})
        start = (
            json.loads((self.out / "resume.json").read_text())["k"]
            if resume and (self.out / "resume.json").exists()
            else 0
        )
        if resume:
            for arm in self.arms:
                if load_state := getattr(arm, "load_state", None):
                    load_state(self.folder(arm))
        todo = [(k, r) for k, r in self.positions(stream) if k > start]
        self.budget.check(self.estimate_usd * len(todo))
        for k, request in todo:
            for arm in self.order(k):
                if resume and (self.folder(arm) / f"{request.id}.json").exists():
                    continue
                if self.budget.remaining() < self.stop_below_usd:
                    print("budget nearly used up; stopping", flush=True)
                    return
                rec = await run_request(request, arm, self.benchmark, self.folder(arm))
                rec["order"], rec["paired"], rec["action_required"] = k, True, request.action_required
                self.budget.record(rec["usd"], run=self.out.name, request=request.id, arm=arm.label)
                if rec.get("conn_error"):  # an outage: keep the record aside and stop; resume re-runs the request
                    stamp = dt.datetime.now().strftime("%Y%m%dT%H%M%S")
                    write_json(self.folder(arm) / "outage" / f"{request.id}.{stamp}.json", rec)
                    print(f"connection failure at position {k} ({arm.label}/{request.id}); stopped", flush=True)
                    return
                write_json(self.folder(arm) / f"{request.id}.json", rec)
                if save_state := getattr(arm, "save_state", None):
                    save_state(self.folder(arm))
            write_json(self.out / "resume.json", {"k": k}, indent=None)

    def records(self) -> tuple[dict[str, Record], dict[str, Record]]:
        a, b = self.arms
        return load_records(self.folder(a)), load_records(self.folder(b))
