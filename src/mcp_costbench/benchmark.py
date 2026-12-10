"""The interface a benchmark implements. Adding a benchmark means writing one class with these members."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from fastmcp.client.transports import ClientTransport


@dataclass(frozen=True)
class Request:
    """One task given to every arm."""

    id: str
    task: str
    template_id: str
    """Requests made from the same template are correlated; the bootstrap resamples templates."""
    action_required: bool
    """False for do-nothing requests, where the correct end state is the starting state."""
    expected: Any = None
    """Whatever the benchmark's grader needs (WorkBench: the expected action list)."""
    split: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


class Benchmark(Protocol):
    """A benchmark may also set `fresh_state = True` to declare that `server` starts every request from the same
    state. Without it, a paired run refuses to start when any tool lacks `readOnlyHint`, since one arm's writes could
    leak into the other arm's starting state."""

    name: str
    system_prompt: str
    """Shared by every arm, so the arms differ only in design."""
    today: dt.date
    """The benchmark's "now", given to programs as TODAY."""

    def server(self, call_log: Path, end_state: Path) -> ClientTransport:
        """A fresh MCP server for one request. It must log every tool call to `call_log` (JSON lines) and write its
        final state to `end_state` when it shuts down; grading reads both."""
        ...

    def grade(self, request: Request, call_log: Path, end_state: Path | None) -> dict[str, Any]:
        """Grading fields for the record. Must include "correct" (bool: the end state is right), "n_tool_calls" and
        "n_writes" (successful calls that change state; on do-nothing requests the report counts runs with one)."""
        ...
