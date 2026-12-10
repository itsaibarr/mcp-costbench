"""Paired statistics for two arms run on the same requests.

Requests made from one template are correlated, so intervals come from a bootstrap that resamples templates, not
requests. Interval bounds are the 2.5th and 97.5th percentiles of the replicates.
"""

from __future__ import annotations

import math
import random
import statistics as st
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import NamedTuple

from mcp_costbench.records import Record, online_s

N_BOOT = 10_000


class Interval(NamedTuple):
    point: float
    lo: float
    hi: float


@dataclass(frozen=True)
class PairedStats:
    """Arm A against arm B on the same requests. Ratios are A / B: below 1 means A is cheaper or faster."""

    n: int
    templates: int
    success_diff: Interval
    """Mean success of A minus mean success of B (a fraction, not percentage points)."""
    usd_ratio: Interval
    """Total cost of A over total cost of B."""
    online_mean_ratio: Interval
    online_p50_ratio: Interval
    p95_ratio: float
    """Point estimate only: a bootstrap of a tail percentile over few templates is unstable."""


def by_template(ids: Sequence[str], template_of: Mapping[str, str]) -> dict[str, list[str]]:
    """Request ids grouped by template, templates in order of first appearance (this order fixes the bootstrap)."""
    groups: dict[str, list[str]] = {}
    for i in ids:
        groups.setdefault(template_of[i], []).append(i)
    return groups


def template_bootstrap(
    ids: Sequence[str],
    template_of: Mapping[str, str],
    statistic: Callable[[list[str]], tuple[float, ...]],
    *,
    n_boot: int = N_BOOT,
    seed: int = 0,
) -> list[Interval]:
    """One interval per component of `statistic`, resampling whole templates with replacement."""
    groups = by_template(ids, template_of)
    templates, rng = list(groups), random.Random(seed)
    point = statistic(list(ids))
    boots = [
        statistic([i for t in (rng.choice(templates) for _ in templates) for i in groups[t]]) for _ in range(n_boot)
    ]
    out = []
    for k, p in enumerate(point):
        values = sorted(v for b in boots if math.isfinite(v := b[k]))  # a replicate can divide by zero
        n = len(values)
        lo, hi = (values[int(0.025 * n)], values[int(0.975 * n) - 1]) if n else (math.nan, math.nan)
        out.append(Interval(round(p, 4), round(lo, 4), round(hi, 4)))
    return out


def ratio(a: float, b: float) -> float:
    """a / b, or NaN when b is 0 (e.g. a baseline whose requests all failed before any model call)."""
    return a / b if b else math.nan


def paired(
    a: Mapping[str, Record],
    b: Mapping[str, Record],
    ids: Sequence[str],
    template_of: Mapping[str, str],
    *,
    n_boot: int = N_BOOT,
    seed: int = 0,
) -> PairedStats:
    """Success difference and cost and online-time ratios of A against B over `ids`, with template-bootstrap
    intervals. Online time is wall time minus server setup."""

    def statistic(sel: list[str]) -> tuple[float, ...]:
        ra, rb = [a[i] for i in sel], [b[i] for i in sel]
        return (
            st.mean(r["success"] for r in ra) - st.mean(r["success"] for r in rb),
            ratio(sum(r["usd"] for r in ra), sum(r["usd"] for r in rb)),
            ratio(st.mean(map(online_s, ra)), st.mean(map(online_s, rb))),
            ratio(st.median(map(online_s, ra)), st.median(map(online_s, rb))),
        )

    success, usd, mean, p50 = template_bootstrap(ids, template_of, statistic, n_boot=n_boot, seed=seed)
    oa, ob = sorted(online_s(a[i]) for i in ids), sorted(online_s(b[i]) for i in ids)
    p95 = ratio(oa[int(0.95 * (len(oa) - 1))], ob[int(0.95 * (len(ob) - 1))])
    return PairedStats(len(ids), len(by_template(ids, template_of)), success, usd, mean, p50, round(p95, 4))


def equal_template_weights(
    a: Mapping[str, Record],
    b: Mapping[str, Record],
    ids: Sequence[str],
    template_of: Mapping[str, str],
    *,
    n_boot: int = N_BOOT,
    seed: int = 2,
) -> Interval:
    """Success difference with every template weighted equally (the mean of per-template mean differences): a
    sensitivity check against templates with many requests dominating the pooled difference."""
    diffs = {t: [a[i]["success"] - b[i]["success"] for i in sel] for t, sel in by_template(ids, template_of).items()}

    def mean_over(templates: Sequence[str]) -> float:
        return float(st.mean(st.mean(diffs[t]) for t in templates))

    rng, templates = random.Random(seed), list(diffs)
    boots = sorted(mean_over([rng.choice(templates) for _ in templates]) for _ in range(n_boot))
    lo, hi = int(0.025 * n_boot), int(0.975 * n_boot) - 1
    return Interval(round(mean_over(templates), 4), round(boots[lo], 4), round(boots[hi], 4))


def mcnemar_exact(a_only: int, b_only: int) -> float:
    """Two-sided exact McNemar p-value on the discordant pairs: binomial(a_only + b_only, 0.5)."""
    n, k = a_only + b_only, min(a_only, b_only)
    if n == 0:
        return 1.0
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / (1 << n))


def wilson_ub(k: int, n: int, z: float = 1.96) -> float:
    """Upper bound of the Wilson score interval for k successes in n trials."""
    if n == 0:
        return 1.0
    p = k / n
    return (p + z * z / (2 * n) + z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / (1 + z * z / n)
