"""Run settings. Every behaviour switch is a field here; nothing is read from environment variables."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ModelConfig:
    """Model API settings, shared by every arm of a comparison so the arms differ only in design."""

    model: str = "claude-sonnet-5-5"
    effort: str | None = None
    """`output_config.effort`; None leaves the model default."""
    thinking: str | None = None
    """None omits the parameter; "disabled" or "adaptive" set it (see `llm.thinking_param`)."""
    parallel_tools: bool = True
    max_turns: int = 12
    """Model calls per request in the loop arm."""
    max_tokens: int = 4096
    """Output cap per model call."""
    timeout_s: float = 120.0
    """Wall-clock cap per request, setup included."""


@dataclass(frozen=True)
class ProgramConfig:
    """Program-writer settings. The defaults are the Test 2 design of the paper."""

    rules: str | None = None
    """Instructions placed before the tool API; None uses `prompts.PROGRAM_RULES`. A benchmark may supply its own
    (WorkBench's Test 1 rules add two hints about its tools)."""
    compact_docs: bool = True
    """Shorten each tool description to its summary, parameter notes, return line and first example."""
    terse: bool = True
    """Ask for short code (positional arguments, short names), which cuts output tokens."""
    repairs: int = 1
    """Extra model calls allowed after the program raises; each sees the error and the calls already made."""
    shape_memory: bool = True
    """Show the model the result shapes (kinds, keys, list caps) seen in this run's earlier tool results."""
    review: bool = True
    """When a program finishes without a write, give the model one look at what it read."""
    result_chars: int = 1000
    """Characters of each tool result shown in the repair and review prompts."""


# The two designs measured in the paper, with the paper's model settings.
PAPER_MODEL = ModelConfig(model="claude-sonnet-5-5", effort="low", thinking="disabled", max_turns=8)
TEST2_PROGRAM = ProgramConfig()
