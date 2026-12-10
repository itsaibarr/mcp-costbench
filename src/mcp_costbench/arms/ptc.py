"""Anthropic programmatic tool calling: the model writes Python that runs in Anthropic's code execution container and
calls the MCP tools from there.

Each tool call the code makes pauses the response (`stop_reason` "tool_use", the block's `caller` names the code
execution tool); the harness runs it on the MCP server and sends back only `tool_result` blocks, with the container
id, and the code continues. Intermediate results reach the running code, not the model's context.

Cost: `usd` covers tokens only. Container time is billed separately by the API ($0.05 per container-hour after the
organization's free hours, at least 5 minutes per use); each model call records `code_execution_requests` and the
record its `container_id`, so it can be priced afterwards.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

from fastmcp import Client
from mcp.types import Tool

from mcp_costbench.arms.loop import cache_tail, result_text, tool_definitions
from mcp_costbench.config import ModelConfig
from mcp_costbench.llm import CACHE, ModelClient, request, timed_create, usage
from mcp_costbench.pricing import PriceTable
from mcp_costbench.records import Record

CODE_EXECUTION = "code_execution_20260521"
"""Same runtime as code_execution_20260120; its description tells the model about the 90 s limit per Python cell."""
TOOL_TIMEOUT_S = 30.0


def code_execution_requests(resp: Any) -> int:
    """`usage.server_tool_use.code_execution_requests`, which the SDK's model does not declare."""
    return int(getattr(getattr(resp.usage, "server_tool_use", None), "code_execution_requests", 0) or 0)


class PtcArm:
    """`cfg.max_turns` caps model turns: calls made after direct tool results, and resumed calls in which the model
    starts new code. Calls that resume paused code (after programmatic tool results or a `pause_turn`) are recorded
    as `kind` "resume"."""

    def __init__(
        self,
        cfg: ModelConfig,
        llm: ModelClient,
        system_prompt: str,
        prices: PriceTable | None = None,
        label: str = "ptc",
    ):
        if not cfg.parallel_tools:
            raise ValueError("programmatic tool calling does not support disable_parallel_tool_use")
        self.cfg, self.llm, self.system_prompt, self.label = cfg, llm, system_prompt, label
        self.prices = prices or PriceTable()
        self.prices[cfg.model]  # fail now, not after a billed call: an unpriced call would escape the budget

    async def run(self, task: str, client: Client[Any], tools: list[Tool], rec: Record, deadline: float) -> None:
        """Fill `rec` (status, model_calls, tool_calls, final_text, container_id). A fresh container per request."""
        defs = [{"type": CODE_EXECUTION, "name": "code_execution"}]
        defs += [d | {"allowed_callers": [CODE_EXECUTION]} for d in tool_definitions(tools)]
        system = [{"type": "text", "text": self.system_prompt, "cache_control": CACHE}]
        messages: list[dict[str, Any]] = [{"role": "user", "content": task}]
        container: str | None = None
        turns, kind = 0, "turn"
        while True:
            if kind == "turn":
                if turns == self.cfg.max_turns:
                    rec["status"] = "cap_turns"
                    return
                turns += 1
            if messages[-1]["role"] == "user":  # after a pause_turn the history ends on the assistant
                cache_tail(messages)
            kw = request(self.cfg, system, messages) | {"tools": defs}
            if container:
                kw["container"] = container
            resp, seconds = await timed_create(self.llm, kw)
            u = usage(resp)
            rec["model_calls"].append(
                u
                | {
                    "s": round(seconds, 3),
                    "stop_reason": resp.stop_reason,
                    "usd": self.prices.call_usd(self.cfg.model, u),
                    "kind": kind,
                    "code_execution_requests": code_execution_requests(resp),
                }
            )
            if resp.container:
                container = rec["container_id"] = resp.container.id
            messages.append({"role": "assistant", "content": resp.content})
            if kind == "resume" and any(b.type == "server_tool_use" for b in resp.content):  # new code: a turn
                if turns == self.cfg.max_turns:
                    rec["status"] = "cap_turns"
                    return
                turns += 1
            if resp.stop_reason == "max_tokens":
                rec["status"] = "cap_max_tokens"
                return
            if resp.stop_reason == "pause_turn":  # the server's own loop paused: send the history back unchanged
                kind = "resume"
                continue
            uses = [b for b in resp.content if b.type == "tool_use"]
            if not uses:
                rec["status"] = "done"
                rec["final_text"] = "".join(b.text for b in resp.content if b.type == "text")
                return
            results = await asyncio.gather(*(self._call(client, b, rec) for b in uses))
            messages.append({"role": "user", "content": list(results)})  # only tool_result blocks
            programmatic = all(b.caller is not None and b.caller.type != "direct" for b in uses)
            kind = "resume" if programmatic else "turn"

    async def _call(self, client: Client[Any], block: Any, rec: Record) -> dict[str, Any]:
        caller = "direct" if block.caller is None or block.caller.type == "direct" else "code"
        t0 = time.perf_counter()
        try:
            pending = client.call_tool(block.name, block.input, raise_on_error=False)
            result = await asyncio.wait_for(pending, TOOL_TIMEOUT_S)
            text, is_error = result_text(result) or "(empty)", bool(result.is_error)
        except TimeoutError:
            text, is_error = f"Error: the tool did not answer within {TOOL_TIMEOUT_S:g} s; it may have run", True
        call = {"name": block.name, "s": round(time.perf_counter() - t0, 4), "is_error": is_error, "caller": caller}
        rec["tool_calls"].append(call)
        return {"type": "tool_result", "tool_use_id": block.id, "content": text, "is_error": is_error}
