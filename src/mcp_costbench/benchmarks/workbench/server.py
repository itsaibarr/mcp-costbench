"""WorkBench as an MCP stdio server. One process serves one request on one fresh sandbox.

    python -m mcp_costbench.benchmarks.workbench.server --call-log calls.jsonl --end-state state.json [--root DIR]

--call-log: one JSON line per tool call (the server-side record that grading uses).
--end-state: the sandbox tables, written as JSON when the server shuts down (not exposed as a tool).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from fastmcp import FastMCP
from fastmcp.tools import Tool
from fastmcp.tools.base import ToolResult
from mcp.types import ToolAnnotations
from pydantic import PrivateAttr

from mcp_costbench.benchmarks.workbench.sandbox import Sandbox, tool_schemas
from mcp_costbench.benchmarks.workbench.vendor import DEFAULT_ROOT, load


class SandboxTool(Tool):
    _sandbox: Sandbox = PrivateAttr()

    async def run(self, arguments: dict[str, Any]) -> ToolResult:
        text, is_error = self._sandbox.call(self.name, arguments)
        return ToolResult(content=text, is_error=is_error)


def build(sandbox: Sandbox) -> FastMCP:
    server = FastMCP("workbench")
    for s in tool_schemas(sandbox.wb):
        tool = SandboxTool(
            name=s["name"],
            description=s["description"],
            parameters=s["input_schema"],
            annotations=ToolAnnotations(read_only_hint=s["read_only"]),
        )
        tool._sandbox = sandbox
        server.add_tool(tool)
    return server


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--call-log", type=Path, required=True)
    p.add_argument("--end-state", type=Path, required=True)
    p.add_argument("--root", type=Path, default=DEFAULT_ROOT, help="WorkBench checkout")
    a = p.parse_args(argv)
    sandbox = Sandbox(load(a.root), log_path=a.call_log)
    try:
        build(sandbox).run(show_banner=False)
    finally:
        a.end_state.write_text(json.dumps(sandbox.snapshot(), default=str))


if __name__ == "__main__":
    main()
