# Release dataset: schema

Built from the raw run folders by `release/export.py` in the archived as-run snapshot. All files are gzipped JSON
Lines (one JSON object per line, keys sorted), except `meta.json`.

| File | Rows | What |
|---|---|---|
| `test1.jsonl.gz` | 1,162 | Test 1: 581 requests x 2 arms (`B0` loop, `P2` program writer), Claude Sonnet 5.5 |
| `test2.jsonl.gz` | 1,162 | Test 2: 581 requests x 2 arms (`B0` loop, `P4` program writer with shape memory and review) |
| `test2_outage.jsonl.gz` | 7 | Test 2 records that failed on an API connection error; they were moved aside and re-run (outage protocol). Not used in any table |
| `splits.jsonl.gz` | 1,162 | The request definitions for every id above (task text, template, expected actions) |
| `meta.json` | 1 | Per test: run folder, arms, and every launch of the run (git commit, clean tree flag, arguments, start time) |

Test 1 and Test 2 use different requests from the same held-out test stream (every 4th request, offsets 0 and 2).

Left out: the end-state database dump of each run (`<id>.state.json`, about 270 KB each). Grading already ran on it;
its result is in `correct`, `side_effects`, `live_state_consistent` and `success`.

## Record rows (`test1`, `test2`, `test2_outage`)

| Field | Type | Meaning |
|---|---|---|
| `id` | str | Request id, `<template_id>-<number>`. Pairs join on `id` |
| `template_id` | str | Task template. The bootstrap resamples templates, not requests |
| `split` | str | Always `test` |
| `arm` | str | `B0`, `P2` or `P4` |
| `seed` | int | Always 0 |
| `config` | obj | Model settings: `model`, `effort`, `thinking`, `parallel_tools`, `max_turns`, `max_tokens`, `timeout_s`, `tool_search`, `project` |
| `status` | str | `done`, `error` (API failure), `cap_turns` or `cap_max_tokens` |
| `error` | str | Only when `status` is `error`: the exception text |
| `model_calls` | list | One entry per model call (below) |
| `tool_calls` | list | Tools the model asked for: `name`, `is_error`; `s` (seconds, loop arm) or `args` (program arms) |
| `calls` | list | Server-side log of every tool call that ran (below). Grading uses this log |
| `programs` | list[str] | Program arms: every program written, in order (first, then repairs) |
| `program` | str | Program arms: the program whose run counted |
| `program_error` | str | Program arms: the exception the final program raised, if any |
| `review` | bool | `P4` only: true when the review step ran (the program changed nothing, and the model looked once at what it read) |
| `final_text` | str | Loop arm: the model's last message |
| `setup_s` | float | Seconds to start the tool server and reset state. Not part of online time |
| `wall_s` | float | Seconds from start to finish. Online time = `wall_s - setup_s` |
| `correct` | bool | WorkBench's state check: the end state equals the expected end state |
| `side_effects` | bool | WorkBench's side-effect check: a wrong run changed state |
| `live_state_consistent` | bool | The live end state equals WorkBench's replay of the logged calls. Missing when the run raised before grading |
| `success` | bool | `correct` and `status == "done"`. The paper's success metric |
| `n_tool_calls`, `n_tool_errors`, `n_writes` | int | From `calls`: all calls, calls that errored, write calls that succeeded |
| `usd` | float | Dollar cost of the request, computed from the reported token counts at list prices; sum of `model_calls[].usd` (rounded) |
| `input_tokens`, `output_tokens`, `cache_creation_input_tokens`, `cache_read_input_tokens` | int | Sums over `model_calls` |
| `order` | int | Position in the test stream |
| `paired` | bool | Always true here |
| `action_required` | bool | From the split: false for do-nothing requests (the correct answer changes nothing) |
| `file` | str | `test2_outage` only: the file name the record had |

### `model_calls[]`

| Field | Meaning |
|---|---|
| `input_tokens` | Fresh (uncached) input tokens |
| `cache_creation_input_tokens` | Tokens written to the prompt cache (billed at 1.25x input) |
| `cache_read_input_tokens` | Tokens read from the prompt cache (billed at 0.05x input for Sonnet 5.5) |
| `output_tokens` | Output tokens |
| `s` | Seconds the call took |
| `stop_reason` | API stop reason: `tool_use`, `end_turn`, `max_tokens` |
| `usd` | Cost of this call at list prices |
| `kind` | Test 2 program arm only: `initial`, `repair` or `review` |

### `calls[]`

| Field | Meaning |
|---|---|
| `i` | Call number within the request |
| `tool` | WorkBench tool, `<domain>.<function>` |
| `args` | Arguments as sent |
| `action` | The call in WorkBench's action syntax (what the grader replays) |
| `write` | True for tools that change state |
| `is_error` | The tool returned an error |
| `out_chars` | Length of the tool result in characters (the result text itself is not stored) |
| `ms` | Milliseconds the tool took |

## Split rows (`splits.jsonl.gz`)

| Field | Meaning |
|---|---|
| `id`, `template_id`, `split` | As above |
| `task` | The request text the model saw |
| `base_template`, `chosen_template`, `binding` | WorkBench template, the paraphrase used, and the values filled in |
| `outcome` | Expected actions (WorkBench syntax). Empty list = do-nothing request |
| `action_required` | `outcome` is not empty |
| `domains` | WorkBench domains the request touches |
| `cls` | Template class: `straight`, `branch`, `hidden_branch`, `loop`, `mixed` |
| `holdout`, `s2` | Development-split flags; false or unused for test rows |

The task data derives from WorkBench (MIT licence).
