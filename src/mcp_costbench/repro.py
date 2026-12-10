"""Rebuild the paper's computed numbers from the released records and diff them against the printed values.

Covered: Table 5 (headline results), Table 6 (calls, tokens, cost split), Table 7 and the do-nothing counts, Table 8b
(repaired programs), and the data under Figures 2 to 4 (Figure 2 plots Table 5's intervals). Not covered: Table 8
(causes were labelled by reading each failure) and Table 9 (development runs, not part of the release).
Expected values are the paper's printed text; a computed number matches when it rounds to the printed decimals.
"""

from __future__ import annotations

import gzip
import json
import statistics as st
from pathlib import Path
from typing import Any

from mcp_costbench.benchmark import Request
from mcp_costbench.benchmarks.workbench import to_request
from mcp_costbench.pricing import PriceTable
from mcp_costbench.records import Record, online_s
from mcp_costbench.report import arm_breakdown, compare

TESTS = {"test1": "P2", "test2": "P4"}
"""Release file stem and the program arm's label."""

BREAKDOWN_KEYS = {
    "model calls per request": "calls per task",
    "fresh input tokens": "fresh in",
    "cache write tokens": "cache write",
    "cache read tokens": "cache read",
    "total input tokens": "total in",
    "output tokens": "output",
    "model call s mean": "per-call s mean",
    "model call s p50": "per-call s p50",
    "tool calls per request": "tool calls per task",
}
"""Breakdown names as the expected file spells them (the paper's Table 6 rows)."""


def read_jsonl_gz(path: Path) -> list[dict[str, Any]]:
    with gzip.open(path, "rt") as f:
        return [json.loads(x) for x in f]


def breakdown(records: list[Record]) -> dict[str, float]:
    out = {}
    for k, v in arm_breakdown(records, PriceTable()).items():
        if k in BREAKDOWN_KEYS:
            out[BREAKDOWN_KEYS[k]] = v
        elif k.startswith("cost share % "):
            out["cost split % " + k.removeprefix("cost share % ")] = v
        elif k.startswith("usd per request "):
            out["fig3 $ " + k.removeprefix("usd per request ")] = v
        elif k.startswith("requests with "):
            out[f"fig4 calls={k.split()[2]}"] = v
    return out | {f"fig4 calls={k}": 0 for k in range(9) if f"fig4 calls={k}" not in out}


def compute(data: Path) -> dict[str, Any]:
    """Every value the paper prints from the release, keyed "<test> <name>"."""
    requests: dict[str, Request] = {r["id"]: to_request(r) for r in read_jsonl_gz(data / "splits.jsonl.gz")}
    out: dict[str, Any] = {}
    for test, label in TESTS.items():
        rows = read_jsonl_gz(data / f"{test}.jsonl.gz")
        loop = {r["id"]: r for r in rows if r["arm"] == "B0"}
        program = {r["id"]: r for r in rows if r["arm"] == label}
        rep = compare(program, loop, requests)
        primary, ids = rep["primary (action-required)"], sorted(loop)
        acts = [i for i in ids if requests[i].action_required]
        nothing = [i for i in ids if not requests[i].action_required]
        t: dict[str, Any] = {
            "pairs": len(ids),
            "action-required pairs": primary["n"],
            "templates": primary["templates"],
            "do-nothing pairs": len(nothing),
        }
        for name, x in (("loop", loop), ("program", program)):
            t |= {
                f"success ar {name}": f"{sum(x[i]['success'] for i in acts)}/{len(acts)}",
                f"success all {name}": sum(x[i]["success"] for i in ids),
                f"$ per success ar {name}": sum(x[i]["usd"] for i in acts) / sum(x[i]["success"] for i in acts),
                f"$ per request all {name}": st.mean(x[i]["usd"] for i in ids),
                f"online mean all {name}": st.mean(online_s(x[i]) for i in ids),
                f"do-nothing changed {name}": sum(not x[i]["correct"] for i in nothing),
            }
            t |= {f"table6 {name} {k}": v for k, v in breakdown([x[i] for i in ids]).items()}
        for name, key, scale in (
            ("success diff pp", "success_diff", 100),
            ("cost ratio", "usd_ratio", 1),
            ("mean time ratio", "online_mean_ratio", 1),
            ("median time ratio", "online_p50_ratio", 1),
        ):
            t |= {f"{name} {w}": v * scale for w, v in zip(("point", "lo", "hi"), primary[key], strict=True)}
        t["p95 time ratio"] = primary["p95_ratio"]
        mc = rep["mcnemar"]
        t |= {"discordant program only": mc["A only"], "discordant loop only": mc["B only"], "mcnemar p": mc["exact p"]}
        eq = rep["success diff, equal template weights"]
        t |= {f"equal weights pp {w}": 100 * v for w, v in zip(("point", "lo", "hi"), eq, strict=True)}
        for i in nothing:
            if not loop[i]["correct"] or not program[i]["correct"]:
                calls = program[i]["model_calls"]
                t[f"table7 {i}"] = [
                    "holdout" if requests[i].extra.get("holdout") else "seen",
                    "yes" if not loop[i]["correct"] else "no",
                    len(loop[i]["model_calls"]),
                    "yes" if not program[i]["correct"] else "no",
                    " + ".join(c["kind"] for c in calls) if label == "P4" else len(calls),
                ]
        for i in ids:
            if any(c.get("kind") == "repair" for c in program[i]["model_calls"]):
                t[f"table8b {i}"] = [
                    "yes" if requests[i].action_required else "no",
                    program[i]["program_error"],
                    "yes" if program[i]["correct"] else "no",
                ]
        out |= {f"{test} {k}": v for k, v in t.items()}
    return out


def differences(got: dict[str, Any], expected: dict[str, Any]) -> list[str]:
    """Each expected value is the paper's printed text; a number matches when the computed value rounds to it."""
    diffs = []
    for k, want in expected.items():
        if k not in got:
            diffs.append(f"{k}: missing (paper {want})")
            continue
        g = got[k]
        if isinstance(want, str) and isinstance(g, int | float) and not isinstance(g, bool):
            d = len(want.split(".")[1]) if "." in want else 0
            got_text = f"{g:.{d}f}"
            ok = got_text == f"{float(want):.{d}f}" or (got_text == f"{-0.0:.{d}f}" and want == f"{0.0:.{d}f}")
        else:
            ok = g == want
        if not ok:
            diffs.append(f"{k}: computed {g}, paper {want}")
    tables = {k.rsplit(" ", 1)[0] for k in expected if " table7 " in k or " table8b " in k}
    diffs += [f"{k}: row not in the paper" for k in got if k.rsplit(" ", 1)[0] in tables and k not in expected]
    return diffs
