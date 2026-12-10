"""Replay of released program-writer records: compare a new design with the paper's program writer at no model cost.

Each request's recorded tool calls run again, in order, on a fresh server, so the end state is rebuilt and graded
live; the recorded model calls (tokens and cost) are copied. `replay_mismatches` counts calls whose error flag differs
from the recording. Time is not replayed: the record's `wall_s` is the
replay's own, and the recorded times are kept as `recorded_wall_s` and `recorded_setup_s`.
"""

from __future__ import annotations

import dataclasses
import json
import time
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from fastmcp import Client
from mcp.types import Tool

from mcp_costbench.config import ModelConfig
from mcp_costbench.pricing import PriceTable
from mcp_costbench.records import Record
from mcp_costbench.repro import read_jsonl_gz

COPIED = ("status", "error", "program", "programs", "program_error", "review", "final_text")
"""Fields of the recorded row the replay takes over as they were."""


def release_rows(path: Path, arm: str) -> dict[str, Record]:
    """One arm's rows of a released test file (`paper/data/test2.jsonl.gz`, arm "P4"), by request id."""
    return {r["id"]: r for r in read_jsonl_gz(path) if r["arm"] == arm}


def model_config(rows: Iterable[Record]) -> ModelConfig:
    """The one model configuration the rows ran with (released configs carry two retired keys, dropped here)."""
    configs = {json.dumps(r["config"], sort_keys=True) for r in rows}
    if len(configs) != 1:
        raise ValueError(f"rows ran with {len(configs)} model configurations; replay one at a time")
    fields = {f.name for f in dataclasses.fields(ModelConfig)}
    return ModelConfig(**{k: v for k, v in json.loads(configs.pop()).items() if k in fields})


class ReplayArm:
    """Rows must be from a program arm: only those record each tool call's arguments."""

    def __init__(self, rows: Mapping[str, Record], label: str = "replay", prices: PriceTable | None = None):
        unreplayable = sorted(i for i, r in rows.items() if any("args" not in c for c in r["tool_calls"]))
        if unreplayable:
            raise ValueError(f"{len(unreplayable)} rows have tool calls without arguments, e.g. {unreplayable[0]}")
        self.rows, self.label, self.cfg = rows, label, model_config(rows.values())
        self.prices = prices or PriceTable()

    async def run(self, task: str, client: Client[Any], tools: list[Tool], rec: Record, deadline: float) -> None:
        row = self.rows.get(rec["id"])
        if row is None:
            raise KeyError(f"no recorded row for request {rec['id']}")
        rec["replay_mismatches"] = 0
        for call in row["tool_calls"]:
            t0 = time.perf_counter()
            result = await client.call_tool(call["name"], call["args"], raise_on_error=False)
            s = round(time.perf_counter() - t0, 4)
            rec["tool_calls"].append({"name": call["name"], "args": call["args"], "is_error": result.is_error, "s": s})
            rec["replay_mismatches"] += result.is_error != call["is_error"]
        rec["model_calls"] = [dict(c) for c in row["model_calls"]]
        rec |= {k: row[k] for k in COPIED if k in row}
        rec |= {"replayed": True, "recorded_wall_s": row["wall_s"], "recorded_setup_s": row["setup_s"]}
