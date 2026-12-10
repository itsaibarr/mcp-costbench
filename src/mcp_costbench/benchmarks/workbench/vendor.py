"""The one place that imports WorkBench (https://github.com/olly-styles/WorkBench, MIT).

WorkBench is used unmodified. Two changes are applied in memory when it is loaded: its data paths are made absolute
(it reads cwd-relative paths), and its sandbox state is made process-global instead of thread-local, so the MCP
server's worker threads and the harness all see one sandbox per process.
"""

from __future__ import annotations

import logging
import sys
import types
from dataclasses import dataclass
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_ROOT = REPO_ROOT / "vendor" / "workbench"


@dataclass(frozen=True)
class WorkBenchModules:
    root: Path
    state: Any
    tools: list[Any]
    """In the order WorkBench gives its agent with tool_selection="all"."""
    write_tools: frozenset[str]
    tool_to_openai_schema: Any
    executed_state_fields: list[str]
    to_action: Any
    """WorkBench's converter from a call to its action string, which grading compares."""
    is_correct: Any
    has_side_effects: Any
    replay_actions: Any
    """execute_actions_and_reset_state: WorkBench's own replay of an action list."""
    current_time: Any


_loaded: WorkBenchModules | None = None


def load(root: Path = DEFAULT_ROOT) -> WorkBenchModules:
    """Import WorkBench from `root`, once per process: its modules are imported as the top-level package `src`, so a
    second checkout cannot be loaded beside the first."""
    global _loaded  # noqa: PLW0603 - one WorkBench per process is a property of its import layout
    root = root.resolve()
    if _loaded is not None:
        if _loaded.root != root:
            raise RuntimeError(f"WorkBench is already loaded from {_loaded.root}; one checkout per process")
        return _loaded
    if not (root / "src" / "tools").is_dir():
        raise FileNotFoundError(f"no WorkBench checkout at {root} (expected src/tools); pass --workbench or root=")
    sys.path.insert(0, str(root))
    from src.data_generation.data_generation_utils import HARDCODED_CURRENT_TIME
    from src.evals.actions import (
        EXECUTED_STATE_FIELDS,
        convert_intermediate_step_to_function_call,
        execute_actions_and_reset_state,
    )
    from src.evals.evaluation import has_side_effects, is_correct
    from src.tools import state, toolkits
    from src.tools.tool import tool_to_openai_schema

    state._CSV_PATHS = {k: str(root / v) for k, v in state._CSV_PATHS.items()}
    state._local = types.SimpleNamespace()
    logging.getLogger("src.evals.actions").setLevel(logging.ERROR)
    _loaded = WorkBenchModules(
        root=root,
        state=state,
        tools=(
            toolkits.email_toolkit
            + toolkits.calendar_toolkit
            + toolkits.analytics_toolkit
            + toolkits.project_management_toolkit
            + toolkits.customer_relationship_manager_toolkit
            + toolkits.company_directory_toolkit
        ),
        write_tools=frozenset(t.name for t in toolkits.tools_with_side_effects),
        tool_to_openai_schema=tool_to_openai_schema,
        executed_state_fields=list(EXECUTED_STATE_FIELDS),
        to_action=convert_intermediate_step_to_function_call,
        is_correct=is_correct,
        has_side_effects=has_side_effects,
        replay_actions=execute_actions_and_reset_state,
        current_time=HARDCODED_CURRENT_TIME,
    )
    return _loaded
