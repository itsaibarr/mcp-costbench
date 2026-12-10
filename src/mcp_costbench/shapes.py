"""Shape memory: what tool results looked like earlier in a run, shown to the program writer.

It keeps only kinds (list, object, text), object keys and list lengths, never result text, so it carries no data
from one request into another. It starts empty for every run and learns from the program writer's own reads.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MAX_KEYS = 14


@dataclass
class ToolShape:
    kinds: set[str] = field(default_factory=set)
    keys: set[str] = field(default_factory=set)
    lens: list[int] = field(default_factory=list)
    dates: bool = True
    """Every object seen was keyed by YYYY-MM-DD dates (a time series)."""
    vals: set[str] = field(default_factory=set)
    """Value types of those date-keyed objects."""


class ShapeMemory:
    def __init__(self) -> None:
        self.tools: dict[str, ToolShape] = {}

    def see(self, name: str, value: Any) -> None:
        s = self.tools.setdefault(name, ToolShape())
        if isinstance(value, dict) and not value:  # an empty object says nothing about its keys
            s.kinds.add("dict")
            return
        kind = kind_of(value)
        s.kinds.add(kind)
        if kind == "list":
            s.lens.append(len(value))
            for x in value[:5]:
                if isinstance(x, dict):
                    s.keys |= set(x)
        elif kind == "dict":
            s.dates &= bool(value) and all(DATE.match(str(k)) for k in value)
            if s.dates:
                s.vals |= {type(x).__name__ for x in value.values()}
            else:
                s.keys |= set(value)

    def doc(self) -> str:
        """One line per tool, e.g. "- search_tasks returned a list of objects with keys ... (never more than 5 ...)"."""
        return "\n".join(f"- {name} returned " + " or ".join(describe(s)) for name, s in sorted(self.tools.items()))

    def save(self, path: Path) -> None:
        tmp = path.with_name(path.name + ".tmp")  # atomic: a kill mid-write must not break a resumed run
        data = {
            k: {
                "kinds": sorted(v.kinds),
                "keys": sorted(v.keys),
                "lens": v.lens,
                "dates": v.dates,
                "vals": sorted(v.vals),
            }
            for k, v in self.tools.items()
        }
        tmp.write_text(json.dumps(data))
        os.replace(tmp, path)

    def load(self, path: Path) -> None:
        if path.exists():
            self.tools = {
                k: ToolShape(set(v["kinds"]), set(v["keys"]), list(v["lens"]), v["dates"], set(v["vals"]))
                for k, v in json.loads(path.read_text()).items()
            }


def kind_of(value: Any) -> str:
    if isinstance(value, list):
        return "list"
    if isinstance(value, dict):
        return "dict"
    if isinstance(value, str):
        return "text"
    return type(value).__name__


def describe(s: ToolShape) -> list[str]:
    parts = []
    if "list" in s.kinds:
        keys = ", ".join(sorted(s.keys)[:MAX_KEYS])
        top = max(s.lens)
        capped = top >= 2 and s.lens.count(top) >= 3  # the same maximum length three times: a result cap
        parts.append(
            "a list"
            + (f" of objects with keys {keys}" if keys else "")
            + (f" (never more than {top} items: results may be cut off)" if capped else "")
        )
    if "dict" in s.kinds:
        if s.dates and s.vals:
            parts.append(f"an object mapping 'YYYY-MM-DD' dates to {'/'.join(sorted(s.vals))}")
        elif s.keys and not s.dates:
            parts.append(f"an object with keys {', '.join(sorted(s.keys)[:MAX_KEYS])}")
        else:
            parts.append("an object")
    if "text" in s.kinds:
        parts.append("a plain-text message (str)" + (", e.g. when nothing matches" if len(s.kinds) > 1 else ""))
    parts += sorted(k for k in s.kinds if k not in ("list", "dict", "text"))
    return parts
