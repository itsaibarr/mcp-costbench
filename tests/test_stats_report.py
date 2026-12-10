"""Statistics and pass rules. The full pipeline is checked against the paper by `mcp-costbench repro` (in CI)."""

from __future__ import annotations

import math

import pytest

from mcp_costbench.provenance import git, same_code
from mcp_costbench.report import PassRules, at_least, checks, validity, verdict
from mcp_costbench.stats import Interval, PairedStats, by_template, mcnemar_exact, paired, wilson_ub


def test_mcnemar_exact() -> None:
    assert mcnemar_exact(0, 0) == 1.0
    assert mcnemar_exact(5, 5) == 1.0
    assert mcnemar_exact(0, 6) == pytest.approx(2 / 64)
    assert mcnemar_exact(1, 9) == pytest.approx(2 * 11 / 1024)


def test_wilson_upper_bound() -> None:
    assert wilson_ub(0, 0) == 1.0
    assert wilson_ub(0, 100) == pytest.approx(0.0370, abs=1e-4)
    assert wilson_ub(5, 10) == pytest.approx(0.7634, abs=1e-4)


def test_templates_keep_order_of_first_appearance() -> None:
    groups = by_template(["a", "b", "c", "d"], {"a": "t2", "b": "t1", "c": "t2", "d": "t3"})
    assert list(groups.items()) == [("t2", ["a", "c"]), ("t1", ["b"]), ("t3", ["d"])]


def stats(success_lo: float, usd_hi: float, p50_hi: float, p95: float) -> PairedStats:
    return PairedStats(
        n=100,
        templates=10,
        success_diff=Interval(0.0, success_lo, 0.05),
        usd_ratio=Interval(0.5, 0.4, usd_hi),
        online_mean_ratio=Interval(0.5, 0.4, 0.6),
        online_p50_ratio=Interval(0.5, 0.4, p50_hi),
        p95_ratio=p95,
    )


@pytest.mark.parametrize(
    ("primary", "safe", "expected"),
    [
        (stats(-0.04, 0.9, 0.9, 1.2), True, "win"),
        (stats(-0.06, 0.9, 0.9, 1.2), True, "no win: success"),
        (stats(-0.04, 1.0, 0.9, 1.2), True, "no win: cost/speed"),
        (stats(-0.04, 0.9, 0.9, 1.21), True, "no win: cost/speed"),
        (stats(-0.06, 0.9, 1.1, 1.0), False, "no win: success and safety and cost/speed"),
    ],
)
def test_verdict(primary: PairedStats, safe: bool, expected: str) -> None:
    assert verdict(checks(primary, safe, PassRules())) == expected


def test_magnitude_is_rounded_down() -> None:
    assert at_least(0.3) == ">= 3.33x"
    assert at_least(0.5) == ">= 2.00x"
    assert at_least(1.0) == "not shown"


def test_a_baseline_that_cost_nothing_gives_nan_ratios_not_a_crash() -> None:
    a = {f"r{i}": {"success": True, "usd": 0.01, "wall_s": 2.0, "setup_s": 0.0} for i in range(4)}
    b = {f"r{i}": {"success": False, "usd": 0.0, "wall_s": 1.0, "setup_s": 0.0} for i in range(4)}
    out = paired(a, b, sorted(a), {i: i for i in a}, n_boot=50)
    assert math.isnan(out.usd_ratio.point)
    assert math.isnan(out.usd_ratio.lo)
    assert out.online_mean_ratio == Interval(2.0, 2.0, 2.0)


def test_verdict_is_withheld_for_mixed_configs_wrong_arguments_or_unfrozen_code() -> None:
    cfg = {"model": "m", "effort": "low"}
    rec = {"config": cfg}
    a, b = {"r1": rec, "r2": rec}, {"r1": rec, "r2": rec}
    planned = {"stream": "test", "limit": None}
    head = git("rev-parse", "HEAD").stdout.strip()
    ok = [{"commit": head, "dirty": False, "args": {"stream": "test", "limit": None}}]
    assert validity(a, b, expected_ids={"r1", "r2"}, launches=ok, freeze=head, planned_args=planned) == []

    mixed = {"r1": rec, "r2": {"config": cfg | {"effort": "high"}}}
    assert any("mixed configuration" in x for x in validity(a, mixed, expected_ids={"r1", "r2"}))
    resumed = [*ok, {"commit": head, "dirty": False, "args": {"stream": "test", "limit": 40}}]
    reasons = validity(a, b, expected_ids={"r1", "r2"}, launches=resumed, freeze=head, planned_args=planned)
    assert any("wrong launch arguments" in x for x in reasons)
    dirty = [{"commit": head, "dirty": True, "args": ok[0]["args"]}]
    assert any("not frozen" in x for x in validity(a, b, expected_ids={"r1", "r2"}, launches=dirty, freeze=head))
    assert not same_code(head, "")
