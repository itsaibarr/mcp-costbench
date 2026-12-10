"""Dollar cost of a model call from its reported token counts.

Cost is computed, not billed: each token type is multiplied by its list price. Prompt caching makes the types
differ a lot in price, so a record keeps all four counts per call.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

USAGE_KEYS = ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")


def base_model(model: str) -> str:
    """A dated model id (claude-haiku-4-5-20251001) as its alias (claude-haiku-4-5)."""
    return re.sub(r"-\d{8}$", "", model)


@dataclass(frozen=True)
class Price:
    """US dollars per million tokens."""

    input: float
    output: float
    cache_write: float
    cache_read: float
    long_prompt_tokens: int | None = None
    """Above this many prompt tokens the whole request is billed at `long_prompt_factor`."""
    long_prompt_factor: float = 1.0


# List prices used in the paper (checked 2026-12-06).
DEFAULT_PRICES: dict[str, Price] = {
    "claude-haiku-4-5": Price(1.00, 5.00, 1.25, 0.10),
    "claude-haiku-5-5": Price(0.10, 0.50, 0.125, 0.01, long_prompt_tokens=100_000, long_prompt_factor=5.0),
    "claude-sonnet-5-5": Price(2.00, 10.00, 2.50, 0.10),
}


class PriceTable:
    def __init__(self, prices: Mapping[str, Price] | None = None):
        self.prices = dict(DEFAULT_PRICES if prices is None else prices)

    @classmethod
    def from_file(cls, path: str | Path) -> PriceTable:
        """JSON: {"model-id": {"input": .., "output": .., "cache_write": .., "cache_read": ..}, ...}"""
        raw = json.loads(Path(path).read_text())
        return cls({model: Price(**p) for model, p in raw.items()})

    def __getitem__(self, model: str) -> Price:
        model = base_model(model)
        if model not in self.prices:  # never price an unknown model at $0
            raise KeyError(f"no price for model {model!r}; add it to the price table")
        return self.prices[model]

    def call_usd(self, model: str, usage: Mapping[str, int]) -> float:
        p = self[model]
        prompt = usage["input_tokens"] + usage["cache_creation_input_tokens"] + usage["cache_read_input_tokens"]
        k = p.long_prompt_factor if p.long_prompt_tokens is not None and prompt > p.long_prompt_tokens else 1.0
        return (
            k
            * (
                usage["input_tokens"] * p.input
                + usage["output_tokens"] * p.output
                + usage["cache_creation_input_tokens"] * p.cache_write
                + usage["cache_read_input_tokens"] * p.cache_read
            )
            / 1e6
        )

    def split_usd(self, model: str, usage: Mapping[str, int]) -> dict[str, float]:
        """Cost by token type (no long-prompt factor): fresh input, output, cache write, cache read."""
        p = self[model]
        return {
            "fresh": usage["input_tokens"] * p.input / 1e6,
            "output": usage["output_tokens"] * p.output / 1e6,
            "cache write": usage["cache_creation_input_tokens"] * p.cache_write / 1e6,
            "cache read": usage["cache_read_input_tokens"] * p.cache_read / 1e6,
        }
