"""One WorkBench sandbox: its tools as MCP-ready schemas, a call that logs like WorkBench's agent loop, its state."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

import pandas as pd

from mcp_costbench.benchmarks.workbench.vendor import WorkBenchModules


def sanitize(name: str) -> str:
    """WorkBench's own rule for native tool-calling names ("calendar.search_events" -> "calendar_search_events")."""
    return re.sub(r"[^a-zA-Z0-9_-]", "_", name)


def tool_schemas(wb: WorkBenchModules) -> list[dict[str, Any]]:
    """Tool definitions exactly as WorkBench sends them in structured-outputs mode."""
    out = []
    for t in wb.tools:
        f = wb.tool_to_openai_schema(t)["function"]
        out.append(
            {
                "name": sanitize(t.name),
                "description": f["description"],
                "input_schema": f["parameters"],
                "read_only": t.name not in wb.write_tools,
            }
        )
    return out


class Sandbox:
    """`call` mirrors WorkBench's agent loop: arguments cast to str, the tool function called directly. Every call is
    logged (and appended to `log_path`) with the action string WorkBench's grader compares."""

    def __init__(self, wb: WorkBenchModules, log_path: Path | None = None):
        self.wb, self.log_path = wb, log_path
        self.by_name = {sanitize(t.name): t for t in wb.tools} | {t.name: t for t in wb.tools}
        self.log: list[dict[str, Any]] = []
        wb.state.reset_state()

    def call(self, name: str, args: dict[str, Any] | None) -> tuple[str, bool]:
        t0 = time.perf_counter()
        tool = self.by_name.get(name)
        str_args = {k: str(v) for k, v in (args or {}).items()}
        is_error = False
        if tool is None:
            text, is_error = f"Tool '{name}' not found.", True
        else:
            try:
                text = str(tool(**str_args))
            except Exception as e:  # WorkBench would end the task; an MCP server returns an error result instead
                text, is_error = f"Error: {type(e).__name__}: {e}", True
        entry = {
            "i": len(self.log),
            "tool": tool.name if tool else name,
            "args": str_args,
            "is_error": is_error,
            "action": self.wb.to_action(tool.name, str_args) if tool else None,
            "write": bool(tool and tool.name in self.wb.write_tools),
            "out_chars": len(text),
            "ms": round((time.perf_counter() - t0) * 1000, 3),
        }
        self.log.append(entry)
        if self.log_path:
            with self.log_path.open("a") as f:
                f.write(json.dumps(entry) + "\n")
        return text, is_error

    def snapshot(self) -> dict[str, Any]:
        s = self.wb.state.get_state()
        return {n: getattr(s, n).to_dict(orient="split", index=False) for n in self.wb.executed_state_fields}


def canon(rows: list[list[Any]]) -> list[tuple[str | None, ...]]:
    """Table rows in a comparable form: values as strings, missing values as None, rows sorted."""
    return sorted(tuple(None if pd.isna(v) else str(v) for v in row) for row in rows)


def graded_actions(log: list[dict[str, Any]]) -> list[str]:
    """Calls that executed. Calls that raised changed nothing and are left out, as in WorkBench."""
    return [e["action"] for e in log if not e["is_error"]]
