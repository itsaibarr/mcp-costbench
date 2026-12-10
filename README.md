# mcp-costbench

Measure what an LLM agent costs, how long it takes and how often it succeeds over the same MCP tools, comparing the
standard **tool-calling loop** with designs where the model writes code that calls the tools: the paper's **program
writer** (one Python program per request), Anthropic's **programmatic tool calling** and FastMCP's **CodeMode**. Runs
are paired (both designs on the same requests), intervals come from a template bootstrap, and a run is judged against
pass rules fixed before it starts.

This is the code behind the paper *One program instead of a loop: a pre-registered comparison of code-writing and
tool-calling LLM agents over MCP* ([`paper/pdf/paper.pdf`](https://github.com/itsaibarr/mcp-costbench/blob/main/paper/pdf/paper.pdf)).

Archived with the paper and the as-run code at [doi:10.5281/zenodo.25030803](https://doi.org/10.5281/zenodo.25030803).
The per-request records are also a Hugging Face dataset:
[itsaibarr/mcp-costbench](https://huggingface.co/datasets/itsaibarr/mcp-costbench).

## Result in one paragraph

Claude Sonnet 5.5 either ran the tool-calling loop or wrote one Python program over the same MCP tools (WorkBench,
27 tools). In two tests of 581 paired requests each, the program writer cost about a fifth of the loop (cost ratio
0.1912 [0.1479, 0.2347] and 0.2035 [0.1604, 0.2522]) and took about a third of the time, with success 1.4 and 0.2
points lower (95% intervals [−5.07, +1.69] and [−2.17, +1.67]). Neither test passed all of its pre-registered rules:
Test 1 failed the success rule's bound, and Test 2 failed the do-nothing safety count, 5 against 4 of 90 requests.

## Install

The library (arms, runner, budget, stats, report) installs from PyPI: `pip install mcp-costbench` (Python 3.12).
Running WorkBench and reproducing the paper read WorkBench and the request sets from the checkout, so use a clone with
[uv](https://docs.astral.sh/uv/):

```sh
git clone https://github.com/itsaibarr/mcp-costbench && cd mcp-costbench
uv sync
```

The CodeMode designs need the Monty sandbox: `pip install "mcp-costbench[codemode]"` (`uv sync` installs it).

## Reproduce the paper's tables

No API key, no cost, about 40 seconds:

```sh
uv run mcp-costbench repro      # rebuilds 191 printed values from paper/data/ and prints "0 differences"
```

`replay` goes one step further: it runs every tool call of a released program-writer record again on a fresh WorkBench
server and grades the end state, so the paper's program writer is available as live-graded records at no model cost.
Model calls (tokens and cost) are copied from the release. Times are not replayed: a replayed record's `wall_s` has no
model latency, so compare success and cost with it, not time (the original times are kept as `recorded_wall_s`).
`report` compares the two arms of one run and does not take replayed records.

```sh
uv run mcp-costbench replay --out runs/replay --records paper/data/test2.jsonl.gz --arm P4   # about 15 minutes
```

## Run a comparison

A live run calls the Anthropic API and costs money. `--budget-usd` is a hard cap, checked before the run and before
every request, and kept in a spend log so it holds across resumed launches. A run can pass it by at most one request's
cost; with a model other than Sonnet 5.5, set `--estimate-usd` (the pre-run estimate is Sonnet's). The CLI runs
WorkBench; for another benchmark use the Python API below.

```sh
export ANTHROPIC_API_KEY=...
uv run mcp-costbench run --out runs/demo --program ptc --limit 40 --budget-usd 2
uv run mcp-costbench run --out runs/demo --program ptc --limit 40 --budget-usd 2 --resume   # after a stop
uv run mcp-costbench report runs/demo --program ptc
```

`--program` picks the design paired with the loop:

| `--program` | Design | Where the model's code runs |
|---|---|---|
| `p4` | The paper's Test 2 program writer (`--no-review` turns off its review look) | This process, unsandboxed: needs `--unsafe-local` |
| `p2` | The paper's Test 1 program writer | This process, unsandboxed: needs `--unsafe-local` |
| `ptc` | Anthropic programmatic tool calling | Anthropic's code execution container |
| `codemode` | FastMCP CodeMode: `search` and `get_schema`, then `execute` | Monty sandbox, in this process |
| `codemode-inline` | FastMCP CodeMode: `execute` alone, every tool schema in its description | Monty sandbox, in this process |

Only `p2` and `p4` were run for the paper. `ptc`, `codemode` and `codemode-inline` are tested against scripted model
replies and a real WorkBench server, not yet against the live API. For `ptc`, `usd` counts tokens only: container time
is billed separately ($0.05 per container-hour after the organization's free hours), and each record keeps its
`container_id` and `code_execution_requests` so it can be priced afterwards.

`report` prints the comparison as JSON: per-arm summaries, paired intervals for success, cost and online time, McNemar's
test, the safety count on do-nothing requests and the verdict. Pass `--stream` and `--freeze <commit>` for a
confirmatory report (launch it from a git clone, which records the commit): the verdict is then withheld unless every
expected pair is present and every launch ran the frozen code.

## Report on records you already have

`report` also reads a records file: JSON lines (`.jsonl` or `.jsonl.gz`), one record per request and arm, from any
harness or provider. No WorkBench, no API key:

```sh
uvx mcp-costbench report records.jsonl --baseline B0   # the arm under test defaults to the only other arm
```

Each record needs `id`, `arm`, `status`, `usd`, `wall_s` and the four token counts in Anthropic's sense:
`input_tokens` (prompt tokens not read from or written to the cache), `cache_creation_input_tokens`,
`cache_read_input_tokens` and `output_tokens`. (Some providers report a prompt total that includes cached tokens;
subtract them first, or the cache table counts them twice.) A record that lacks a field, has the wrong type, or repeats
a request and arm already in the file is refused with its line number.

Optional fields: `template_id` (the bootstrap cluster; without it each request is its own cluster), `action_required`
(default true), `setup_s`, `config.model` (for the cache table), `model_calls`, and the grading fields `success`,
`correct` and `n_writes`. Records without grading fields get cost and time ratios and no verdict. A file's verdict is
always descriptive: a file cannot show the run was complete or ran frozen code.

Besides the comparison, the output has a cache-sensitivity table (the cost ratio as recorded, at list prices, with
caching off, and with a cache that never hits), an arm-asymmetry table (where each arm's code ran, cost left out of
`usd`, whether times were measured; "not recorded" when the records do not say), and warnings, for example when the
model is not Anthropic's. The released records are files of this kind; the report on Test 2 gives the paper's numbers:

```sh
uvx mcp-costbench report paper/data/test2.jsonl.gz   # in a clone, or download it from the dataset
```

## Use it on your own tools

A benchmark is one class: a system prompt, a "today", a fresh MCP server per request that logs tool calls and writes
its end state, and a grader. If a tool can change state (no `readOnlyHint`), the benchmark must also declare
`fresh_state = True`, promising that every request starts from the same state; otherwise a paired run refuses to start. [`examples/todo_benchmark.py`](https://github.com/itsaibarr/mcp-costbench/blob/main/examples/todo_benchmark.py) is a complete one in about
100 lines; [`src/mcp_costbench/benchmarks/workbench/`](https://github.com/itsaibarr/mcp-costbench/tree/main/src/mcp_costbench/benchmarks/workbench/) is the paper's.

```python
from pathlib import Path

from mcp_costbench.arms.loop import LoopArm
from mcp_costbench.arms.program import ProgramArm
from mcp_costbench.budget import Budget
from mcp_costbench.config import PAPER_MODEL, ProgramConfig
from mcp_costbench.llm import anthropic_client
from mcp_costbench.runner import PairedRun

# inside an async function; `bench` is your Benchmark and `requests` its list of Request
llm, out = anthropic_client(), Path("runs/mine")
arms = (
    LoopArm(PAPER_MODEL, llm, bench.system_prompt, label="loop"),
    ProgramArm(PAPER_MODEL, llm, bench.system_prompt, today=bench.today, program=ProgramConfig(review=False)),
)
budget = Budget(cap_usd=2.0, log=out / "spend.jsonl")  # hard cap, kept across resumed launches
await PairedRun(bench, arms, out, budget, pair_every=1).run(requests)
```

Settings are plain dataclasses: `ModelConfig` (model, effort, thinking, turn and token caps, timeout) and
`ProgramConfig` (rules, compact tool docs, repairs, shape memory, review). `PassRules` holds the decision thresholds.

**Security.** The program writer runs model-written Python with `exec` in the harness process, with full builtins and no
sandbox: a program can import modules, open files and read environment variables, the API key included. That is why
the CLI refuses `--program p2` and `p4` without `--unsafe-local`. The deadline is
checked between program lines: a program that calls `input()`, runs one long C-level operation (`10**10**9`), or catches
every exception in an endless loop keeps its thread busy until the process ends; only a subprocess sandbox prevents
that. Its only intended effects are the MCP tool calls, but nothing enforces that. Run it only against test servers with
no real credentials, or behind a real sandbox.

## Layout

| Path | What |
|---|---|
| `src/mcp_costbench/` | The package: arms, runner, pricing, budget, stats, report, CLI |
| `src/mcp_costbench/benchmarks/workbench/` | WorkBench adapter: MCP server, sandbox, grading |
| `benchmarks/workbench/splits/` | The request sets (generated with WorkBench's own generator, seed 20261206) |
| `paper/` | Paper (Markdown and PDF, with its build), released records, schema, the values `repro` checks |
| `examples/workbench/` | The Monty check for CodeMode on WorkBench (`monty-check.md`) |
| `tests/` | Golden equivalence with the as-run code, runner, the added arms, stats, the example |
| `vendor/workbench/` | WorkBench, vendored unchanged (MIT, see its `LICENSE`) |

**As-run code.** The paper's runs used an earlier, experiment-shaped version of this harness. Its snapshot,
`agent-efficiency-as-run.zip`, is attached to the
[v1.0.0 release](https://github.com/itsaibarr/mcp-costbench/releases/tag/v1.0.0) with its own `SNAPSHOT.md`. The package gives the same model requests, records and tool-call logs on 11 scripted
scenarios (`tests/test_golden.py`), and the same stream order and pairing as the released runs. It also fixes edge
cases the paper's runs did not reach or handled by hand:

- a model call still running at the request deadline is awaited and priced (`after_deadline`), not dropped;
- a request that fails on a connection error is kept aside in `<arm>/outage/` and re-run on resume (the paper's
  operator moved these by hand);
- program arguments are sent and logged as JSON values (a `date` becomes an ISO string), and a tool call that times
  out is logged before the program fails, so a repair sees it;
- ratios with a zero baseline are NaN instead of an error; `--stream test,fdev` keeps FDEV;
- a program that calls `exit()` or raises any BaseException is a program error instead of ending the run, and one that
  catches the deadline exception still ends as a timeout;
- the budget is checked before every request (the as-run code checked once per pair), and a `--pair-offset` outside
  `[0, --pair-every)` is refused;
- the WorkBench server is stopped when its request ends, rather than when its client is garbage-collected (FastMCP's
  stdio default keeps it alive), so its end state is always written before grading.

## Development

```sh
uv run ruff check && uv run ruff format --check && uv run mypy && uv run pytest -q && uv run mcp-costbench repro
```

See [`CONTRIBUTING.md`](https://github.com/itsaibarr/mcp-costbench/blob/main/CONTRIBUTING.md).

## Licence and citation

MIT ([`LICENSE`](https://github.com/itsaibarr/mcp-costbench/blob/main/LICENSE)). WorkBench in `vendor/workbench/` keeps its own MIT licence and copyright notice.
To cite, see [`CITATION.cff`](https://github.com/itsaibarr/mcp-costbench/blob/main/CITATION.cff).
