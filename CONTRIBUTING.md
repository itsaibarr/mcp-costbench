# Contributing

Issues and pull requests are welcome: new benchmarks, new arms, fixes, and reports of results that do not reproduce.

## Set up

```sh
uv sync
uv run ruff check && uv run ruff format --check && uv run mypy && uv run pytest -q && uv run mcp-costbench repro
```

All five must pass; CI runs the same commands. No test calls a model API.

## Rules that keep results comparable

- **The paper's numbers are fixed.** `mcp-costbench repro` must keep printing `0 differences`. A change that moves a
  printed value is a bug unless the paper is corrected with it.
- **The arms must keep matching the as-run code.** `tests/test_golden.py` replays scripted model replies and compares
  every API request, record and tool-call log with fixtures recorded from the code that produced the paper. If you
  change an arm's behaviour on purpose, make it a new setting with the old behaviour as the default, so the golden
  tests still pass. The fixtures come from Test 2's code; Test 1's one difference (`result_chars=400` in
  `TEST1_PROGRAM`) is a single constant, matched by construction rather than by a golden test.
- **Prompts are data.** `prompts.py` and the WorkBench rules are kept byte for byte as they ran; add new prompts
  instead of editing these.
- **Live runs need a budget.** Anything that calls the API goes through `Budget`. Do not add a path around it.

## Adding a benchmark

Write one class with the members of `mcp_costbench.benchmark.Benchmark` (see `examples/todo_benchmark.py`). Its
server must be fresh for every request (set `fresh_state = True` once it is; a paired run refuses a benchmark with
write tools that does not), log every tool call to the given path and write its end state; its grader must return at
least `correct`, `n_tool_calls` and `n_writes`. Add a test that runs both arms on it with
`ScriptedModel` from `tests/golden/fake.py`.

## Adding an arm

An arm has a `label`, a `cfg` (`ModelConfig`), `prices` and `async run(task, client, tools, rec, deadline)` that fills
the record (see `Arm` in `runner.py`). Test it with `ScriptedModel` from `tests/golden/fake.py`, on a small FastMCP
server and on WorkBench, as `tests/test_arms.py` does for the replay, programmatic tool calling and CodeMode arms. An
arm that runs model-written code outside a sandbox must be gated behind `--unsafe-local` in the CLI.

## Style

Typed (mypy strict), formatted with ruff, line length 120. Prefer the standard library; a new dependency needs a
reason in the pull request.
