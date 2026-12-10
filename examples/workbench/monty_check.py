"""Can code in FastMCP's Monty sandbox parse what WorkBench's read tools return? ($0: no model call.)

Calls one read tool per WorkBench domain from `execute` on a fresh server and `json.loads` each result inside the
sandbox. Result and notes: `monty-check.md` next to this file. Run: `uv run python examples/workbench/monty_check.py`.
"""

from __future__ import annotations

import asyncio
import json
import tempfile
from pathlib import Path

from fastmcp import Client
from fastmcp.experimental.client.code_mode import CodeModeClient

from mcp_costbench.benchmarks.workbench import WorkBench

READS = {
    "company_directory_find_email_address": {"name": "akira"},
    "calendar_search_events": {"query": "sync"},
    "email_search_emails": {"query": "akira"},
    "customer_relationship_manager_search_customers": {"customer_name": "Akira"},
    "project_management_search_tasks": {"task_name": "API"},
    "analytics_engaged_users_count": {"time_min": "2023-11-16", "time_max": "2023-11-30"},
}
CODE = """import json
r = await call_tool({name!r}, {args!r})
return [type(r).__name__, type(json.loads(r)).__name__]"""


async def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        server = WorkBench().server(Path(tmp) / "calls.jsonl", Path(tmp) / "state.json")
        async with Client(server) as client:
            code_mode = CodeModeClient(client)
            for name, args in READS.items():
                result = await code_mode.call_tool_mcp("execute", {"code": CODE.format(name=name, args=args)})
                text = "".join(getattr(c, "text", "") for c in result.content)
                print(f"| `{name}` | {'error: ' + text if result.is_error else ' -> '.join(json.loads(text))} |")


if __name__ == "__main__":
    asyncio.run(main())
