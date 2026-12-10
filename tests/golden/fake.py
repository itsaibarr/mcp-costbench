"""A scripted stand-in for the Anthropic client, shared by the golden-fixture generator and the equivalence tests.

Each `create(**kwargs)` call records the request as JSON at the moment it is sent (later in-place edits to the
message list do not leak back) and returns the next scripted reply as a real `anthropic.types.Message`.
"""

from __future__ import annotations

import json
from typing import Any

from anthropic.types import Message

TIMING_KEYS = {"s", "wall_s", "setup_s", "ms"}


def to_json(obj: Any) -> Any:
    """JSON-safe deep copy: SDK objects become their wire dicts."""
    return json.loads(json.dumps(obj, default=lambda o: o.model_dump(mode="json", exclude_none=True)))


def strip_timings(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: strip_timings(v) for k, v in obj.items() if k not in TIMING_KEYS}
    if isinstance(obj, list):
        return [strip_timings(v) for v in obj]
    return obj


class ScriptedModel:
    """replies: [{"blocks": [...], "stop_reason": str | None, "usage": {...}, "container": {...}}], used in order;
    `usage` and `container` are optional."""

    def __init__(self, replies: list[dict]):
        self.replies, self.requests, self._n = replies, [], 0
        self.messages = self

    def create(self, **kwargs: Any) -> Message:
        self.requests.append(to_json(kwargs))
        reply = self.replies[min(len(self.requests) - 1, len(self.replies) - 1)]
        blocks = []
        for block in reply["blocks"]:
            if block["type"] == "tool_use":
                blocks.append({"id": f"toolu_{self._n:04d}", **block})
                self._n += 1
            else:
                blocks.append(block)
        stop = reply.get("stop_reason") or ("tool_use" if any(b["type"] == "tool_use" for b in blocks) else "end_turn")
        usage = {
            "input_tokens": 50,
            "output_tokens": 120,
            "cache_creation_input_tokens": 300,
            "cache_read_input_tokens": 9000,
        } | reply.get("usage", {})
        return Message.model_validate(
            {
                "id": f"msg_{len(self.requests):04d}",
                "type": "message",
                "role": "assistant",
                "model": kwargs["model"],
                "content": blocks,
                "stop_reason": stop,
                "stop_sequence": None,
                "usage": usage,
            }
            | ({"container": reply["container"]} if "container" in reply else {})
        )
