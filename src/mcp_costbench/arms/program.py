"""The program writer: one model call writes a Python program over the MCP tools, and the host runs it.

Intermediate results stay in the program and never pass through the model. The model is called again only to
repair a program that raised, or (with `review`) to take one look at what a program read when it changed nothing.

Security note: programs run with `exec` in this process with full Python builtins, so a program can import modules,
open files and read environment variables (including the API key). Nothing is sandboxed. Run the arm only against
test servers with no real credentials, as the paper did, or put it behind a real sandbox. A program blocked in a tool
call can outlive its request by up to the tool timeout. The deadline is checked between program lines, so it cannot
stop one long C-level operation (`10**10**9`, a backtracking regex), and a program that catches BaseException in an
endless loop keeps a CPU busy until the process ends (it runs in a daemon thread, so it does not block exit); only a
subprocess sandbox stops those.
"""

from __future__ import annotations

import asyncio
import contextlib
import contextvars
import datetime as dt
import json
import re
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from types import FrameType
from typing import Any

from fastmcp import Client
from mcp.types import Tool
from pydantic_core import to_jsonable_python

from mcp_costbench import prompts
from mcp_costbench.arms.loop import result_text
from mcp_costbench.config import ModelConfig, ProgramConfig
from mcp_costbench.llm import CACHE, ModelClient, request, timed_create, usage
from mcp_costbench.pricing import PriceTable
from mcp_costbench.records import Record
from mcp_costbench.shapes import ShapeMemory

TOOL_TIMEOUT_S = 30.0
LOG_LINES = 20
"""Tool calls shown to a repair or review call (the most recent)."""


class ToolError(Exception):
    """Raised inside a program when a tool call fails."""


class ProgramDeadline(BaseException):
    """The program ran past the request's wall cap. A BaseException, so a program's own `except Exception` cannot
    swallow it."""


def parse_result(text: str) -> Any:
    """A tool's text result as JSON when it is JSON, else the text itself."""
    try:
        return json.loads(text)
    except (ValueError, TypeError):
        return text


def compact_doc(desc: str) -> str:
    """A numpy-style docstring cut to its summary, parameter notes, return line and first example."""
    out: list[str] = []
    section = "summary"
    for line in (x.strip() for x in desc.strip().splitlines()):
        if line in ("Parameters", "Returns", "Examples"):
            section = line
            continue
        if not line or set(line) <= {"-"}:
            continue
        keep = (
            section == "summary"
            or (section in ("Parameters", "Returns") and not re.match(r"^\w+\s*:", line))
            or (section == "Examples" and len(out) < 99)
        )
        if keep:
            out.append(line)
            if section == "Examples" and not line.startswith(">>>"):
                section = "done"
    return " ".join(out).replace("{{", "{").replace("}}", "}")


def api_doc(tools: list[Tool], compact: bool) -> str:
    """The tools as Python function stubs with their descriptions as docstrings."""
    out = []
    for t in tools:
        params = (t.input_schema or {}).get("properties", {})
        signature = ", ".join(f"{a}=None" for a in params)
        doc = compact_doc(t.description or "") if compact else (t.description or "").strip()
        out.append(f'def {t.name}({signature}):\n    """{doc}"""')
    return "\n\n".join(out)


def extract_code(text: str) -> str:
    m = re.search(r"```(?:python)?\n(.*?)```", text, re.S)
    return (m.group(1) if m else text).strip()


def run_program(code: str, namespace: dict[str, Any], deadline: float) -> None:
    """exec with a line-level stop at `deadline` (perf_counter time), so a looping program cannot run forever.

    Whatever a program raises stays inside its request: after the deadline it is ProgramDeadline (a timeout), and a
    BaseException that is not an Exception (`exit()`, GeneratorExit, CancelledError, a custom one) becomes a
    RuntimeError, a program error, instead of ending the whole run."""

    fired = False

    def tracer(frame: FrameType, event: str, arg: Any) -> Any:
        nonlocal fired
        if frame.f_code.co_filename != "<program>":  # host code (tool calls, the stdlib) runs untraced
            return None
        if time.perf_counter() > deadline:
            fired = True  # the global tracer is dropped once it raises; a frame's local one may keep firing
            raise ProgramDeadline("program ran past the request's wall cap")
        return tracer

    sys.settrace(tracer)
    try:
        exec(compile(code, "<program>", "exec"), namespace)
    except BaseException as e:
        if isinstance(e, ProgramDeadline):
            raise
        if fired:  # it caught the deadline, then failed: still a timeout
            raise ProgramDeadline("program ran past the request's wall cap") from e
        if not isinstance(e, Exception):
            raise RuntimeError(f"program raised {type(e).__name__}") from e
        raise
    finally:
        sys.settrace(None)
    if fired:  # it caught the deadline and finished anyway: still a timeout
        raise ProgramDeadline("program ran past the request's wall cap")


async def in_daemon_thread(fn: Callable[..., None], *args: Any) -> None:
    """Like `asyncio.to_thread` (same context), but in a daemon thread, so a program that never ends cannot keep the
    process from exiting."""
    loop = asyncio.get_running_loop()
    future = loop.create_future()
    context = contextvars.copy_context()

    def settle(error: BaseException | None) -> None:
        if future.done():  # the request was cancelled at its deadline
            return
        if error:
            future.set_exception(error)
        else:
            future.set_result(None)

    def target() -> None:
        error: BaseException | None = None
        try:
            context.run(fn, *args)
        except BaseException as e:
            error = e
        with contextlib.suppress(RuntimeError):  # the loop has closed: nobody is waiting
            loop.call_soon_threadsafe(settle, error)

    threading.Thread(target=target, daemon=True).start()
    await future


def read_only(tool: Tool) -> bool:
    return bool(tool.annotations and tool.annotations.read_only_hint)


class ProgramArm:
    def __init__(
        self,
        cfg: ModelConfig,
        llm: ModelClient,
        system_prompt: str,
        *,
        today: dt.date,
        program: ProgramConfig | None = None,
        prices: PriceTable | None = None,
        label: str = "program",
    ):
        """`today` is the benchmark's date (`Benchmark.today`), given to programs as TODAY; it must match the date
        the system prompt states, so it has no default."""
        self.cfg, self.llm, self.system_prompt, self.label = cfg, llm, system_prompt, label
        self.program = program or ProgramConfig()
        self.today = today
        self.prices = prices or PriceTable()
        self.prices[cfg.model]  # fail now, not after a billed call: an unpriced call would escape the budget
        self.shapes = ShapeMemory()
        """Learned across this arm's requests; the runner saves it so a resumed run continues with it."""

    def save_state(self, folder: Path) -> None:
        if self.program.shape_memory:
            self.shapes.save(folder / "shapes.json")

    def load_state(self, folder: Path) -> None:
        if self.program.shape_memory:
            self.shapes.load(folder / "shapes.json")

    def system(self, tools: list[Tool]) -> list[dict[str, Any]]:
        rules = (self.program.rules or prompts.PROGRAM_RULES) + (prompts.TERSE if self.program.terse else "")
        system: list[dict[str, Any]] = [
            {"type": "text", "text": self.system_prompt},
            {
                "type": "text",
                "text": rules + "\n\n" + api_doc(tools, self.program.compact_docs),
                "cache_control": CACHE,
            },
        ]
        shapes = self.shapes.doc() if self.program.shape_memory else ""
        if shapes:  # its own cached block: it changes only when a new tool, kind or key is seen
            system.append({"type": "text", "text": prompts.SHAPES_HEADER + shapes, "cache_control": CACHE})
        return system

    async def run(self, task: str, client: Client[Any], tools: list[Tool], rec: Record, deadline: float) -> None:
        """Fill `rec` (status, model_calls, tool_calls, programs, program, program_error, review)."""
        session = _Session(self, client, tools, rec, asyncio.get_running_loop())
        try:
            await self._attempts(task, session, tools, rec, deadline)
        finally:  # a program thread still in a tool call must not touch the record or shapes from now on
            session.closed = True

    async def _attempts(self, task: str, session: _Session, tools: list[Tool], rec: Record, deadline: float) -> None:
        kw = request(self.cfg, self.system(tools), [{"role": "user", "content": task}])
        repairs, review, kind = self.program.repairs, self.program.review, "initial"
        while True:
            resp, seconds = await timed_create(self.llm, kw)
            u = usage(resp)
            rec["model_calls"].append(
                u
                | {
                    "s": round(seconds, 3),
                    "stop_reason": resp.stop_reason,
                    "usd": self.prices.call_usd(self.cfg.model, u),
                    "kind": kind,
                }
            )
            if resp.stop_reason == "max_tokens":
                rec["status"] = "cap_max_tokens"
                return
            text = "".join(b.text for b in resp.content if b.type == "text")
            code = extract_code(text)
            rec.setdefault("programs", []).append(code)
            rec["program"] = code
            try:
                await in_daemon_thread(run_program, code, session.namespace(), deadline)
            except ProgramDeadline:  # past the wall cap: no repair call
                rec["status"] = "cap_timeout"
                return
            except Exception as e:
                error = f"{type(e).__name__}: {e}"[:300]
                rec["status"], rec["program_error"] = "program_error", error
                if not repairs:
                    return
                repairs, kind = repairs - 1, "repair"
                follow_up = prompts.REPAIR.format(error=error, calls=session.recent_calls())
            else:
                rec["status"] = "done"
                if not (review and not session.wrote and session.log):
                    return
                review, kind, rec["review"] = False, "review", True
                follow_up = prompts.REVIEW.format(calls=session.recent_calls())
            kw["messages"] = [
                *kw["messages"],
                {"role": "assistant", "content": text},
                {"role": "user", "content": follow_up},
            ]
            session.log.clear()


class _Session:
    """Tool functions for one request's programs. They run in the program's worker thread and call the MCP client on
    the event loop."""

    def __init__(
        self,
        arm: ProgramArm,
        client: Client[Any],
        tools: list[Tool],
        rec: Record,
        loop: asyncio.AbstractEventLoop,
    ):
        self.arm, self.client, self.tools, self.rec, self.loop = arm, client, tools, rec, loop
        self.read_only = {t.name: read_only(t) for t in tools}
        self.log: list[str] = []
        self.wrote: list[str] = []
        self.closed = False
        """Set when the request ends; a tool call returning after that raises instead of logging."""

    def recent_calls(self) -> str:
        return "\n".join(self.log[-LOG_LINES:])

    def namespace(self) -> dict[str, Any]:
        """A fresh namespace per program: the tools, a no-op print, and date, regex and JSON helpers."""
        return {t.name: self._function(t) for t in self.tools} | {
            "print": lambda *a, **k: None,
            "datetime": dt.datetime,
            "timedelta": dt.timedelta,
            "date": dt.date,
            "re": re,
            "json": json,
            "ToolError": ToolError,
            "TODAY": self.arm.today,
        }

    def _function(self, tool: Tool) -> Any:
        name, order = tool.name, list((tool.input_schema or {}).get("properties", {}))

        def call(*positional: Any, **named: Any) -> Any:
            given = (dict(zip(order, positional, strict=False)) | named).items()
            # as JSON values (dates become ISO strings), exactly as the MCP client would send them
            args = to_jsonable_python({k: v for k, v in given if v is not None})
            future = asyncio.run_coroutine_threadsafe(
                self.client.call_tool(name, args, raise_on_error=False), self.loop
            )
            try:
                result = future.result(TOOL_TIMEOUT_S)
            except TimeoutError:
                future.cancel()  # the server may still finish the call: log it so a repair does not repeat it blindly
                if self.closed:
                    raise ProgramDeadline("the request ended during this tool call") from None
                self.rec["tool_calls"].append({"name": name, "args": args, "is_error": True, "timed_out": True})
                if not self.read_only.get(name):
                    self.wrote.append(name)
                self.log.append(f"{name}({json.dumps(args)}) -> TIMED OUT after {TOOL_TIMEOUT_S} s; it may have run")
                raise
            if self.closed:  # the request ended while this call ran: its record is final
                raise ProgramDeadline("the request ended during this tool call")
            text = result_text(result)
            self.rec["tool_calls"].append({"name": name, "args": args, "is_error": result.is_error})
            if not self.read_only.get(name) and not result.is_error:  # a failed write changed nothing
                self.wrote.append(name)
            shown = text[: self.arm.program.result_chars]
            self.log.append(f"{name}({json.dumps(args)}) -> {'ERROR ' if result.is_error else ''}{shown}")
            if result.is_error:
                raise ToolError(text[:300])
            value = parse_result(text)
            self.arm.shapes.see(name, value)
            return value

        return call
