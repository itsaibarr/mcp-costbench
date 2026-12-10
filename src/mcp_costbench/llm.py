"""Anthropic Messages API helpers shared by the arms: request settings, cache breakpoints, timed calls."""

from __future__ import annotations

import asyncio
import contextvars
import functools
import time
from collections.abc import Callable
from typing import Any, Protocol

import anthropic
import httpx2
from anthropic.types import Message

from mcp_costbench.config import ModelConfig
from mcp_costbench.pricing import USAGE_KEYS, base_model

CACHE: dict[str, str] = {"type": "ephemeral"}


class MessagesAPI(Protocol):
    @property
    def create(self) -> Callable[..., Any]:
        """Called with the request's keyword arguments; returns an `anthropic.types.Message`."""
        ...


class ModelClient(Protocol):
    """What the arms need from a client: `anthropic.Anthropic` or a test double."""

    @property
    def messages(self) -> MessagesAPI: ...


def anthropic_client(api_key: str | None = None) -> anthropic.Anthropic:
    """The client used in the paper's runs. A response that stalls for 30 s is retried (up to 3 times) instead of
    holding the request until its wall cap; every arm gets the same client. The key defaults to ANTHROPIC_API_KEY."""
    return anthropic.Anthropic(api_key=api_key, timeout=anthropic.Timeout(30.0, connect=5.0), max_retries=3)


def thinking_param(cfg: ModelConfig) -> dict[str, str] | None:
    """Sonnet 5.5 rejects thinking "disabled"; its thinking-off mode is "between_tools"."""
    if not cfg.thinking:
        return None
    off = cfg.thinking == "disabled" and base_model(cfg.model) == "claude-sonnet-5-5"
    return {"type": "between_tools" if off else cfg.thinking}


def request(cfg: ModelConfig, system: list[dict[str, Any]], messages: list[dict[str, Any]]) -> dict[str, Any]:
    """Keyword arguments for `messages.create` common to every arm; an arm adds its tools if it has any."""
    kw: dict[str, Any] = {"model": cfg.model, "max_tokens": cfg.max_tokens, "system": system, "messages": messages}
    if cfg.effort:
        kw["output_config"] = {"effort": cfg.effort}
    if thinking := thinking_param(cfg):
        kw["thinking"] = thinking
    return kw


def usage(resp: Message) -> dict[str, int]:
    return {k: getattr(resp.usage, k) or 0 for k in USAGE_KEYS}


InFlight = list[tuple["asyncio.Future[Message]", float]]
IN_FLIGHT: contextvars.ContextVar[InFlight | None] = contextvars.ContextVar("in_flight", default=None)
"""Model calls started but not yet returned in the current request. Cancelling a request does not stop the SDK call
in its worker thread, and the API bills it, so the runner awaits whatever is left here to price it."""


async def timed_create(llm: ModelClient, kwargs: dict[str, Any]) -> tuple[Message, float]:
    """Run the blocking SDK call in a thread; return the reply and its wall time in seconds."""
    t0 = time.perf_counter()
    future: asyncio.Future[Message] = asyncio.get_running_loop().run_in_executor(
        None, functools.partial(llm.messages.create, **kwargs)
    )
    pending = IN_FLIGHT.get()
    if pending is not None:
        pending.append((future, t0))
    resp = await asyncio.shield(future)  # on cancellation the call keeps running and stays in IN_FLIGHT
    if pending is not None:
        pending.remove((future, t0))
    return resp, time.perf_counter() - t0


async def finish_in_flight(pending: InFlight) -> list[tuple[Message, float]]:
    """Wait for model calls a cancelled request left running; the replies that arrived, with their wall times."""
    done = []
    for future, t0 in pending:
        try:
            done.append((await future, time.perf_counter() - t0))
        except Exception:
            continue
    pending.clear()
    return done


def is_connection_failure(e: BaseException) -> bool:
    """The request never got an answer because of the network (DNS, connect, pool or write failure). A read
    timeout means the model was slow on this request; that counts as the arm's failure, not an outage."""
    return isinstance(e, anthropic.APIConnectionError) and not isinstance(e.__cause__, httpx2.ReadTimeout)
