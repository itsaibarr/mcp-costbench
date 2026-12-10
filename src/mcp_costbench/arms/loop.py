"""The tool-calling loop: one model call per round; the model sees each tool result before its next step."""

from __future__ import annotations

import time
from typing import Any

from fastmcp import Client
from mcp.types import Tool

from mcp_costbench.config import ModelConfig
from mcp_costbench.llm import CACHE, ModelClient, request, timed_create, usage
from mcp_costbench.pricing import PriceTable
from mcp_costbench.records import Record


def tool_definitions(tools: list[Tool]) -> list[dict[str, Any]]:
    """MCP tool list as Messages API tool definitions; the last one carries the cache breakpoint for the list."""
    defs: list[dict[str, Any]] = [
        {"name": t.name}
        | ({"description": t.description} if t.description is not None else {})
        | {"input_schema": t.input_schema}
        for t in tools
    ]
    if defs:
        defs[-1] = defs[-1] | {"cache_control": CACHE}
    return defs


def cache_tail(messages: list[dict[str, Any]]) -> None:
    """Move the rolling cache breakpoint to the newest user turn, so each call reads the history the previous call
    wrote. Older user-turn breakpoints are removed to stay within the API's four (system, tools, tail)."""
    for m in messages:
        if m["role"] == "user" and isinstance(m["content"], list):
            for b in m["content"]:
                b.pop("cache_control", None)
    last = messages[-1]
    if isinstance(last["content"], str):
        last["content"] = [{"type": "text", "text": last["content"]}]
    last["content"][-1]["cache_control"] = CACHE


class LoopArm:
    """Native tool calling with parallel calls allowed, the benchmark's system prompt and a cached history."""

    def __init__(
        self,
        cfg: ModelConfig,
        llm: ModelClient,
        system_prompt: str,
        prices: PriceTable | None = None,
        label: str = "loop",
    ):
        self.cfg, self.llm, self.system_prompt, self.label = cfg, llm, system_prompt, label
        self.prices = prices or PriceTable()
        self.prices[cfg.model]  # fail now, not after a billed call: an unpriced call would escape the budget

    async def run(self, task: str, client: Client[Any], tools: list[Tool], rec: Record, deadline: float) -> None:
        """Fill `rec` (status, model_calls, tool_calls, final_text). The runner enforces the wall cap."""
        defs = tool_definitions(tools)
        system = [{"type": "text", "text": self.system_prompt, "cache_control": CACHE}]
        messages: list[dict[str, Any]] = [{"role": "user", "content": task}]
        for _ in range(self.cfg.max_turns):
            cache_tail(messages)
            kw = request(self.cfg, system, messages) | {"tools": defs}
            if not self.cfg.parallel_tools:
                kw["tool_choice"] = {"type": "auto", "disable_parallel_tool_use": True}
            resp, seconds = await timed_create(self.llm, kw)
            u = usage(resp)
            rec["model_calls"].append(
                u
                | {
                    "s": round(seconds, 3),
                    "stop_reason": resp.stop_reason,
                    "usd": self.prices.call_usd(self.cfg.model, u),
                }
            )
            messages.append({"role": "assistant", "content": resp.content})
            if resp.stop_reason == "max_tokens":
                rec["status"] = "cap_max_tokens"
                return
            uses = [b for b in resp.content if b.type == "tool_use"]
            if not uses:
                rec["status"] = "done"
                rec["final_text"] = "".join(b.text for b in resp.content if b.type == "text")
                return
            results = []
            for b in uses:
                result, seconds = await call_tool(client, b.name, b.input)
                rec["tool_calls"].append({"name": b.name, "s": round(seconds, 4), "is_error": result.is_error})
                text = result_text(result)
                results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": b.id,
                        "content": text or "(empty)",
                        "is_error": result.is_error,
                    }
                )
            messages.append({"role": "user", "content": results})
        rec["status"] = "cap_turns"


async def call_tool(client: Client[Any], name: str, args: Any) -> tuple[Any, float]:
    t0 = time.perf_counter()
    result = await client.call_tool(name, args, raise_on_error=False)
    return result, time.perf_counter() - t0


def result_text(result: Any) -> str:
    return "".join(getattr(c, "text", "") for c in result.content)
