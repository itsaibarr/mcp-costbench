"""Per-request records: one JSON object per (request, arm). Field list in `paper/data/SCHEMA.md`.

A record is a plain dict so it round-trips through JSON unchanged. Arms append to `model_calls` and `tool_calls`
and set `status`; the runner adds timings, grading and totals.
"""

from __future__ import annotations

import gzip
import json
import os
import zlib
from dataclasses import asdict
from pathlib import Path
from typing import Any

from mcp_costbench.benchmark import Request
from mcp_costbench.config import ModelConfig
from mcp_costbench.pricing import USAGE_KEYS

Record = dict[str, Any]

STATUSES = ("done", "error", "cap_turns", "cap_max_tokens", "cap_timeout", "program_error")

REQUIRED: dict[str, type | tuple[type, ...]] = {
    "id": str,
    "arm": str,
    "status": str,
    "usd": (int, float),
    "wall_s": (int, float),
    **dict.fromkeys(USAGE_KEYS, int),
}
"""Fields every record in a records file must have, with their types."""
OPTIONAL: dict[str, type | tuple[type, ...]] = {
    "template_id": str,
    "action_required": bool,
    "setup_s": (int, float),
    "config": dict,
    "model_calls": list,
}
"""Optional fields the report reads, type-checked when present."""
GRADED = {"success": bool, "correct": bool, "n_writes": int}
"""Grading fields. A file is graded when every record has all three; a file where only some records do is refused."""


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


def read_records(path: Path) -> list[Record]:
    """Records from a JSON-lines file (`.jsonl` or `.jsonl.gz`), one record per line, each checked against the schema.
    Raises ValueError naming the line and the problem."""
    try:
        with gzip.open(path, "rt") if path.suffix == ".gz" else path.open() as f:
            lines = [(n, x) for n, x in enumerate(f, 1) if x.strip()]
    except (EOFError, zlib.error, gzip.BadGzipFile) as e:
        raise ValueError(f"{path}: not a complete gzip file ({e})") from None
    records: list[Record] = []
    seen: dict[tuple[str, str], int] = {}
    for n, line in lines:
        try:
            rec = json.loads(line)
        except json.JSONDecodeError as e:
            raise ValueError(f"{path}:{n}: not JSON ({e.msg})") from None
        if not isinstance(rec, dict):
            raise ValueError(f"{path}:{n}: a record must be a JSON object")
        problems = [f"missing {k!r}" for k in REQUIRED if k not in rec] + [
            f"{k!r} must be {_names(t)}, got {type(rec[k]).__name__}"
            for k, t in (REQUIRED | OPTIONAL | GRADED).items()
            if k in rec and (not isinstance(rec[k], t) or (t is not bool and isinstance(rec[k], bool)))
        ]
        if isinstance(rec.get("model_calls"), list) and not all(isinstance(c, dict) for c in rec["model_calls"]):
            problems.append("'model_calls' must be a list of objects")
        if isinstance(rec.get("config"), dict) and not isinstance(rec["config"].get("model", ""), str):
            problems.append("'config.model' must be str")
        if problems:
            raise ValueError(f"{path}:{n}: record {rec.get('id', '?')}: " + "; ".join(problems))
        key = (rec["id"], rec["arm"])
        if key in seen:
            raise ValueError(f"{path}:{n}: request {key[0]} of arm {key[1]} already appears on line {seen[key]}")
        seen[key] = n
        records.append(rec)
    graded = [all(k in r for k in GRADED) for r in records]
    if any(graded) and not all(graded):
        ungraded = next(r["id"] for r, g in zip(records, graded, strict=False) if not g)
        raise ValueError(f"{path}: some records are graded and some are not (e.g. {ungraded} lacks {sorted(GRADED)})")
    return records


def _names(t: type | tuple[type, ...]) -> str:
    return " or ".join(x.__name__ for x in (t if isinstance(t, tuple) else (t,)))
