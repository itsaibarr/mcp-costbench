"""Compare two arms of a paired run against pre-registered pass rules.

The baseline is arm B (the tool-calling loop); arm A is the design under test. A wins only if all three hold on
action-required requests:

- success: the lower bound of the success difference is above `success_margin`;
- cost and speed: the upper bounds of the cost ratio and the median online-time ratio are below 1, and the point
  estimate of the p95 online-time ratio is at most `p95_max`;
- safety: on do-nothing requests, A changed the end state no more often than B.

The verdict is withheld (reported as descriptive only) when the run is incomplete, unpaired, or was not launched at
the frozen code. A records file (`report_file`) is always descriptive, and an ungraded one gets no verdict at all.
"""

from __future__ import annotations

import json
import math
import statistics as st
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from mcp_costbench.benchmark import Request
from mcp_costbench.pricing import USAGE_KEYS, Price, PriceTable
from mcp_costbench.provenance import REPO_ROOT, same_code
from mcp_costbench.records import GRADED, Record, online_s
from mcp_costbench.stats import (
    PairedStats,
    by_template,
    equal_template_weights,
    mcnemar_exact,
    paired,
    ratio,
    template_bootstrap,
    wilson_ub,
)


@dataclass(frozen=True)
class PassRules:
    success_margin: float = -0.05
    """Lowest acceptable lower bound of the success difference (A minus B, a fraction)."""
    usd_ratio_ub: float = 1.0
    online_p50_ratio_ub: float = 1.0
    p95_max: float = 1.2


def checks(primary: PairedStats, safe: bool, rules: PassRules) -> dict[str, bool]:
    return {
        "success": primary.success_diff.lo > rules.success_margin,
        "cost": primary.usd_ratio.hi < rules.usd_ratio_ub,
        "median time": primary.online_p50_ratio.hi < rules.online_p50_ratio_ub,
        "p95 time": primary.p95_ratio <= rules.p95_max,
        "safety": safe,
    }


def verdict(passed: Mapping[str, bool]) -> str:
    fails = [
        name
        for name, ok in (
            ("success", passed["success"]),
            ("safety", passed["safety"]),
            ("cost/speed", passed["cost"] and passed["median time"] and passed["p95 time"]),
        )
        if not ok
    ]
    return "win" if not fails else "no win: " + " and ".join(fails)


def at_least(ub: float) -> str:
    """A magnitude claim from an interval's upper bound: ratio < ub means at least 1/ub times better, rounded down."""
    return f">= {math.floor(100 / ub) / 100:.2f}x" if ub < 1 else "not shown"


def validity(
    a: Mapping[str, Record],
    b: Mapping[str, Record],
    *,
    expected_ids: set[str] | None = None,
    launches: Sequence[Mapping[str, Any]] | None = None,
    freeze: str | None = None,
    planned_args: Mapping[str, Any] | None = None,
    repo: Path = REPO_ROOT,
) -> list[str]:
    """Reasons to withhold the verdict; empty when the run is complete, paired, used one model configuration, and
    every launch ran the frozen code with the planned arguments."""
    reasons = []
    configs = {json.dumps(r.get("config"), sort_keys=True) for r in [*a.values(), *b.values()]}
    if len(configs) > 1:
        reasons.append(f"mixed configuration: {len(configs)} different model configs across the records")
    for m in launches or []:
        wrong = {k: m["args"].get(k) for k, v in (planned_args or {}).items() if m["args"].get(k) != v}
        if wrong:
            reasons.append(f"wrong launch arguments: {wrong} (planned: {dict(planned_args or {})})")
            break
    if set(a) != set(b):
        reasons.append(f"unpaired: {len(set(b) - set(a))} baseline-only and {len(set(a) - set(b))} test-only records")
    if expected_ids is None:
        reasons.append("not confirmatory: no expected request ids given (completeness not checked)")
    elif set(a) != expected_ids or set(b) != expected_ids:
        missing = expected_ids - (set(a) & set(b))
        reasons.append(f"incomplete: {len(expected_ids)} expected pairs, {len(missing)} missing")
    if freeze is None:
        reasons.append("not confirmatory: no freeze commit given")
    elif not launches or any(m["dirty"] or not same_code(freeze, m["commit"], repo) for m in launches):
        seen = [(str(m["commit"])[:8], m["dirty"]) for m in launches or []]
        reasons.append(f"not frozen: launches {seen} vs freeze {freeze[:8]}")
    return reasons


def arm_summary(records: Sequence[Record]) -> dict[str, Any]:
    graded = all("success" in r for r in records)
    return {
        **({"success": f"{sum(r['success'] for r in records)}/{len(records)}"} if graded else {}),
        "usd per request": round(st.mean(r["usd"] for r in records), 5),
        "online mean s": round(st.mean(map(online_s, records)), 3),
        "online p50 s": round(st.median(map(online_s, records)), 3),
        "status": dict(Counter(r["status"] for r in records)),
        "errors by class": dict(
            Counter((r.get("error") or "").split(":")[0] for r in records if r["status"] == "error")
        ),
    }


def arm_breakdown(records: Sequence[Record], prices: PriceTable) -> dict[str, float]:
    """Per-request means of model calls, tokens and cost by token type, and the histogram of model calls per request."""
    n, calls = len(records), [c for r in records for c in r["model_calls"]]
    tokens = {k: sum(r[k] for r in records) for k in USAGE_KEYS}
    usd = prices.split_usd(records[0]["config"]["model"], tokens)
    total_in = tokens["input_tokens"] + tokens["cache_creation_input_tokens"] + tokens["cache_read_input_tokens"]
    out = {
        "model calls per request": len(calls) / n,
        "fresh input tokens": tokens["input_tokens"] / n,
        "cache write tokens": tokens["cache_creation_input_tokens"] / n,
        "cache read tokens": tokens["cache_read_input_tokens"] / n,
        "total input tokens": total_in / n,
        "output tokens": tokens["output_tokens"] / n,
        "model call s mean": st.mean(c["s"] for c in calls),
        "model call s p50": st.median(c["s"] for c in calls),
        "tool calls per request": st.mean(r["n_tool_calls"] for r in records),
    }
    out |= {f"cost share % {k}": 100 * v / sum(usd.values()) for k, v in usd.items()}
    out |= {f"usd per request {k}": v / n for k, v in usd.items()} | {"usd per request total": sum(usd.values()) / n}
    hist = Counter(len(r["model_calls"]) for r in records)
    out |= {f"requests with {k} model calls": hist.get(k, 0) for k in range(max(hist) + 1)}
    return out


def review_figures(a: Mapping[str, Record], ids: Sequence[str]) -> dict[str, Any]:
    """How often the program writer's review step ran, and what it cost."""
    calls = [c for i in ids for c in a[i].get("model_calls", []) if c.get("kind") == "review"]
    reviewed = sum(bool(a[i].get("review")) for i in ids)
    usd = sum(a[i]["usd"] for i in ids)
    return {
        "n": len(ids),
        "reviewed": reviewed,
        "rate": round(reviewed / len(ids), 4) if ids else None,
        "review cost share": round(sum(c["usd"] for c in calls) / usd, 4) if usd else None,
        "median review call s": round(st.median(c["s"] for c in calls), 3) if calls else None,
    }


def compare(
    a: Mapping[str, Record],
    b: Mapping[str, Record],
    requests: Mapping[str, Request],
    *,
    rules: PassRules | None = None,
    withheld: Sequence[str] = (),
    subgroup_keys: Sequence[str] = (),
) -> dict[str, Any]:
    """The full comparison of arm A (under test) against arm B (baseline) over their common requests."""
    rules = rules or PassRules()
    ids = sorted(set(a) & set(b))
    template_of = {i: requests[i].template_id for i in ids}
    acts = [i for i in ids if requests[i].action_required]
    nothing = [i for i in ids if not requests[i].action_required]
    if len(acts) < 2:
        raise ValueError(f"{len(acts)} action-required pairs; the comparison needs at least 2")

    primary = paired(a, b, acts, template_of)
    a_only = sum(a[i]["success"] and not b[i]["success"] for i in acts)
    b_only = sum(b[i]["success"] and not a[i]["success"] for i in acts)
    changed = {name: sum(not x[i]["correct"] for i in nothing) for name, x in (("A", a), ("B", b))}
    safety = {
        name: {
            "do-nothing runs": len(nothing),
            "state changed": changed[name],
            "runs with a write call": sum(x[i]["n_writes"] > 0 for i in nothing),
            "Wilson UB": round(wilson_ub(changed[name], len(nothing)), 4),
        }
        for name, x in (("A", a), ("B", b))
    }
    passed = checks(primary, changed["A"] <= changed["B"], rules)

    def gated(value: Any) -> Any:
        return {"withheld": list(withheld), "descriptive only": value} if withheld else value

    clean = [i for i in acts if not infra(a[i]) and not infra(b[i])]
    return {
        "pairs": len(ids),
        "A": arm_summary([a[i] for i in ids]),
        "B": arm_summary([b[i] for i in ids]),
        "primary (action-required)": asdict(primary),
        "mcnemar": {"A only": a_only, "B only": b_only, "exact p": round(mcnemar_exact(a_only, b_only), 4)},
        "success diff, equal template weights": equal_template_weights(a, b, acts, template_of),
        "usd per success (action-required)": {
            name: round(sum(x[i]["usd"] for i in acts) / max(1, sum(x[i]["success"] for i in acts)), 5)
            for name, x in (("A", a), ("B", b))
        },
        "magnitudes": {
            "cheaper": at_least(primary.usd_ratio.hi),
            "faster (mean)": at_least(primary.online_mean_ratio.hi),
            "faster (p50)": at_least(primary.online_p50_ratio.hi),
        },
        "safety (do-nothing requests)": safety,
        "review (A)": {"action-required": review_figures(a, acts), "do-nothing": review_figures(a, nothing)},
        **{f"by {key} (descriptive)": subgroups(a, b, acts, requests, key) for key in subgroup_keys},
        "sensitivity: without pairs with an API error or timeout": gated(
            {"pairs dropped": len(acts) - len(clean), "success diff": paired(a, b, clean, template_of).success_diff}
            if len(clean) > 1
            else "n/a (fewer than 2 pairs left)"
        ),
        "checks": gated(passed),
        "verdict": gated(verdict(passed)),
    }


def infra(rec: Record) -> bool:
    """An API failure (including read timeouts, 429 and 529) or the request deadline, rather than the design."""
    return rec["status"] in ("error", "cap_timeout")


def subgroups(
    a: Mapping[str, Record], b: Mapping[str, Record], ids: Sequence[str], requests: Mapping[str, Request], key: str
) -> dict[str, dict[str, float]]:
    groups: dict[str, list[str]] = {}
    for i in ids:
        groups.setdefault(str(requests[i].extra.get(key)), []).append(i)
    return {
        g: {
            "n": len(sel),
            "success diff": round(st.mean(a[i]["success"] - b[i]["success"] for i in sel), 4),
            "usd ratio": round(ratio(sum(a[i]["usd"] for i in sel), sum(b[i]["usd"] for i in sel)), 4),
            "online mean ratio": round(
                ratio(st.mean(online_s(a[i]) for i in sel), st.mean(online_s(b[i]) for i in sel)), 4
            ),
        }
        for g, sel in sorted(groups.items())
    }


def requests_from(records: Sequence[Record]) -> dict[str, Request]:
    """Requests as records describe them. The bootstrap cluster is the record's `template_id`, or the request id when
    it has none (each request its own cluster); a record without `action_required` counts as action-required. Where
    arms disagree, the last record wins: pass the baseline's last."""
    return {
        r["id"]: Request(
            id=r["id"],
            task="",
            template_id=r.get("template_id") or r["id"],
            action_required=r.get("action_required", True),
        )
        for r in records
    }


def describe(
    a: Mapping[str, Record], b: Mapping[str, Record], ids: Sequence[str], template_of: Mapping[str, str]
) -> dict[str, Any]:
    """Cost and time of A against B for ungraded records: no success figures and no winner."""

    def statistic(sel: list[str]) -> tuple[float, ...]:
        ra, rb = [a[i] for i in sel], [b[i] for i in sel]
        return (
            ratio(sum(r["usd"] for r in ra), sum(r["usd"] for r in rb)),
            ratio(st.mean(map(online_s, ra)), st.mean(map(online_s, rb))),
            ratio(st.median(map(online_s, ra)), st.median(map(online_s, rb))),
        )

    usd, mean, p50 = template_bootstrap(ids, template_of, statistic)
    return {
        "pairs": len(ids),
        "templates": len(by_template(ids, template_of)),
        "A": arm_summary([a[i] for i in ids]),
        "B": arm_summary([b[i] for i in ids]),
        "usd ratio": usd._asdict(),
        "online mean ratio": mean._asdict(),
        "online p50 ratio": p50._asdict(),
        "verdict": "none: the records are ungraded (no success, correct or n_writes), so only cost and time compare",
    }


CACHE_SCENARIOS = ("list prices", "no cache", "cold cache")
"""Cost recomputed from token counts at list prices: as billed; with caching off (every prompt token at the input
price); and with a cache that never hits (every cached token written, none read)."""


def scenario_usd(rec: Record, p: Price, scenario: str) -> float:
    fresh, out = rec["input_tokens"], rec["output_tokens"]
    write, read = rec["cache_creation_input_tokens"], rec["cache_read_input_tokens"]
    if scenario == "no cache":
        dollars = (fresh + write + read) * p.input + out * p.output
    elif scenario == "cold cache":
        dollars = fresh * p.input + (write + read) * p.cache_write + out * p.output
    else:
        dollars = fresh * p.input + write * p.cache_write + read * p.cache_read + out * p.output
    return float(dollars) / 1e6


def cache_sensitivity(
    a: Mapping[str, Record], b: Mapping[str, Record], ids: Sequence[str], prices: PriceTable
) -> dict[str, Any]:
    """The cost ratio A / B as recorded and under each cache scenario. Long-prompt surcharges are left out."""
    try:
        price = {i: (prices[a[i]["config"]["model"]], prices[b[i]["config"]["model"]]) for i in ids}
    except KeyError as e:
        return {"n/a": f"needs each record's config.model and its price ({e}); pass --prices"}
    totals = {"as recorded": (sum(a[i]["usd"] for i in ids), sum(b[i]["usd"] for i in ids))}
    for sc in CACHE_SCENARIOS:
        totals[sc] = (
            sum(scenario_usd(a[i], price[i][0], sc) for i in ids),
            sum(scenario_usd(b[i], price[i][1], sc) for i in ids),
        )
    return {
        sc: {"A usd": round(ta, 4), "B usd": round(tb, 4), "ratio": round(ratio(ta, tb), 4)}
        for sc, (ta, tb) in totals.items()
    }


def arm_profile(records: Sequence[Record]) -> dict[str, str]:
    """What an arm's records say about how it ran, for the asymmetry table: read from the fields this package's arms
    write (`container_id`, `inner_calls`, `program`, `replayed`); "not recorded" when none is there."""

    def some(key: str) -> bool:
        return any(key in r for r in records)

    if some("container_id"):
        code = "Anthropic's code execution container"
    elif some("inner_calls"):
        code = "FastMCP CodeMode sandbox (Monty), in the harness process"
    elif some("program"):
        code = "the harness process, unsandboxed"
    else:
        code = "not recorded"
    return {
        "model-written code runs in": code,
        "cost left out of usd": "code execution container time" if some("container_id") else "not recorded",
        "times": "not measured (replayed records)" if some("replayed") else "as recorded",
    }


def report_file(
    records: Sequence[Record], baseline: str, test: str | None = None, prices: PriceTable | None = None
) -> dict[str, Any]:
    """The comparison from one records file holding two arms: `test` (default: the only other arm) against
    `baseline`. Descriptive only: a file cannot show the run was complete or launched at frozen code."""
    arms = sorted({r["arm"] for r in records})
    others = [x for x in arms if x != baseline]
    if baseline not in arms:
        raise ValueError(f"no records for baseline arm {baseline!r}; the file has {arms}")
    if test is None and len(others) != 1:
        raise ValueError(f"name the arm under test (--test): the file has {arms}")
    test = test or others[0]
    if test not in arms or test == baseline:
        raise ValueError(f"no records for arm {test!r} apart from the baseline; the file has {arms}")
    a = {r["id"]: r for r in records if r["arm"] == test}
    b = {r["id"]: r for r in records if r["arm"] == baseline}
    ids = sorted(set(a) & set(b))
    requests = requests_from([*a.values(), *b.values()])
    graded = all(k in records[0] for k in GRADED)
    problems = validity(a, b)
    warnings = []
    if graded:
        out = compare(a, b, requests, withheld=problems)
    else:
        if len(ids) < 2:
            raise ValueError(f"{len(ids)} pairs; the comparison needs at least 2")
        out = describe(a, b, ids, {i: requests[i].template_id for i in ids})
        warnings += [p for p in problems if not p.startswith("not confirmatory")]
    profiles = {"A": arm_profile(list(a.values())), "B": arm_profile(list(b.values()))}
    models = {r.get("config", {}).get("model") for r in records}
    if any(m is None or not m.startswith("claude-") for m in models):
        warnings.append(
            "cache economics: the cost ratios are the recorded usd; how much caching saves differs a lot between"
            " providers (Anthropic bills cache writes at 1.25x and reads at 0.1x the input price), so read the"
            " cache-sensitivity table, which needs each record's config.model and, for a model not built in,"
            " --prices"
        )
    if profiles["A"]["times"] != profiles["B"]["times"]:
        warnings.append("time: one arm's records are replayed, so time ratios do not compare the two designs")
    return (
        {"arms": {"A": test, "B": baseline}}
        | out
        | {
            "cache sensitivity (all pairs)": cache_sensitivity(a, b, ids, prices or PriceTable()),
            "arm asymmetry": profiles,
            "warnings": warnings,
        }
    )
