"""mcp-costbench: compare agent designs on the same MCP tools for cost, speed and success.

run     a paired run of the tool-calling loop against another design on WorkBench (spends API credit)
report  the pre-registered comparison of a finished run, or the comparison of two arms in a records file
repro   rebuild the paper's tables from the released records and diff them against the printed values
replay  rebuild a released program writer's records on fresh servers, at no model cost
"""

from __future__ import annotations

import argparse
import asyncio
import dataclasses
import json
import sys
from pathlib import Path

from mcp_costbench.arms.codemode import CodeModeArm
from mcp_costbench.arms.loop import LoopArm
from mcp_costbench.arms.program import ProgramArm
from mcp_costbench.arms.ptc import PtcArm
from mcp_costbench.arms.replay import ReplayArm, release_rows
from mcp_costbench.benchmarks.workbench import DEFAULT_SPLITS, TEST1_PROGRAM, WorkBench
from mcp_costbench.benchmarks.workbench.vendor import DEFAULT_ROOT
from mcp_costbench.budget import Budget
from mcp_costbench.config import PAPER_MODEL, TEST2_PROGRAM, ModelConfig, ProgramConfig
from mcp_costbench.llm import ModelClient, anthropic_client
from mcp_costbench.pricing import PriceTable
from mcp_costbench.provenance import REPO_ROOT, load_launches
from mcp_costbench.records import load_records, read_records, write_json
from mcp_costbench.report import compare, report_file, validity
from mcp_costbench.repro import compute, differences
from mcp_costbench.runner import Arm, PairedRun, run_request

LOOP = "B0"
"""The loop arm's label (its run folder is the label lowercased)."""
PROGRAMS = {
    "p2": "the paper's Test 1 program writer: fixed WorkBench rules, no shape memory, no review",
    "p4": "the paper's Test 2 program writer: generic rules, shapes, review",
    "ptc": "Anthropic programmatic tool calling (code runs in Anthropic's container)",
    "codemode": "FastMCP CodeMode, search and get_schema before execute (needs the codemode extra)",
    "codemode-inline": "FastMCP CodeMode, execute alone with every schema inline (needs the codemode extra)",
}
"""Designs paired with the loop arm; each one's label is its key uppercased, its run folder the key."""
LOCAL_EXEC = ("p2", "p4")
"""Designs that run model-written code in this process, without a sandbox."""


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="mcp-costbench", description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="paired run on WorkBench (spends API credit)")
    run.add_argument("--out", type=Path, required=True, help="run folder (records, call logs, resume state)")
    run.add_argument(
        "--program", choices=list(PROGRAMS), default="p4", help="; ".join(f"{k}: {v}" for k, v in PROGRAMS.items())
    )
    run.add_argument(
        "--unsafe-local",
        action="store_true",
        help="required for p2 and p4, which exec model-written code in this process with your permissions",
    )
    run.add_argument("--no-review", action="store_true", help="p2 and p4: no review look after a program with no write")
    run.add_argument("--stream", default="test", help="comma-separated splits, in the paper's stream order")
    run.add_argument("--pair-every", type=int, default=4)
    run.add_argument("--pair-offset", type=int, default=0, help="the paper: 0 for Test 1, 2 for Test 2")
    run.add_argument("--limit", type=int, help="only the first N requests of the stream (N / pair-every pairs)")
    run.add_argument("--model", default=PAPER_MODEL.model)
    run.add_argument("--prices", type=Path, help="JSON price table (USD per million tokens), for models not built in")
    run.add_argument("--budget-usd", type=float, required=True, help="hard cap on spend, across launches")
    run.add_argument(
        "--estimate-usd",
        type=float,
        help=f"estimated cost of one pair, for the pre-run budget check (default: Sonnet's ${PairedRun.estimate_usd})",
    )
    run.add_argument("--spend-log", type=Path, help="default: <out>/spend.jsonl")
    run.add_argument("--resume", action="store_true")

    rep = sub.add_parser("report", help="pre-registered comparison of a finished run, or of a records file")
    rep.add_argument("run", type=Path, help="a run folder, or a records file (.jsonl or .jsonl.gz) holding two arms")
    rep.add_argument("--baseline", default=LOOP, help="records file: the baseline arm (default: %(default)s)")
    rep.add_argument("--test", help="records file: the arm under test (default: the only other arm)")
    rep.add_argument("--program", choices=list(PROGRAMS), default="p4")
    rep.add_argument("--no-review", action="store_true", help="confirmatory: the run was launched with --no-review")
    rep.add_argument("--stream", help="confirmatory: the run's stream; checks every expected pair is present")
    rep.add_argument("--pair-every", type=int, default=4)
    rep.add_argument("--pair-offset", type=int, default=0)
    rep.add_argument("--freeze", help="confirmatory: the frozen commit; checks every launch ran that code")
    rep.add_argument("--model", default=PAPER_MODEL.model, help="confirmatory: the planned model")
    rep.add_argument("--prices", type=Path, help="confirmatory: the planned price table, if not the built-in one")

    rp = sub.add_parser("repro", help="rebuild the paper's tables from the released records")
    rp.add_argument("--records", type=Path, default=Path("paper/data"))
    rp.add_argument("--expected", type=Path, default=Path("paper/expected.json"))
    rp.add_argument("--dump", action="store_true", help="print every computed value as JSON instead")

    rpl = sub.add_parser("replay", help="rebuild a released program writer's records on fresh servers ($0)")
    rpl.add_argument("--out", type=Path, required=True, help="records go to <out>/<arm lowercased>/<request id>.json")
    rpl.add_argument("--records", type=Path, default=Path("paper/data/test2.jsonl.gz"), help="default: %(default)s")
    rpl.add_argument("--arm", default="P4", help="P2 (in test1) or P4 (in test2); default: %(default)s")
    rpl.add_argument("--limit", type=int, help="only the first N rows")

    for p in (run, rep, rpl):
        p.add_argument("--workbench", type=Path, default=DEFAULT_ROOT, help="WorkBench checkout (default: %(default)s)")
        p.add_argument("--splits", type=Path, default=DEFAULT_SPLITS, help="request sets (default: %(default)s)")

    args = parser.parse_args(argv)
    if args.command == "run" and args.no_review and args.program not in LOCAL_EXEC:
        parser.error("--no-review applies only to p2 and p4")
    if args.command == "run" and args.program in LOCAL_EXEC and not args.unsafe_local:
        parser.error(
            f"--program {args.program} runs model-written Python in this process, unsandboxed: anything the model"
            " writes can read or change your files. Add --unsafe-local to accept that, or use ptc or codemode."
        )
    commands = {"run": cmd_run, "report": cmd_report, "repro": cmd_repro, "replay": cmd_replay}
    sys.exit(commands[args.command](args))


def program_config(name: str, review: bool = True) -> ProgramConfig:
    program = TEST1_PROGRAM if name == "p2" else TEST2_PROGRAM
    return program if review else dataclasses.replace(program, review=False)


def paired_arm(
    args: argparse.Namespace, cfg: ModelConfig, llm: ModelClient, workbench: WorkBench, prices: PriceTable
) -> Arm:
    label = args.program.upper()
    if args.program == "ptc":
        return PtcArm(cfg, llm, workbench.system_prompt, prices=prices, label=label)
    if args.program.startswith("codemode"):
        inline = args.program == "codemode-inline"
        return CodeModeArm(cfg, llm, workbench.system_prompt, inline=inline, prices=prices, label=label)
    program = program_config(args.program, review=not args.no_review)
    return ProgramArm(
        cfg, llm, workbench.system_prompt, program=program, today=workbench.today, prices=prices, label=label
    )


def launch_value(v: object) -> object:
    """A path as recorded in the launch log: relative to the repository when inside it, so a run reported from
    another clone still matches its planned arguments."""
    if not isinstance(v, Path):
        return v
    p = v.resolve()
    return str(p.relative_to(REPO_ROOT)) if p.is_relative_to(REPO_ROOT) else str(p)


def cmd_run(args: argparse.Namespace) -> int:
    if args.model != PAPER_MODEL.model and args.estimate_usd is None:
        print(
            f"note: the pre-run budget check uses Sonnet's ${PairedRun.estimate_usd} per pair, not {args.model}'s;"
            " set --estimate-usd",
            file=sys.stderr,
        )
    workbench, llm = WorkBench(args.workbench, args.splits), anthropic_client()
    cfg = dataclasses.replace(PAPER_MODEL, model=args.model)
    prices = PriceTable.from_file(args.prices) if args.prices else PriceTable()
    loop = LoopArm(cfg, llm, workbench.system_prompt, prices=prices, label=LOOP)
    paired = PairedRun(
        workbench,
        (loop, paired_arm(args, cfg, llm, workbench, prices)),
        args.out,
        pair_every=args.pair_every,
        pair_offset=args.pair_offset,
        estimate_usd=PairedRun.estimate_usd if args.estimate_usd is None else args.estimate_usd,
        budget=Budget(args.budget_usd, args.spend_log or args.out / "spend.jsonl"),
    )
    stream = workbench.stream(args.stream)[: args.limit]
    launch = {k: launch_value(v) for k, v in vars(args).items()}
    asyncio.run(paired.run(stream, resume=args.resume, args=launch))
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    if args.run.is_file() or args.run.suffix in (".jsonl", ".gz"):
        try:
            prices = PriceTable.from_file(args.prices) if args.prices else PriceTable()
            print(json.dumps(report_file(read_records(args.run), args.baseline, args.test, prices), indent=1))
        except (ValueError, OSError) as e:
            print(f"cannot report: {e}", file=sys.stderr)
            return 2
        return 0
    workbench = WorkBench(args.workbench, args.splits)
    loop, program = load_records(args.run / LOOP.lower()), load_records(args.run / args.program)
    expected, planned = None, None
    if args.stream:  # confirmatory: the planned sample and launch arguments
        stream = workbench.stream(args.stream)
        expected = {r.id for k, r in enumerate(stream, 1) if k % args.pair_every == args.pair_offset}
        planned = {
            k: getattr(args, k) for k in ("stream", "pair_every", "pair_offset", "program", "no_review", "model")
        }
        paths = {k: getattr(args, k) for k in ("workbench", "splits", "prices")}
        planned |= {k: launch_value(v) for k, v in paths.items()} | {"limit": None}
    requests = {r.id: r for f in workbench.splits_dir.glob("*.jsonl") for r in workbench.requests(f.stem)}
    launches = load_launches(args.run)
    withheld = validity(
        program, loop, expected_ids=expected, launches=launches, freeze=args.freeze, planned_args=planned
    )
    try:
        print(
            json.dumps(compare(program, loop, requests, withheld=withheld, subgroup_keys=("holdout", "cls")), indent=1)
        )
    except ValueError as e:
        print(f"cannot report: {e}", file=sys.stderr)
        return 2
    return 0


def cmd_repro(args: argparse.Namespace) -> int:
    got = compute(args.records)
    if args.dump:
        print(json.dumps(got, indent=1))
        return 0
    diffs = differences(got, json.loads(args.expected.read_text()))
    print("\n".join([*diffs, f"{len(diffs)} differences"]))
    return 1 if diffs else 0


def cmd_replay(args: argparse.Namespace) -> int:
    rows = release_rows(args.records, args.arm)
    rows = dict(list(rows.items())[: args.limit])
    workbench = WorkBench(args.workbench, args.splits)
    requests = {r.id: r for f in workbench.splits_dir.glob("*.jsonl") for r in workbench.requests(f.stem)}
    missing = sorted(set(rows) - set(requests))
    try:
        if not rows:
            raise ValueError(f"no {args.arm} rows in {args.records}")
        if missing:
            raise ValueError(f"{len(missing)} requests are not in {workbench.splits_dir}, e.g. {missing[0]}")
        arm = ReplayArm(rows, label=args.arm)
    except ValueError as e:
        print(f"cannot replay: {e}", file=sys.stderr)
        return 2
    folder = args.out / args.arm.lower()
    changed = 0
    for i, row in rows.items():
        rec = asyncio.run(run_request(requests[i], arm, workbench, folder))
        write_json(folder / f"{i}.json", rec)
        # a server that failed to start leaves no replay_mismatches; its status then differs from the release
        changed += (
            rec["status"] != row["status"] or rec["success"] != row["success"] or rec.get("replay_mismatches", 0) > 0
        )
    print(f"{len(rows)} records in {folder}; {changed} differ from the release (status, grade or a call's error flag)")
    return 1 if changed else 0
