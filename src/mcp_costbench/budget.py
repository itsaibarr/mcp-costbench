"""A hard spending cap for live runs, checked before a run starts and before every request."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path


class BudgetExceeded(RuntimeError):
    pass


class Budget:
    """Spend is appended to a JSON-lines log, so the cap holds across separate launches that share the log. A request
    is logged when it finishes, so a launch killed mid-request leaves that one request's cost out."""

    def __init__(self, cap_usd: float, log: Path):
        self.cap_usd, self.log = cap_usd, log

    def spent(self) -> float:
        if not self.log.exists():
            return 0.0
        return sum(float(json.loads(x)["usd"]) for x in self.log.read_text().splitlines() if x.strip())

    def remaining(self) -> float:
        return self.cap_usd - self.spent()

    def check(self, estimate_usd: float) -> None:
        """Refuse to start a run whose estimate does not fit in what is left."""
        if estimate_usd > self.remaining():
            raise BudgetExceeded(
                f"estimated ${estimate_usd:.4f} exceeds the ${self.remaining():.4f} left of the ${self.cap_usd:.2f} cap"
            )

    def record(self, usd: float, **meta: object) -> None:
        self.log.parent.mkdir(parents=True, exist_ok=True)
        entry = {"t": dt.datetime.now().isoformat(timespec="seconds"), "usd": usd} | meta
        with self.log.open("a") as f:
            f.write(json.dumps(entry) + "\n")
