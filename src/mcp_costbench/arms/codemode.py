"""FastMCP CodeMode: the tool-calling loop over CodeMode's meta-tools instead of the server's own tools.

The model sees `execute` (Python run in a local Monty sandbox, where `await call_tool(name, params)` calls the real
MCP tool) and, in progressive mode, `search` and `get_schema` to find tools first; in inline mode, `execute` alone,
with every tool's schema in its description. Each backend call the sandboxed code makes is logged in the record's
`inner_calls`; `tool_calls` lists the meta-tool calls the model made.

Needs the `codemode` extra (`pip install "mcp-costbench[codemode]"`), which installs the Monty sandbox.
"""

from __future__ import annotations

import importlib.util
import json
import time
from typing import Any, cast

from fastmcp import Client
from fastmcp.experimental.client.code_mode import CodeModeClient
from fastmcp.experimental.transforms.code_mode import SandboxProvider
from mcp.types import CallToolResult, Tool

from mcp_costbench.arms.loop import LoopArm
from mcp_costbench.config import ModelConfig
from mcp_costbench.llm import ModelClient
from mcp_costbench.pricing import PriceTable
from mcp_costbench.records import Record

EXECUTE_DESCRIPTION = (
    "Chain `await call_tool(...)` calls in one Python block; prefer returning the final answer from a single block.\n"
    "Use `return` to produce output.\n"
    "Only `call_tool(tool_name: str, params: dict) -> Any` is available in scope."
)
"""FastMCP's own description of `execute` (4.2.7); inline mode appends the tool schemas to it."""


def inline_description(tools: list[Tool]) -> str:
    schemas = [{"name": t.name, "description": t.description or "", "parameters": t.input_schema} for t in tools]
    return EXECUTE_DESCRIPTION + "\n\nTools you can call:\n" + json.dumps(schemas, indent=1)


class _LoggedClient:
    """The MCP client as CodeMode sees it: the same calls, each one logged in the record."""

    def __init__(self, client: Client[Any], rec: Record):
        self.client, self.rec = client, rec

    async def list_tools(self) -> list[Tool]:
        return await self.client.list_tools()

    async def call_tool_mcp(self, name: str, arguments: dict[str, Any]) -> CallToolResult:
        t0, is_error = time.perf_counter(), True
        try:
            result = await self.client.call_tool_mcp(name, arguments)
            is_error = result.is_error
            return result
        finally:  # a call that raises (transport error) is logged too, as an error
            call = {"name": name, "args": arguments, "is_error": is_error, "s": round(time.perf_counter() - t0, 4)}
            self.rec.setdefault("inner_calls", []).append(call)


class CodeModeArm:
    def __init__(
        self,
        cfg: ModelConfig,
        llm: ModelClient,
        system_prompt: str,
        *,
        inline: bool = False,
        sandbox: SandboxProvider | None = None,
        prices: PriceTable | None = None,
        label: str = "codemode",
    ):
        """`sandbox` defaults to FastMCP's Monty sandbox (30 s and 100 MB per `execute`)."""
        if sandbox is None and importlib.util.find_spec("pydantic_monty") is None:  # fail now, not mid-run
            raise ImportError('the CodeMode arm needs the Monty sandbox: pip install "mcp-costbench[codemode]"')
        self.loop = LoopArm(cfg, llm, system_prompt, prices=prices, label=label)
        self.cfg, self.prices, self.label = cfg, self.loop.prices, label
        self.inline, self.sandbox = inline, sandbox

    async def run(self, task: str, client: Client[Any], tools: list[Tool], rec: Record, deadline: float) -> None:
        """Fill `rec` as the loop arm does, plus `inner_calls`."""
        code_mode = CodeModeClient(
            cast(Client[Any], _LoggedClient(client, rec)),
            sandbox_provider=self.sandbox,
            discovery_tools=[] if self.inline else None,
            execute_description=inline_description(tools) if self.inline else None,
        )
        rec.setdefault("inner_calls", [])
        await self.loop.run(task, cast(Client[Any], code_mode), await code_mode.list_tools(), rec, deadline)
