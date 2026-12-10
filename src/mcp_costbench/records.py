"""Per-request records: one JSON object per (request, arm). Field list in `paper/data/SCHEMA.md`.

A record is a plain dict so it round-trips through JSON unchanged. Arms append to `model_calls` and `tool_calls`
and set `status`; the runner adds timings, grading and totals.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict
from pathlib import Path
from typing import Any

from mcp_costbench.benchmark import Request
from mcp_costbench.config import ModelConfig
from mcp_costbench.pricing import USAGE_KEYS

Record = dict[str, Any]

STATUSES = ("done", "error", "cap_turns", "cap_max_tokens", "cap_timeout", "program_error")


def new_record(request: Request, arm: str, cfg: ModelConfig, seed: int = 0) -> Record:
    return {
        "id": request.id,
        "template_id": request.template_id,
        "split": request.split,
        "arm": arm,
        "seed": seed,
        "config": asdict(cfg),
        "status": "error",
        "model_calls": [],
        "tool_calls": [],
    }


def add_totals(rec: Record) -> None:
    """Request cost and token counts as sums over its model calls."""
    rec["usd"] = round(sum(c["usd"] for c in rec["model_calls"]), 6)
    for k in USAGE_KEYS:
        rec[k] = sum(c[k] for c in rec["model_calls"])


def online_s(rec: Record) -> float:
    """Wall time minus setup (server spawn, connect, tool listing): the time a user waits for the agent."""
    return float(rec["wall_s"] - rec.get("setup_s", 0))


def write_json(path: Path, obj: Any, indent: int | None = 1) -> None:
    """Atomic: a crash mid-write never leaves a half-written file for a resumed run to trip on."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, indent=indent))
    os.replace(tmp, path)


def load_records(directory: Path) -> dict[str, Record]:
    """Every record in one arm's folder, by request id. Other JSON files there (end states) are skipped."""
    out: dict[str, Record] = {}
    for f in sorted(directory.glob("*.json")):
        r = json.loads(f.read_text())
        if isinstance(r, dict) and "model_calls" in r:
            out[r["id"]] = r
    return out
