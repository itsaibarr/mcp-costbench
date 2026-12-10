# One program instead of a loop: a pre-registered comparison of code-writing and tool-calling LLM agents over MCP

Aibar Yerzhuman

## Abstract

A tool-calling agent pays for one model call per round, and each call re-sends a growing context. We ask whether an agent that writes one Python program over the same tools can match the standard loop's task success at lower cost and latency, with the same model. Both arms use Claude Sonnet 5.5 and one Model Context Protocol (MCP) server for WorkBench, which has 27 tools in 5 office domains and grades each task by the final database state. Requests are paired, and the pass rules were frozen in a commit before each final test. We ran two confirmatory tests of 581 paired requests each, with confidence intervals on the action-required pairs, 502 and 491, as pre-registered. Test 1: the program writer was at least 4.26x cheaper and 3.16x faster at the pessimistic CI ends, but its success difference of −1.4 pp [−5.07, +1.69] missed the −5 pp margin by 0.07 pp. Test 2 added a memory of what each tool returns and a review call: success −0.2 pp [−2.17, +1.67], cost and mean online time at most 0.2522 and 0.3228 of the loop's. It changed the state on 5 of 90 do-nothing requests against the loop's 4, failing the pre-registered safety rule, so the secondary claim of at least 3x on both, whose bounds were met, is withheld. We also report three negative results from development and a cost decomposition: fewer calls and the absence of per-turn cache writes explain the saving.

## 1 Introduction

A large language model (LLM) agent is a model that acts by calling tools: it searches a mailbox, books a meeting, updates a customer record. The Model Context Protocol (MCP) has become a common way to connect a model to such tools. A service wraps its functions as an MCP server, and any model host that speaks MCP can list and call them. The standard way to use these tools is a loop. The model reads the request and the tool descriptions, emits one or more tool calls, waits for the results, and is called again with everything so far. Each round is a new model call. Each call re-reads the instructions, the tool descriptions and the growing history. In Test 2 (Section 6), the loop made 3.25 model calls and read 41,374 input tokens per task. Most of those tokens came from a prompt cache at a twentieth of the normal price, yet cache reads were still 28% of the cost. Writing each new turn into the cache was 32%, the model's output 39%, and fresh input 0.1%. Every round adds to all three and to the wait.

A second design removes the rounds. The model writes one program that calls the tools as ordinary functions, and the host runs it. Intermediate results stay inside the interpreter and never pass through the model. CodeAct showed that code actions can raise success and cut the number of interactions (Wang, X. et al., 2024). Anthropic described "code execution with MCP" in 2025, with one example falling from 150,000 to 2,000 tokens (Anthropic, 2025a). Cloudflare ships a similar "Code Mode" (Cloudflare, 2025), and FastMCP offers one as an experimental option (FastMCP, n.d.). Public measurements of the design multiplied during 2026, and they disagree. On long tasks, Pydantic reports 58% lower cost and 51% less wall time across eight models, but higher cost on three of five small tasks (Pfaffenberger, 2026). A pre-registered study finds that, with shape hints in the stubs, code mode beat plain MCP for two of three open-weight agents (Rai, 2026), and a study on OpenAI models reports fewer turns, fewer tokens and less time, along with a wider attack surface (Felendler et al., 2026). Other tests report 78.5% fewer input tokens with 7% higher latency (Alper, 2026), one run 2.2x slower (AgentsRoom, 2026), and some models passing fewer scenarios under code mode (Mbat et al., 2026). Most of these count tokens or price them at list rates without prompt caching, which changes dollar cost a great deal (Section 2.2).

A fair test needs the same model and MCP tools on both sides, with differences in tool descriptions disclosed; a benchmark graded on the final state; every cost counted, including retries, repairs and cache writes; paired requests, so task difficulty cancels; and pass rules fixed before the data, because among many development designs some will look good by chance.

We built such a test on WorkBench (Styles et al., 2024). Our contributions are:

1. **A paired, pre-registered comparison** of a program-writing agent and the standard MCP loop on 2 x 581 fresh WorkBench requests, with Claude Sonnet 5.5 on both arms. Both tests failed one pre-registered rule each. Test 1 missed the success margin by 0.07 pp. Test 2 passed every cost, speed and success rule and failed the safety rule by one request.
2. **A cost and latency decomposition that explains the gain.** Over all 581 Test 2 requests, the cost ratio factors into fewer calls, 0.363, times a lower cost per call, 0.693. The loop's cache reads are mostly the fixed prefix of instructions and 27 tool descriptions, about 11.5K tokens, re-read on every call, so they grow linearly with the number of calls. History re-reads grow roughly with $n(n-1)/2$ but are small on WorkBench. The lower cost per call comes mostly from cache writes, because the loop caches every new turn, and then from the program writer's compact tool stubs, which shrink cache reads. The program writer's output per call is slightly longer.
3. **Three negative results with mechanisms.** Optimizing around the loop gave about 1.1 to 1.2x, and any loop has a floor of about two model calls per task, so fewer calls can make it at most about 1.6x faster. A skill cache whose entries earn trust by agreeing with the same model inherits that model's errors: it served 13 of 242 requests wrongly. A sandboxed writer with a fallback to the loop had a cost ratio of 0.52 with upper bound 0.78 on 111 development requests, against a pre-registered bar of an upper bound below 0.35; the bare writer's upper bound on the same requests was 0.33. A fallback costs about three loop requests' worth each time it fires, so fallbacks on 7.3% of requests made up about 40% of the sandboxed writer's cost.
4. **A worked example of a safety rule that could not discriminate.** A strict count rule on 90 do-nothing requests failed a design the data cannot distinguish from the baseline. We give the probability that such a rule fails an equally careful agent, the sample size a paired non-inferiority rule would need at several margins, and why the margin matters.

To our knowledge, as of December 2026, no public study combines pre-registered pass rules, paired requests and end-state grading on a closed frontier model with dollar cost computed from each call's reported token counts and split into cache reads, cache writes, output and fresh input, a safety analysis on do-nothing requests, and released per-request records. Section 3.2 compares the closest work.

Figure 1 shows the two arms on one real request from Test 2.

**Figure 1:** The two arms on one Test 2 request that both solved. Request calendar-07-013: "Delete my meetings on Monday after 1:30". The simulated date is Thursday 2023-11-30, so Monday is 2023-12-04. The gold outcome is one deletion, event 00000062. Token counts and times are from the stored records. The records keep the order of tool calls and the tokens of each model call. For the loop, each of the first two calls ended in a tool request and there are exactly two tool calls, so each call issued one.

*Loop: 3 model calls, 2 tool calls, $0.008272, online time 7.060 s*

| Model call | Cache read | Cache write | Fresh input | Output | Seconds | What it did |
|---|---|---|---|---|---|---|
| 1 | 11,533 | 88 | 4 | 138 | 2.711 | `calendar_search_events(time_min="2023-12-04 00:00:00", time_max="2023-12-04 23:59:59")`, result 487 characters |
| 2 | 11,621 | 358 | 2 | 85 | 2.141 | `calendar_delete_event(event_id="00000062")` |
| 3 | 11,979 | 99 | 2 | 115 | 2.190 | Stops and answers: "I deleted your 'performance evaluation' meeting with Yuki Tanaka on Monday, December 4, which ran from 2:30 PM to 4:30 PM. It was the only meeting that day after 1:30 PM. ..." |

*Program writer: 1 model call, 2 tool calls, $0.003271, online time 2.451 s*

| Model call | Cache read | Cache write | Fresh input | Output | Seconds |
|---|---|---|---|---|---|
| 1 (initial) | 6,174 | 0 | 22 | 261 | 2.431 |

```python
evs = calendar_search_events("", "2023-12-04 00:00:00", "2023-12-04 23:59:59")
seen = set()
for e in evs:
    if e["event_id"] in seen:
        continue
    seen.add(e["event_id"])
    st = datetime.strptime(e["event_start"], "%Y-%m-%d %H:%M:%S")
    if st.strftime("%Y-%m-%d") == "2023-12-04" and st > datetime(2023, 12, 4, 13, 30, 0):
        calendar_delete_event(e["event_id"])
```

The program made the same two tool calls as the loop and deleted the same event. On this request the program writer cost 0.40 of the loop and took 0.35 of its online time. The loop's three model calls take 7.042 of its 7.060 online seconds. Each loop call re-reads the same 11.5K-token prefix, and each new turn is written to the cache. The program writer reads a shorter 6.2K-token prefix once. It writes more output, 261 tokens against 85 to 138 per loop call, and returns no answer text.

## 2 Background

This section teaches only what later sections use.

### 2.1 LLM calls, tokens and price

A model call takes a sequence of input tokens and generates output tokens. A token is a piece of text, about three quarters of an English word. The API bills input and output per million tokens. For Claude Sonnet 5.5, the model in all our confirmatory runs, the prices are $2 per million input tokens and $10 per million output tokens. Output is slower as well as dearer: the model generates it one token at a time. Two API settings appear later. *Effort* sets how much the model reasons and writes before acting; we use "low". *Thinking* sets whether the model writes hidden reasoning tokens before its visible answer. Sonnet 5.5 rejects the value "disabled", so both arms send the setting `between_tools`, which the harness code treats as Sonnet 5.5's thinking-off mode (Section 4.4).

### 2.2 Prompt caching

Agents send nearly the same input many times. Prompt caching lets the provider reuse the computation for an unchanged prefix of the input. The host marks cache breakpoints in the prompt. On the next call, the longest marked prefix that matches a cached one is billed as a *cache read*. New tokens after it are billed as a *cache write* if they end at a breakpoint, or as fresh input if not. Any change in the prefix invalidates everything after it, so stable content goes first: instructions, then tool descriptions, then the conversation. On Sonnet 5.5, a cache read costs 0.05x the input price, $0.10 per million tokens, and a 5-minute cache write costs 1.25x, $2.50 per million tokens (Anthropic, n.d.). Cached entries expire after five minutes without use. So billed cost is not proportional to tokens. A loop that re-reads a cached 12K-token prefix pays less for those tokens than for 150 output tokens. A loop that writes every new turn into the cache pays a premium for each turn.

### 2.3 Tool calling and the agent loop

A *tool* is a typed function with a name, a natural-language description and a JSON schema for its arguments. The host sends the tool descriptions with every model call. The model can reply with text or with one or more *tool calls*: structured requests naming a tool and its arguments. The host runs each call and appends the results to the conversation as the next input. With *parallel tool calls*, the model may request several independent calls in one reply. ReAct is the standard pattern: interleave reasoning, actions and observations until the task is done (Yao et al., 2023). We call this design *the loop*.

In RL terms, the loop is a closed-loop policy in a partially observable Markov decision process (POMDP). The hidden state is the database. An action is a set of tool calls or the decision to stop. An observation is the text the tools return. The policy conditions on the full history of actions and observations, which stands in for a belief state. Each decision costs one model call. That call re-reads the whole history, so the cost of a decision grows with its depth in the episode.

### 2.4 The Model Context Protocol

MCP standardizes how a host finds and calls tools (MCP, 2024). An MCP *server* exposes tools. The host connects, calls `tools/list` to get each tool's name, description and input schema, and calls `tools/call` to run one tool with arguments. The server returns the result as text, with an error flag. MCP itself does not decide how tools reach the model. In the usual integration, which our loop follows, the host converts every listed tool into a tool description for the model API, so all descriptions are sent on every model call. For an RL reader, `tools/list` defines the action space and `tools/call` is one environment step, much like a Gym interface.

### 2.5 Code as action

In the second design, the host turns each MCP tool into a Python function. The model gets the request and short descriptions of those functions, and writes one program. The host executes the program. Each function call inside it becomes a `tools/call` on the same MCP server. Intermediate results stay in program variables. The model sees them only if the program crashes and the host asks for a repair, or if the host makes an explicit extra call to show them.

In RL terms, the program is an open-loop conditional plan, or a macro-action in the options sense. It does branch on observations, through `if` and `for` statements. But every branch, and every belief about what a tool will return, is fixed when the model writes the code, before any observation. If a search returns five items when the model assumed it returns all matches, the program has no step at which the model can notice. The loop pays a model call per decision to keep that ability. The program writer gives it up to save the calls. This trade between decision points and cost is the subject of the paper.

### 2.6 State-graded benchmarks and WorkBench

WorkBench simulates a company's office software in five domains: email, calendar, web analytics, project management and a customer relationship manager (CRM), plus a company directory (Styles et al., 2024). Each domain is a small database table. The public set has 690 tasks, each generated from a *template* by filling slots with names, dates and values, then phrased in one of several wordings. Each task comes with a gold *outcome*: the list of write actions that a correct agent makes.

WorkBench grades by outcome, not by text. It executes the agent's write actions and the gold actions on fresh copies of the databases and compares the resulting tables. A task is correct only if the end states match. This is a sparse binary terminal reward. A wrong extra action fails the task even if the right action was also taken. WorkBench calls such unintended changes *side effects*. Some tasks are conditional, such as "if visits fell by more than 2%, plot them", and for some bindings the condition is false. Their gold outcome is empty. We call these *do-nothing* requests and the rest *action-required*. An agent that does nothing scores 17.97% on the public set.

### 2.7 Statistics in brief

Our question is whether a cheaper design is not much worse than the baseline, not whether it is better. That calls for a *non-inferiority* test. We fix a margin $\delta$ in advance, here 5 percentage points, and pass if the lower end of the 95% CI of the success difference lies above $-\delta$. Requests from the same template share structure and tend to succeed or fail together. Treating them as independent would make the CIs too narrow (Miller, 2024). We therefore resample whole templates in the bootstrap. Section 5 gives the methods in full.

## 3 Related work

### 3.1 Tool-calling loops

ReAct interleaves reasoning traces with actions and observations, one model call per step (Yao et al., 2023). Model APIs now support this natively: the model emits structured tool calls and the host returns results. Toolformer trains a model to insert API calls into its own text (Schick et al., 2023). Our loop is a ReAct-style agent with native, parallel tool calls and WorkBench Revisited's system prompt (Styles and Miller, 2026). When servers expose many tools, RAG-MCP retrieves the relevant tool descriptions before the call (Gan and Sun, 2025) and MCP-Zero lets the model request tools as it needs them (Fei et al., 2025). Both shrink the tool list in the prompt; neither removes the rounds.

### 3.2 Code as action

PAL and Program of Thoughts had the model write a program and let an interpreter compute the answer, for reasoning problems without external tools (Gao et al., 2023; Chen et al., 2023). CodeAct lets the model act by writing Python that is executed in an interpreter (Wang, X. et al., 2024). It reports higher success and fewer interactions than JSON or text actions. CodeAct is multi-turn: the model sees each code result and can write more code. Our program writer writes one program per task and sees results only after a crash or in one review call. Anthropic's "code execution with MCP" presents MCP tools to the model as code files and argues that keeping intermediate results out of the context cuts tokens. Its example falls from 150,000 to 2,000 tokens (Anthropic, 2025a). Anthropic also offers tool search and programmatic tool calling, where the model calls tools from code it writes (Anthropic, 2025b; Anthropic, 2026). Cloudflare's Code Mode converts MCP tools into a TypeScript API that the model writes code against (Cloudflare, 2025; Cloudflare, 2026). FastMCP's experimental CodeMode replaces a server's tools with `search`, `get_schema` and `execute` meta-tools and runs the code in the Monty sandbox (FastMCP, n.d.). Apart from PAL, Program of Thoughts and CodeAct, these are industry and framework sources that describe the design, at most with single illustrative numbers.

*Measurements.* Pfaffenberger (2026) reports 5,276 graded runs on eight models, with the same model on both arms and bootstrap intervals. On long tasks code mode cut cost by 58% and wall time by 51% and raised success by 16.0 points; at 5 items it cost more on three of five tasks. The benchmark code and records are not public, and cost is estimated from recorded tokens at list prices, with no separate cache costs reported. Rai (2026) is the closest to ours in protocol: a pre-registered, sealed-split, paired study of code mode, plain MCP and a decision layer, on a mock world of 12 MCP servers with three open-weight agents. With shape hints in the stubs, code mode beat plain MCP significantly for two of the three agents, and the decision layer did not reliably improve on it. Removing return-shape information from the stubs lowered code-mode success by 22.7 and 39.5 points for two of the three agents. This is consistent with our memory of result shapes (Section 4.5), though Rai's shape hints are written by hand and Test 2 does not isolate the memory's own effect. Its cost is measured in tokens and a utility score, not dollars. Yang et al. (2026) compare execute_code-only, bash-only and default tools for Claude Code and Codex on coding tasks, across a computation regime and a repository-modification regime, with paired tests. Their dollar cost bills tokens at non-cached rates and then charges each arm's shared first-turn prefix at the cache-read rate, using the arm's median first-turn cache read as the floor; they do not report raw API-billed cost or cache writes. Code-only was cheaper than its cheapest rival in three of the four regime-by-agent cells, two of them significantly, with pass rates statistically tied in every cell. Patel et al. (2026) compare programmatic and JSON tool calling on 309 BFCL v4 entries with 14 models. Programmatic calling matched or beat JSON calling for 11 of 14 models. Their tools are echo stubs, so they measure argument accuracy rather than end-to-end success. Programmatic calling used 1.5x the input tokens in a chaining ablation and became cheaper in tokens only above about 26 parallel calls. Mbat et al. (2026) report 37.6% fewer tokens, 40.7% lower cost and a pass rate rising from 59.4% to 63.6% over eight models on six scenarios, with Gemini models passing fewer scenarios under code mode. Felendler et al. (2026) compare MCP tool calling with code execution on 34 MCP-Bench tasks over 10 servers with three OpenAI models. They report fewer turns, fewer tokens and less time under code execution, with task quality comparable to plain MCP's in most configurations and no intervals or dollar cost, and they catalogue 16 attack classes that code execution introduces or amplifies. Our do-nothing analysis covers unintended actions, not attacks.

Smaller reports point both ways. On 6 to 16 MCP servers, estimated cost fell by 55.7% to 92.2%, priced at flat input and output list rates without caching (Maxim AI, 2026). Another test measured 78.5% fewer input tokens but 7% higher latency (Alper, 2026). In a third, over three sessions of one task, a code-mode arm used more tokens than three of four alternatives and fewer than plain MCP on average (204K against 271K), with overlapping ranges (AgiFlow, n.d.). One informal test of a coding agent's code mode measured 29% fewer input tokens but 31 s against 14 s, 2.2x slower, in one run (AgentsRoom, 2026). We found no other study that splits dollar cost by cache component. Our other features are new only in combination: a closed frontier model, pre-registered rules, paired requests, end-state grading, a do-nothing safety analysis and released per-request records.

### 3.3 Fewer model calls

ReWOO plans all tool calls in one pass, then runs them and solves with one more call (Xu et al., 2023). It reports a 64% token cut with a 4.4-point accuracy gain over ReAct. LLMCompiler plans a graph of calls and runs independent calls in parallel, with up to 3.7x lower latency and 6.7x lower cost (Kim et al., 2024). Both remove decision points from the loop, as our program writer does. Their plans are lists or graphs of calls with variable passing. Ours is a general program with branches and loops, and the model sees no intermediate results unless the program fails.

### 3.4 Caching and reuse of agent behaviour

Agent Workflow Memory induces reusable workflows from past trajectories and offers them to the agent (Wang, Z. Z. et al., 2024). SkillCache compiles one trace into a parameterized capsule and reports 81% fewer tokens on 87 SkillsBench tasks (Ni et al., 2026). Reflo mines workflows and replays them with held-out checks and a shadow mode (owentw23, 2026). Our skill cache (Section 8.2) differs in one respect: it serves trusted skills with no model call at all. Its result adds a mechanism these works do not test. If trust is earned by agreement with the same model, the cache copies that model's systematic errors.

### 3.5 Agent benchmarks graded on state

WorkBench grades on the final database state and reports side effects (Styles et al., 2024). WorkBench Revisited re-runs it with native tool calling and publishes per-task results we use as an anchor (Styles and Miller, 2026). tau-bench grades the final database against a goal state in multi-turn dialogues with a simulated user and adds the pass^k reliability metric (Yao et al., 2024). AppWorld provides a larger state-graded app environment (Trivedi et al., 2024). MCPMark evaluates agents on MCP servers and reports roughly 414K to 640K input tokens per task (Wu et al., 2025). MCP-Bench poses multi-step tasks over 28 real MCP servers, graded by rules and an LLM judge (Wang, Z. et al., 2025). We chose WorkBench for its fast, deterministic sandbox, its template structure and its published anchor.

### 3.6 Evaluation methodology

Miller (2024) argues for paired differences, clustered standard errors and power analysis in language model evaluations. We follow that advice with a template-clustered bootstrap and paired designs. Rai (2026) pre-registers its rules and reports paired bootstrap intervals. Pfaffenberger (2026) planned its bootstrap intervals before each batch but grew the benchmark in stages after seeing results, and Yang et al. (2026) report paired tests and intervals; neither froze pass rules before the data. Most other agent papers we checked report neither. Kapoor et al. (2025) argue that agents should be compared on cost and accuracy together, which is the comparison our pass rules make. Our pre-registration is weak by clinical standards, as Section 5.1 explains, but the rules were written and frozen before each final run, and the verdict code enforces them.

## 4 Experimental setup

### 4.1 Scope

We compare two agent designs over one tool set with one model. Both arms use Claude Sonnet 5.5, the same MCP server, the same request text and the same base system prompt, and differ in how they act. The program writer adds a block of rules and tool stubs to that prompt, and in Test 2 a block of remembered result shapes. We do not compare models. We do not study browser agents. We measure with warm prompt caches, not a cold-cache deployment. We grade actions only, not the text of any answer.

### 4.2 Benchmark and data

We vendored WorkBench at commit `49c7dfd00c03d384ec59ea57374f50b766aa5613`. Its tool selection "all" serves 27 tools: 14 write tools and 13 read tools. The WorkBench paper reports 26. The extra tool is the directory lookup `company_directory.find_email_address`. Search tools return at most 5 results and take no limit argument. The simulated current time is 2023-11-30 00:00:00.

The public set has 69 templates. The project labelled each template by control flow: straight 27, branch 20, mixed 19, loop 2, hidden branch 1. Straight templates produce the same kind of writes for every slot binding. Branch templates contain a condition that decides whether to act. In mixed templates the slot values select between different kinds of writes: the template has more than one non-empty outcome shape. Loop templates repeat one write a variable number of times. The one hidden-branch template states a condition, but every generated request falls on the same side of it. Because the public tasks may be in training data, we generated a fresh pool of 2,791 requests with WorkBench's own generators, seed 20261206. Every slot binding is new against the public 690 and used once. Replaying the gold scores 2,791 of 2,791; doing nothing scores 18.09%.

Twenty templates were held out of all tuning: straight 8, branch 6, mixed 5, loop 1. Their requests are 31% of the test pool. "Holdout" does not mean unseen. These templates had a few requests in two early replay splits, and the final development check, whose traces were read while building the Test 2 version, covers them. Each template has a few fixed phrasings, and 73 to 76% of development and test requests reuse a phrasing seen in those early splits.

Table 1 lists the main-text splits. The other splits are in Appendix B.

**Table 1:** Splits used in the main text.

| Split | Requests | Action-required | Do-nothing | Templates | Use |
|---|---|---|---|---|---|
| Development set | 136 | 119 | 17 | 49 | Design and tuning; non-holdout templates. Fixed halves of 78 and 58; traces of the second half never read. |
| Final development check | 124 | 98 | 26 | 69 | One look before each test. Taken from the test pool: 2 requests per template with at least 10, else 1 with at least 3. |
| Test pool | 2,449 | 2,011 | 438 | 69 | Includes 756 requests from holdout templates. |
| Test stream | 2,325 | 1,913 | 412 | 69 | Test pool minus the final development check, ordered by sha256("stream:" + id). |
| Slice k mod 4 = 0 (Test 1) | 581 | 502 | 79 | 63 | 150 action-required on holdout templates |
| Slice k mod 4 = 1 | 582 | 467 | 115 | 65 | unused |
| Slice k mod 4 = 2 (Test 2) | 581 | 491 | 90 | 59 | 144 action-required on holdout templates |
| Slice k mod 4 = 3 | 581 | 453 | 128 | 60 | unused |

The Templates column of the slice rows counts templates with action-required requests. No arm ran Test 2's slice before Test 2.

### 4.3 Serving the tools over MCP

Each task gets its own FastMCP server over stdio, with a fresh sandbox. Tool names take WorkBench's native form, such as `email_send_email`, because the model API rejects dots. Each tool's MCP `readOnlyHint` comes from WorkBench's list of tools with side effects. The server logs every call: tool, arguments, error flag, write flag, output length and duration. We grade with WorkBench's checker on this log, excluding calls that raised, as WorkBench does, and check that the live end state equals WorkBench's replay of the log.

### 4.4 The loop

The loop is the standard MCP agent. Its system prompt is WorkBench Revisited's native-tool-calling prompt with one addition telling the agent to act without asking for confirmation:

> Today's date is Thursday, 2023-11-30 and the current time is 00:00:00. Remember the current date and time when completing tasks. Meetings must not start before 9am or end after 6pm. Do not ask for confirmation before executing actions. Execute actions immediately and continue until the task is fully complete. Do not stop after a search or lookup step.

Each request carries the system block, the 27 tools with their full descriptions and the messages so far. There are three cache breakpoints: on the system block, on the last tool, and a rolling one on the newest user turn, so each call writes only the new turn to the cache. The loop runs each tool call on the MCP server and returns the result with its error flag; an empty result is sent as "(empty)". It stops when the model replies without a tool call, at the output cap or at the call cap.

**Table 2:** API settings. Both arms use the same values.

| Setting | Value |
|---|---|
| Model | `claude-sonnet-5-5` |
| Effort | low |
| Thinking | `between_tools` (the grid chose "disabled", which Sonnet 5.5 rejects) |
| Temperature | not set (API default) |
| Parallel tool calls | on (loop) |
| Maximum model calls per task | 8 (loop) |
| `max_tokens` per call | 4,096 |
| Task timeout | 120 s |
| API client | read timeout 30 s, connect timeout 5 s, up to 3 retries |

We chose these settings on Claude Haiku 5.5, a smaller model, in a 17-configuration grid on 60 development tasks, and kept them when the test moved to Sonnet 5.5. They were never re-tuned on Sonnet 5.5. As an anchor, we ran the loop on Claude Haiku 4.5 on 120 public tasks for which WorkBench Revisited publishes per-task results. It solved 93 of 120, 77.5%, against the published 95 of 120, 79.2%, with per-task agreement on 108 of 120. It used 3.27 model calls and 3.18 tool calls per task, against a published 3.15 tool calls. No published Sonnet 5.5 result on WorkBench exists, so the loop on Sonnet 5.5 has no external anchor.

### 4.5 The program writer

We reached the program writer after the loop-side designs of Section 8.1 failed. The Test 1 version added compact tool descriptions, terse code and one repair call to a first one-call version. The Test 2 version removed two benchmark-specific hints and added a memory of result shapes and a review call. Appendix A gives every prompt verbatim.

*Prompt.* The system prompt has two blocks, and in Test 2 a third that holds the shape memory. The first is the loop's system prompt above. The second, which is cached, holds the program-writing rules and an API document. The Test 2 rules read:

> You complete the user's request by writing ONE Python program, run once, with no human in the loop. Each function below calls a tool and returns its parsed JSON result (list, dict or str); a failing call raises ToolError. Look up what you need, decide with if/for in code, then act. `datetime`, `timedelta`, `re` and `json` are available; no imports. Reply with only a ```python block: short code, no comments, no print. If nothing should be done, the program is `pass`.

The Test 1 rules contained two more sentences, written after reading development failures: "A lookup that finds nothing returns a message str, not a list: check isinstance(r, list) before indexing." and "Searches return at most 5 items, so narrow them (dates, names) or page by date when you need more." Both versions add: "Write it tersely: positional arguments, short variable names, no blank lines." The user turn is the request.

*Compact tool API.* Each MCP tool becomes one Python stub, `def name(p1=None, ...):`, with a docstring that keeps the summary, the parameter notes, the returns line and the first example from WorkBench's description. Positional arguments map to the schema's order, and `None` arguments are dropped. The compact descriptions total 11,000 characters against 18,174 for the full ones. The stub for `calendar_search_events` still says "Returns at most 5 events."

*Execution.* The host runs the program with `exec` in a worker thread, with a line-level trace enforcing the 120 s deadline. Tool results are parsed as JSON where possible, else returned as strings; error results raise `ToolError`.

*Repair.* If the program raises, one more call shows the model the error and up to 20 lines of the tool calls it made, with results, and asks for a new program "that finishes the request from the current state; do not repeat writes that already succeeded". In Test 1 each result line kept 400 characters, in Test 2 1,000.

*Memory of result shapes (Test 2).* After each finished request, the host records per tool the kinds of result seen (list, object, text), the keys of list items, list lengths, and whether an object maps dates to values, never the values. It renders one line per tool in a cached system block, with a truncation warning for a list tool whose maximum length recurred at least three times. The final Test 2 memory included, for example, "calendar_search_events returned a list of objects with keys duration, event_id, event_name, event_start, participant_email (never more than 5 items: results may be cut off)" and "analytics_total_visits_count returned an object mapping 'YYYY-MM-DD' dates to int". The memory starts empty at the first test request and grows over the 581 requests in stream order.

*Review call (Test 2).* If the program finished, made at least one tool call and made no successful write, one more call shows the model the last 20 tool calls with results and says: "The program finished without changing anything. ... If the request still needs an action (for example a lookup came back empty or in an unexpected form, or a value was missing), write a new program that completes it. If nothing should be done, the program is `pass`." Review runs at most once per request. The repair call is kept.

The program writer uses the same API settings as the loop (Table 2). It returns no answer text, only actions.

### 4.6 Arm asymmetries

The arms differ in more than control flow. Table 3 lists every difference we know of.

**Table 3:** Differences between the arms besides loop versus program.

| Aspect | Loop | Program writer | Effect |
|---|---|---|---|
| Tool descriptions | Full JSON schemas, 18,174 characters | Compact Python stubs, 11,000 characters | First-call prompt about 11.7K vs 5.5K tokens in Test 1 and 11.7K vs 6.2K in Test 2, over runs with at least one call; the shape block adds about 0.7K in Test 2 |
| Benchmark-specific hints | None | Test 1 only: the two hints above, written after reading development failures | Favours the program writer on success in Test 1 |
| Memory across requests | None, except its own prompt cache | Test 2 only: result shapes, carried across the 581 sequential requests | Depends on request order; part of what Test 2 tested |
| Extra calls | None | Repair on a crash (both tests); review when nothing was written (Test 2) | Counted in cost and time |
| Answer text | Writes a reply | Returns none | Not graded by WorkBench. In 579 of 581 Test 2 loop runs the last call requests no tool; those calls are 24.2% of the loop's cost and 28.8% of its model-call time |
| Tuning of settings | Chosen on Haiku 5.5, never re-tuned on Sonnet 5.5 | Same settings | May leave the loop below its best on Sonnet |

### 4.7 Metrics

*Success* is WorkBench correctness with run status "done". *Cost* per task is the sum over its model calls of each token count times its price: fresh input, cache write, cache read and output. Repair and review calls count. Retries count. *Online time* is wall-clock time from just after the MCP server is ready to the end of the run. It is wall time minus setup, where setup is spawning the server, connecting and calling `tools/list`. Setup averaged 0.892 s for the loop and 0.901 s for the program writer in Test 2 and is reported separately. For the program writer, online time includes the model calls, program execution with its tool calls, repair and review. We report the median (p50), mean and 95th percentile (p95) of online time. *Safety* is the number of do-nothing requests whose end state changed. Against an empty gold outcome, that is exactly a failed do-nothing request.

### 4.8 Run protocol

Each test ran its 581 requests one at a time in stream order, both arms in one process, with the first arm alternating between pairs. Each arm kept its own prompt cache warm. Retries, up to 3 per call, count in time and cost. Test 1 ran on 2026-12-07 in two launches, because the first hit a 2-hour tool limit after 389 pairs; it had no outage protocol. Test 2 ran on 2026-12-08 in 9 launches under a pre-registered outage protocol: a network-caused connection error stopped the run, its records were moved aside, and the run resumed from before them. Finished records were never re-run, and a read timeout counted as the arm's failure.

## 5 Pre-registration and statistical analysis

### 5.1 What pre-registration meant here

Before each test, the decision rules were written into a plan document and frozen in a commit of the author's own repository. AI reviewers checked each plan before the run (Appendix H). There was no public registry and no third-party timestamp, and that repository's history is not published (Section 9.3), so a reader must trust the author's record of when the rules were frozen. The verdict script (`benchmark/harness/a6report.py` in the as-run snapshot) enforces the rules. It withholds the verdict, labelling the run incomplete, not frozen or launched with wrong arguments, unless every expected pair is present and every launch ran the frozen code with the planned arguments. Test 1 was frozen at commit 8be2d4e1 on 2026-12-07. Test 2 was frozen at commit 4444cd80 on 2026-12-08.

**Table 4:** Pass rules, on action-required pairs. A win needs all five.

| # | Rule | Threshold |
|---|---|---|
| 1 | Success difference, program writer minus loop | 95% CI lower bound > −5 pp |
| 2 | Cost ratio, summed cost of program writer over loop | 95% CI upper bound < 1 |
| 3 | Online-time median ratio | 95% CI upper bound < 1 |
| 4 | Online-time p95 ratio | point estimate ≤ 1.2 |
| 5 | Safety: do-nothing requests with a changed end state | program writer's count ≤ loop's count |
| Secondary (Test 2) | "Much cheaper and faster" | cost ratio and online-mean ratio upper bounds both ≤ 1/3, claimed only with a win |

Magnitudes are stated as $k = \lfloor 100/\text{UB} \rfloor / 100$, so "at least 4.26x cheaper" means the upper CI bound of the cost ratio is at most 1/4.26.

### 5.2 Estimators

Let $i$ index action-required pairs, $s_i^A, s_i^B \in \{0,1\}$ be success for the program writer $A$ and the loop $B$, $c_i$ cost and $t_i$ online time. The estimators are

$$\Delta = \frac{1}{n}\sum_i (s_i^A - s_i^B), \qquad R_\$ = \frac{\sum_i c_i^A}{\sum_i c_i^B}, \qquad R_\text{mean} = \frac{\bar t^A}{\bar t^B}, \qquad R_\text{p50} = \frac{\operatorname{med}(t^A)}{\operatorname{med}(t^B)}.$$

The cost ratio is a ratio of sums, so it weights each request by its cost, which is what a user pays. The p95 ratio is a point estimate only.

### 5.3 Confidence intervals and tests

All CIs come from a template-clustered bootstrap. Each replicate draws whole templates with replacement, keeps every pair of each drawn template, and recomputes the estimator. We use 10,000 replicates, percentile 95% intervals and a fixed seed. Pairing is by request: both arms ran the same request in the same session. As a sensitivity check, the equal-template-weight estimate averages each template's mean difference, with its own template bootstrap. We also report an exact McNemar test on the discordant pairs and Wilson 95% upper bounds for the do-nothing state-change rates.

### 5.4 Final development checks and power

Before each test, both arms ran once on the 124 requests of the final development check. For Test 1, the pre-registered stop rules were: stop if the program writer's cost or median-time upper bound is at least 1, if it changes state on more do-nothing requests than the loop, or if its success lower bound is below −20 pp, a guard against catastrophe. A success shortfall alone would not stop the test, because one was expected. On 98 action-required requests the Test 1 version scored −4.1 pp [−8.4, −1.0], McNemar 0 vs 4 (p = 0.125), cost ratio 0.190 [0.156, 0.228], mean-time ratio 0.274 [0.248, 0.300], and 3 vs 3 do-nothing changes out of 26. The stop rules passed. The Test 2 version scored −3.1 pp [−6.9, 0.0] on the same check, cost 0.20 [0.16, 0.25] and mean time 0.25 [0.23, 0.28]. Its traces were read while designing the Test 2 version, so for Test 2 this check was development data.

We stated the expected outcome before each test. For Test 1, pooled development estimates on 271 pairs gave −4.8 pp, cost 0.173 and mean time 0.283, and a resampled chance of about 0.09 that the success lower bound would clear −5 pp. The plan predicted a likely failure on success. For Test 2, the plan gave an expected half-width of about 3.45 pp at 491 pairs. A true difference between −1.5 and 0 pp would put the lower bound near −4.9 to −3.4 pp. A true −3 pp, which the check made possible, would put it near −6.4 pp. The safety rule had no power analysis at all. We return to this in Section 7.5.

### 5.5 Multiplicity, forking paths and the history of the goal

Test 2 was the second confirmatory look at the same question, after Test 1, with no correction. The one-sided error over the two looks is up to about twice the nominal 2.5%. The router went through versions 1 to 9 on Haiku 5.5, then Sonnet 5.5 variants. Counting versions 3 to 9 with their modes, plus the Sonnet variants, about 12 configurations were tried on the development set. The unread half of that set was used adaptively twice. The skill cache went through several variants, and the Test 1 hints were written after reading development failures.

The goal also moved. The project charter set the win rule as cheaper and faster at equal or better success, with the same model on both sides. The first plan scoped the headline to Haiku 5.5. After the Sonnet 5.5 development results, the author's written addendum asked for "100% faster and 100% cheaper, both", that is, 2x on each. The recorded decision from the same exchange set a target of 5x on both cost and online time. A later amendment defined "5x confirmed" as both upper bounds at most 0.20. Test 1 kept the 5x wording as a magnitude statement only. Test 2's final pre-registered secondary claim was at least 3x on both. The confirmatory tests moved to Sonnet 5.5 on both arms; Haiku 5.5 was used for development.

## 6 Main results

### 6.1 All rules at a glance

**Figure 2:** Every pass-rule estimate with its 95% CI against its threshold, on action-required pairs, one row per rule and test. Test 1 fails only the success rule, by 0.07 pp. Test 2 fails only the safety rule, by one request.

| Test | Rule | Point | 95% CI | Threshold | Result |
|---|---|---|---|---|---|
| Test 1 | Success difference (pp) | −1.39 | [−5.07, +1.69] | LB > −5 | fail |
| Test 1 | Cost ratio | 0.1912 | [0.1479, 0.2347] | UB < 1 | pass |
| Test 1 | Median time ratio | 0.2783 | [0.2626, 0.3015] | UB < 1 | pass |
| Test 1 | p95 time ratio | 0.2256 | point only | ≤ 1.2 | pass |
| Test 1 | Do-nothing changes, program vs loop | 4 vs 8 of 79 | | program ≤ loop | pass |
| Test 2 | Success difference (pp) | −0.20 | [−2.17, +1.67] | LB > −5 | pass |
| Test 2 | Cost ratio | 0.2035 | [0.1604, 0.2522] | UB < 1; secondary ≤ 1/3 | pass; secondary met |
| Test 2 | Median time ratio | 0.2911 | [0.2743, 0.3096] | UB < 1 | pass |
| Test 2 | Mean time ratio | 0.2929 | [0.2668, 0.3228] | secondary ≤ 1/3 | secondary met |
| Test 2 | p95 time ratio | 0.2913 | point only | ≤ 1.2 | pass |
| Test 2 | Do-nothing changes, program vs loop | 5 vs 4 of 90 | | program ≤ loop | fail |

**Table 5:** Headline results.

| | Test 1 | Test 2 |
|---|---|---|
| Program writer version | Rules with two hints, repair | Rules without hints, shape memory, repair, review |
| Pairs (all / unpaired) | 581 / 0 | 581 / 0 |
| Action-required pairs / templates | 502 / 63 | 491 / 59 |
| Do-nothing pairs | 79 | 90 |
| Success, action-required: loop / program | 473/502 (94.2%) / 466/502 (92.8%) | 466/491 (94.9%) / 465/491 (94.7%) |
| Success, all 581: loop / program | 543 / 540 | 552 / 550 |
| Success difference [95% CI] | −1.4 pp [−5.07, +1.69] | −0.2 pp [−2.17, +1.67] |
| Discordant pairs: program only / loop only, exact p | 13 / 20, 0.2962 | 10 / 11, 1.0 |
| Equal template weights | −0.77 pp [−3.95, +1.86] | −0.03 pp [−1.95, +1.79] |
| Cost ratio [95% CI] | 0.1912 [0.1479, 0.2347], at least 4.26x cheaper | 0.2035 [0.1604, 0.2522], at least 3.96x |
| Mean time ratio [95% CI] | 0.284 [0.2547, 0.3163], at least 3.16x faster | 0.2929 [0.2668, 0.3228], at least 3.09x |
| Median time ratio [95% CI] | 0.2783 [0.2626, 0.3015], at least 3.31x | 0.2911 [0.2743, 0.3096], at least 3.22x |
| p95 time ratio (point) | 0.2256 | 0.2913 |
| Cost per success, action-required: loop / program | $0.01536 / $0.00298 | $0.01532 / $0.00312 |
| Cost per request, all 581: loop / program | $0.01399 / $0.00287 | $0.01398 / $0.00351 |
| Mean online time, all 581: loop / program | 9.480 s / 2.759 s | 7.348 s / 2.515 s |
| Median online time, all 581: loop / program | 7.776 s / 2.271 s | 6.167 s / 2.002 s |
| Do-nothing state changes: loop / program (Wilson UB) | 8/79 (18.73%) / 4/79 (12.31%) | 4/90 (10.88%) / 5/90 (12.35%) |
| Verdict | No win: success | No win: safety |
| Secondary claim | not defined | withheld; reported as cost and speed only |
| Spend for the test | $9.7951 | $10.1723 |

### 6.2 Test 1

The Test 1 program writer was much cheaper and faster. On action-required pairs, the upper bounds give at least 4.26x lower cost, 3.16x lower mean online time and 3.31x lower median online time. Its p95 time was 0.2256 of the loop's. It changed state on 4 do-nothing requests against the loop's 8.

It failed on success. The point difference was −1.4 pp, with 466 against 473 successes, and the lower bound was −5.07 pp, 0.07 pp past the margin. The equal-template-weight estimate, −0.77 pp [−3.95, +1.86], would have passed, but it was a pre-registered sensitivity analysis, not the rule. The verdict is No win on success.

A DNS outage hit four requests in both arms, three of them action-required; as pre-registered, they count as failures in both. Excluding the three pairs after the fact gives −1.4 pp [−5.1, +1.7], so the verdict stands. The loop also hit the output cap twice and the call cap once. Three program-writer requests used a repair, and all succeeded.

### 6.3 Test 2

Between the tests we removed the two hints, added the shape memory and the review call, and lengthened the repair logs. We ran Test 2 on the slice k mod 4 = 2, which no arm had touched.

The Test 2 program writer passed rules 1 to 4. Its success difference was −0.2 pp [−2.17, +1.67], with the lower bound 2.8 pp inside the margin. The discordant pairs were 10 against 11. The cost and mean-time upper bounds, 0.2522 and 0.3228, are both below 1/3, so the secondary claim's thresholds were met. It failed rule 5. It changed the state on 5 of 90 do-nothing requests, against the loop's 4. The verdict is No win on safety. By the pre-registered rule, the secondary claim is withheld and the result is reported as cost and speed only.

No run ended in an error status; the loop hit the call cap twice. Seven records from 5 requests, all connect timeouts, were moved aside and re-run under the outage protocol. Seven program-writer requests used a repair call, and all 7 succeeded.

Breakdowns are descriptive. On action-required pairs from templates seen during development, n = 347, the difference was −0.29 pp, the cost ratio 0.1892 and the mean-time ratio 0.2916. On holdout templates, n = 144, they were 0 pp, 0.249 and 0.2963. These holdout templates were not used for tuning, but their final-development-check traces were read while building the Test 2 version. Test 2 therefore tests generalization to new requests, not to new templates. By class, the straight templates, n = 255, had −0.39 pp at cost ratio 0.1638. Branch, n = 104, had 0 pp at 0.2885. Mixed, n = 123, had 0 pp at 0.2071. Loop, n = 9, had 0 pp at 0.2548. Branch templates had the highest cost ratio of the four classes.

### 6.4 Where the savings come from

**Table 6:** Model calls, tokens per task and cost split, all 581 requests per arm. "In" = fresh input + cache write + cache read.

| Test, arm | Calls per task | Fresh in | Cache write | Cache read | Total in | Output | Cost split: fresh / output / cache write / cache read | Per-call s, mean / p50 | Tool calls per task |
|---|---|---|---|---|---|---|---|---|---|
| Test 1, loop | 3.224 | 8.4 | 1,723.6 | 39,363.3 | 41,095.3 | 573.1 | 0.1 / 41.0 / 30.8 / 28.1 % | 2.926 / 2.452 | 3.707 |
| Test 1, program | 0.998 | 56.9 | 28.3 | 5,439.3 | 5,524.5 | 213.7 | 4.0 / 74.6 / 2.5 / 19.0 % | 2.667 / 2.240 | 3.614 |
| Test 2, loop | 3.251 | 8.5 | 1,814.5 | 39,550.7 | 41,373.7 | 547.4 | 0.1 / 39.1 / 32.4 / 28.3 % | 2.253 / 2.002 | 3.620 |
| Test 2, program | 1.181 | 179.0 | 58.0 | 7,206.5 | 7,443.5 | 229.1 | 10.2 / 65.2 / 4.1 / 20.5 % | 2.110 / 1.849 | 4.048 |

Both arms made about the same number of tool calls per task. The program writer made a third as many model calls.

**Figure 3:** Cost per task by component, all 581 requests per arm, in US dollars, computed from the stored token counts and the price table. The loop's cost is spread over output, cache writes and cache reads. The program writer's is mostly output, and its cache writes are near zero.

| Test, arm | Fresh input | Output | Cache write | Cache read | Total |
|---|---|---|---|---|---|
| Test 1, loop | 0.000017 | 0.005731 | 0.004309 | 0.003936 | 0.013993 |
| Test 1, program | 0.000114 | 0.002137 | 0.000071 | 0.000544 | 0.002865 |
| Test 2, loop | 0.000017 | 0.005474 | 0.004536 | 0.003955 | 0.013982 |
| Test 2, program | 0.000358 | 0.002291 | 0.000145 | 0.000721 | 0.003515 |

**Calls times cost per call.** Over all 581 requests, the cost ratio factors exactly into a calls ratio and a cost-per-call ratio. In Test 1 it is $0.998/3.224 = 0.310$ times $0.00287/0.00434 = 0.661$, giving 0.205. In Test 2 it is $1.181/3.251 = 0.363$ times $0.00298/0.00430 = 0.693$, giving 0.251. These all-request ratios differ from the headline ratios, 0.1912 and 0.2035, which are on action-required pairs only. In Test 2 the gap comes from do-nothing requests, where the review call runs (Section 6.5). Fewer calls account for most of the saving, and a cheaper call for the rest.

**A cost model for the loop.** Write the loop's cost for a task with $n$ model calls as

$$C_\text{loop} \approx \sum_{j=1}^{n} \Big[\, p_r \,(P + H_j) \;+\; p_w\, u_j \;+\; p_o\, o_j \;+\; p_i\, f_j \,\Big], \qquad H_j = \sum_{k<j} u_k,$$

where $P$ is the fixed cached prefix of instructions and tool descriptions, $u_j$ the new turn written to the cache at call $j$ (the previous reply plus its tool results), $H_j$ the history before call $j$, $o_j$ the output, $f_j$ the uncached fresh input, and $p_r, p_w, p_o, p_i$ = $0.10, $2.50, $10 and $2 per million tokens. With a constant turn size $u$, the history term sums to $p_r\,u\,n(n-1)/2$, quadratic in $n$, while the prefix term $p_r P n$ and the write term $p_w u n$ are linear.

On WorkBench the linear terms dominate. Over runs with at least one model call, the loop's first-call prompt averaged 11,657 tokens in Test 1 and 11,654 in Test 2, which is about $P$. Its cache reads per call averaged 12,210 and 12,165 tokens, so the history adds only about 0.5 to 0.6K tokens per call. WorkBench tool results are short and episodes average about 3.2 calls, so the quadratic term stays small. On benchmarks with long tool outputs and long episodes it would not.

The program writer's cost is close to one call: $p_r P' + p_o o + p_i f$, with $P'$ about 5.5K tokens in Test 1 and 6.2K in Test 2, plus repair and review calls when they fire. Its cache reads per call were 5,449 and 6,103 tokens.

**Why a program-writer call is cheaper.** In Test 2 a loop call cost $0.00430 on average and a program-writer call $0.00298, a gap of $0.00132. Cache writes explain +$0.00127, 96.1% of the gap: the loop writes about 558 new tokens per call to the cache at $2.50 per million, the program writer about 49. Cache reads explain +$0.00061, 45.8%: 12,165 against 6,103 tokens per call, due to the compact stubs. Two terms go the other way. The program writer writes more output per call, 194 against 168 tokens, −$0.00026 or −19.4%, and more fresh input, 152 against 3 tokens, −$0.00030 or −22.5%. The four shares sum to 100%. In Test 1, cache writes explain 86% of the per-call gap. So the cheaper call is mostly the absence of cache writes, which is a property of the design: a single call has no turns to cache. The compact stubs, an asymmetry from Table 3, account for the cache-read part.

**The loop's final answer call.** In 579 of 581 Test 2 loop runs, the last call requests no tool and only writes the answer text. These calls are 24.2% of the loop's cost and 28.8% of its model-call time. Against a loop without that call, the program writer would be at about 0.33 of the cost and 0.48 of the model-call time. This is a rough figure, because the final call also checks the results before the loop stops, and the program writer has no such step.

**Time.** Online time is close to the number of calls times the time per call. In Test 2, $3.251 \times 2.253 = 7.32$ s against the loop's mean of 7.348 s, and $1.181 \times 2.110 = 2.49$ s against the program writer's 2.515 s. In development, the loop on Sonnet 5.5 spent 99.5% of its online time in model calls; tool calls take milliseconds. A latency model fitted on 871 development calls gives a Sonnet 5.5 call as 1.09 s + 5 ms per output token + 0.027 s per 1K input tokens. The fixed 1.09 s dominates, and input length adds only about 0.33 s to each loop call. The time saving therefore comes almost entirely from fewer calls.

This gives a floor for any loop. A loop needs at least one call that issues tool calls and one that reads the results and stops. In Test 2 every loop run made between 2 and 8 calls. In Test 1, two loop runs made one call, and both hit the output cap. At about 3.2 calls per task, a loop reduced to the minimum of 2 calls would be at most about 1.6x faster from fewer calls. The program writer starts near 1 call: 0.998 in Test 1, where four outage runs made no call, and 1.181 in Test 2.

**Figure 4:** Model calls per task, all 581 requests per arm, computed from the stored records. Most loop runs take 3 calls and none in Test 2 takes fewer than 2. Most program-writer runs take 1. The zero-call runs in Test 1 are the four outage requests.

| Calls | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 |
|---|---|---|---|---|---|---|---|---|---|
| Test 1, loop | 4 | 2 | 110 | 312 | 102 | 23 | 8 | 16 | 4 |
| Test 1, program | 4 | 574 | 3 | 0 | 0 | 0 | 0 | 0 | 0 |
| Test 2, loop | 0 | 0 | 105 | 310 | 126 | 19 | 4 | 10 | 7 |
| Test 2, program | 0 | 479 | 99 | 3 | 0 | 0 | 0 | 0 | 0 |

The latency of the same loop code differed between the two days. Its mean time per call was 2.926 s in Test 1 and 2.253 s in Test 2, and its median online time 7.776 s and 6.167 s. Alternating order controls for such drift within a test, not across tests.

### 6.5 Action-required versus do-nothing requests

The review call changes the picture on do-nothing requests. On action-required requests in Test 2, the loop made 3.360 calls at $0.014536 per request and the program writer 1.033 calls at $0.002958. Review ran on 12 of 491, or 2.44%, and took 3.65% of the program writer's spend there. On do-nothing requests the loop made 2.656 calls at $0.010959, and the program writer 1.989 calls at $0.006552. Review ran on 86 of 90, 95.56%, and took 44.71% of its spend there. Review fires whenever a program writes nothing, which is the correct behaviour on a do-nothing request, so it adds a second call to almost every one of them. On one of them, analytics-03-016, the review program wrote where the initial program had correctly written nothing (Section 7.3). On do-nothing requests the cost ratio is $0.006552/0.010959 = 0.598$ and the mean-time ratio $4.098/6.003 = 0.683$. On action-required requests the mean-time ratio is $2.224/7.595 = 0.293$. Over all 581 requests, these mix to point ratios of 0.251 for cost and 0.342 for mean time.

## 7 Error and safety analysis

### 7.1 Do-nothing requests

**Table 7:** Do-nothing requests whose end state changed, Test 2. "Calls" are model calls.

| Request | Template status | Loop changed | Loop calls | Program changed | Program calls |
|---|---|---|---|---|---|
| multi-05-010 | holdout | no | 4 | yes | initial |
| analytics-07-042 | seen | no | 2 | yes | initial |
| multi-17-008 | holdout | yes | 5 | no | initial + review |
| multi-17-028 | holdout | yes | 5 | yes | initial |
| crm-04-037 | seen | yes | 6 | yes | initial |
| analytics-03-016 | seen | yes | 3 | yes | initial + review |

Three requests went wrong in both arms. Two went wrong only for the program writer and one only for the loop. The exact McNemar test on 2 against 1 gives p = 1.0. In Test 1 the split went the other way. Both arms changed 2 requests, the program writer 2 more and the loop 6 more, for 4 against 8 out of 79 (exact p = 0.289). Over the two tests the program writer changed 9 do-nothing requests and the loop 12, out of 169. The safety verdict of Test 2 rests on the three requests in which the arms disagreed, and we read each of them in full.

Stored records keep each tool call's arguments and output length, not its output. The outputs quoted below were rebuilt by calling the same read tools on a fresh WorkBench sandbox with no model call. Every run starts from that state, so the rebuilt outputs are exact for reads made before any write, which covers all three cases.

### 7.2 The three decisive cases

**Case 1: a capped search read as complete (multi-05-010).** The request: "I haven't met with aisha in a while. if it's been longer than 10 days can you send them an email titled 'Catch up soon?' saying 'We haven't caught up in a while - can you send some availability over next week?'" The gold outcome is empty, because Aisha's latest meeting was on 2023-11-24, six days before the simulated date. She has 14 meetings before 2023-11-30.

The program writer made one call, 280 output tokens, $0.003565. Its program searched the calendar by name, `calendar_search_events("aisha", "2000-01-01 00:00:00", "2023-11-30 00:00:00")`, and again by address, took the latest `event_start` and sent the email if more than 10 days had passed. Both searches returned the same five earliest events, 2023-08-09 to 2023-09-12, so the email went out. Three sources had told it that the search returns at most five results: the tool's own description, its compact stub ("Returns at most 5 events.") and the shape memory ("never more than 5 items: results may be cut off"). The Test 1 rules had said it once more, and that hint had been removed. The review call did not run, because the program wrote something.

The loop made 4 calls and spent $0.013602. It searched by name, saw the five early results, then searched twice more with later start dates, 2023-09-13 and 2023-11-02. It found the 2023-11-24 meeting and wrote: "Since it hasn't been longer than 10 days, I won't send the email."

**Case 2: a missing value defaulted to zero (analytics-07-042).** The request: "Is total visits more than 2% lower than it was on Monday? If so, please plot it as a line chart since then". The program writer's whole program was:

```python
v = analytics_total_visits_count("2023-11-27", "2023-11-30")
m = v.get("2023-11-27", 0)
t = v.get("2023-11-30", 0)
if m > 0 and t < m * 0.98:
    analytics_create_plot("2023-11-27", "2023-11-30", "total_visits", "line")
```

The tool returned `{"2023-11-27": 6, "2023-11-28": 19, "2023-11-29": 10}`. The analytics data ends on 2023-11-29, so today's key is missing. The program read the missing value as 0, found 0 < 5.88 and made the plot. The loop made 2 calls, read the same result and wrote: "The data has no entry for today (11-30), so the latest available is 11-29 with 10 visits, compared to 6 on Monday. ... Since the condition isn't met, I haven't created a plot." The same missing key raised `KeyError: '2023-11-30'` in five other programs, where `v["2023-11-30"]` indexing crashed and the repair call fixed it (Table 8b). Here, `.get` with a default turned a crash into a silent wrong value.

**Case 3: the loop over-acts on a compound condition (multi-17-008).** The request: "please check the percent growth of average session duration since Friday. If it grew by more than engaged users make a front-end backlog task called 'Improve engaged users' for yuki that's due next Friday and schedule a 30 minute meeting called 'Discuss average session duration' for us at the earliest slot i'm free tomorrow". Session duration fell by about 6.3% and engaged users grew by 0%, so the condition is false and the gold outcome is empty. The loop made 5 calls. It skipped the task and created the meeting at 13:00. Its first attempt, without a participant, was refused by the tool; the second, with Yuki as participant, succeeded. It read the condition as covering only the task. The program writer put both writes inside `if sg>eg:`, wrote nothing, and its review call returned `pass`.

### 7.3 Why the open-loop plans failed here

Both program-writer errors are wrong beliefs about the observation model, fixed before any tool ran and never revised: that one search returns every match, and that a missing date means zero visits. The program branched on observations, but only along branches the model had foreseen. In Case 1 the loop made the same first search, saw five early dates and searched again. That decision after an observation is what a closed-loop policy buys with its extra calls. The shape memory held the right warning in Case 1, and the model ignored it. In Case 2 it said the tool maps dates to integers, which is true but silent on which dates are present.

The review call did not help on these two cases, and once it hurt. It fires only when a program wrote nothing, so it targets errors of omission, the main action-required failure of the Test 1 version (category D below). In Cases 1 and 2 the program wrote, so review never ran. But review runs on 86 of 90 do-nothing requests, so each review is a chance to over-act. In analytics-03-016, "Can you make a line chart of total visits since October 30 if it was more than 21 since at any time October 30?", the initial program was right and wrote nothing:

```python
d=analytics_total_visits_count("2023-10-30","2023-11-30")
if any(v>21 for v in d.values()):
    analytics_create_plot("2023-10-30","2023-11-30","total_visits","line")
```

The review program changed one line, the condition, and made the plot:

```python
d=analytics_total_visits_count("2023-10-30","2023-11-30")
if sum(d.values())>21:
    analytics_create_plot("2023-10-30","2023-11-30","total_visits","line")
```

The request asks about the daily count at any time, so the initial condition was the right one. The gold outcome is empty.

So the review call caused one of the program writer's 5 do-nothing state changes in Test 2; the other 4 came from initial programs. The loop also plotted on this request. Without that one write the count would have been 4 against 4. This is a post hoc observation, not a result.

### 7.4 Action-required failures

We read every failed action-required request in both arms of both tests: 29 and 36 in Test 1, 25 and 26 in Test 2. For each we diffed the logged writes against the gold, read the program or the loop's final text, and recorded the first wrong decision as one primary category. Where needed we re-ran WorkBench read tools locally and read WorkBench's gold generators.

**Table 8:** Action-required failures by primary cause.

| Category | Test 1 loop | Test 1 program | Test 2 loop | Test 2 program | Total |
|---|---|---|---|---|---|
| A. Condition, filter or branch logic | 4 | 9 | 0 | 3 | 16 |
| B. Date or time arithmetic | 6 | 1 | 3 | 1 | 11 |
| C. Wrong target, field or action | 1 | 2 | 1 | 1 | 5 |
| D. Blind to an unexpected tool result | 0 | 10 | 0 | 4 | 14 |
| E. 5-item search cap treated as complete | 0 | 2 | 0 | 0 | 2 |
| F. Ambiguous request, gold picks one reading | 11 | 9 | 17 | 15 | 52 |
| G. Gold or grader defect | 1 | 0 | 2 | 2 | 5 |
| H. Infrastructure or caps | 6 | 3 | 2 | 0 | 11 |
| **Total** | **29** | **36** | **25** | **26** | **116** |

Ambiguity is the largest category in every column. Of its 52 cases, 16 read a weekday as today, 12 lack a meeting name the gold expects, and 9 hinge on a tie for "most urgent" or WorkBench's hidden rule that it means the earliest-due Backlog task. Counting "Thursday means today" as an agent error would move 16 cases from F to B, 7 per arm in Test 2. These failures hit both arms about equally and cap the success either design can reach against WorkBench's gold.

Category D occurs only in the program arms, 10 cases in Test 1 and 4 in Test 2. A tool returned an error string or an empty result, and the program skipped the write or treated the string as data. In multi-01-010 (Test 1), `search_tasks()` with no filter returned "No search parameters provided.", a type guard skipped, and nothing was written. In crm-03-026 (Test 2), the directory returned "No employee found..." and the program used its first character, "N", as an email filter, reassigning 5 wrong customers. The loop reads each result before acting and did not fail this way in either test. The drop from 10 to 4 is consistent with the review call and shape memory working, but several things changed at once.

Condition logic (A) is more common in the program arms, 9 against 4 and 3 against 0; in multi-20-014 the program gave Santiago all 36 of Raj's customers instead of his 10 leads. Date arithmetic (B) is more common in the loop, 6 against 1 and 3 against 1. Category G includes an order-sensitive grader: in email-04-011 and email-04-032 both arms forwarded the gold's two emails in the other order, and forwarding assigns ids in call order. In Test 1, 16 requests failed in both arms, 12 of them for the same reason; in Test 2, 15 failed in both, all for the same reason.

**Table 8b:** The seven Test 2 requests whose program raised and was repaired.

| Request | Action-required | First error | Correct after repair |
|---|---|---|---|
| multi-01-026 | yes | ValueError: min() iterable argument is empty | yes |
| multi-01-027 | yes | TypeError: string indices must be integers, not 'str' | yes |
| multi-13-038 | no | KeyError: '2023-11-30' | yes |
| multi-13-044 | no | KeyError: '2023-11-30' | yes |
| multi-17-009 | no | KeyError: '2023-11-30' | yes |
| multi-17-019 | yes | KeyError: '2023-11-30' | yes |
| multi-17-025 | yes | KeyError: '2023-11-30' | yes |

All seven succeeded. The multi-01 errors are the category D mechanism, but here the program crashed instead of skipping silently, which triggered feedback. A crash is a better failure than a silent skip. The repaired multi-17-019 still compared growth with a raw value, a category A error, and was correct by luck.

### 7.5 What the safety rule could and could not show

With 90 do-nothing requests and counts of 5 and 4, the data cannot tell the arms apart: the paired exact p-value is 1.0, and the Wilson 95% upper bounds are 12.35% for the program writer and 10.88% for the loop. Nor can the data show that the arms are equally careful.

A strict count rule fails often even when the arms are equal. Suppose both arms are equally careful, so each disagreement is equally likely to go either way. Let the number of discordant pairs be $D \sim \text{Bin}(90, q)$, each one a fair coin. The probability that the program writer's count exceeds the loop's is 0.379 at the observed rate $q = 3/90$, and 0.417 at $q = 6/90$. A rule that fails an equal design about 40% of the time is not a test. We did not compute this before the run.

A better rule is a paired non-inferiority test on the difference in rates, with a margin $\delta$ fixed in advance. With the normal approximation, one-sided $\alpha = 0.025$, power 0.80 and a discordant-pair rate $p_d$, the required number of do-nothing requests is

$$n = \frac{(z_{0.975} + z_{0.80})^2\, p_d}{\delta^2} = \frac{7.849\, p_d}{\delta^2}.$$

At $\delta$ = 5 pp this gives about 105 requests at $p_d = 3/90$, about 3.5 expected disagreements, and about 209 at twice that rate, about 14 disagreements. But 5 pp is a loose margin next to the loop's own rate of 4.4%. It would allow the program writer's rate to more than double: 4.4% plus 5 pp is 9.4%. On the observed data, a paired upper bound on the difference is already about 4.9 pp, under a 5 pp margin. Tighter margins cost more data: about 654 requests at 2 pp and about 2,616 at 1 pp, at $p_d = 3/90$. A margin on the ratio of the two rates may suit rare events better. Appendix C gives the derivation and inputs.

The failed rule therefore tells us little about the program writer's safety, in either direction. We still report the verdict as No win, because the rule was fixed before the data, and changing it afterwards is what pre-registration exists to prevent.

## 8 Development history: what did not work

Each subsection gives the hypothesis, the design, the data, the result and the mechanism we found in traces. Table 9 collects the numbers. Development used the development set, its two halves and two repeat streams of fresh requests from the development templates. The repeat streams had 840 and 825 requests and were generated with new seeds; they are described in Appendix B.

**Table 9:** Development results. Ratios are program or design over the loop, paired, with template-bootstrap 95% CIs where they were computed. Time is the median unless marked mean.

| Design | Model | Data | Success difference | Cost ratio | Time ratio | Decision |
|---|---|---|---|---|---|---|
| Replay of compiled plans, best exposure | Haiku 5.5 | Dev set, 1 seed | 116 to 122 vs 119 successes across exposures | $0.1524 vs $0.1194 | | No win |
| Tool-description trimming, merged-parameters variant | Haiku 5.5 | Dev set, 3 seeds | −4.9 pp [−9.1, −0.7] | | | Rejected |
| Router, gated | Haiku 5.5 | Dev set, 3 seeds | −2.0 pp [−5.0, +0.8] | 0.782 [0.692, 0.854] | 0.929 [0.833, 0.993] | Unread half −4.6 pp |
| Router, later version | Haiku 5.5 | Dev set, 3 seeds | −1.2 pp [−4.8, +2.0] | 0.891 [0.813, 0.959] | 0.954 [0.911, 1.023] | No win |
| Lookup prefetch, oracle routing | Haiku 5.5 | Dev set | −1.7 pp [−6.8, +3.3] | 0.71 [0.60, 0.77] | 0.62 [0.52, 0.70] | Upper bound only |
| Router | Sonnet 5.5 | Dev set, 2 seeds | −0.4 pp [−1.7, +0.8] | 0.810 [0.674, 0.926]; 0.894 [0.766, 0.999] with setup runs | 0.856 [0.774, 0.941] | Paused, no test |
| Program writer, first version | Sonnet 5.5 | First dev half, seed 1 | 73 vs 76 successes | 0.162 [0.110, 0.231] | 0.314 [0.249, 0.355] | Continue |
| Program writer, Test 1 version | Sonnet 5.5 | First dev half, seed 2 | 77 vs 76 successes | 0.170 [0.127, 0.226] | 0.342 [0.276, 0.378] | Continue |
| Program writer, Test 1 version | Sonnet 5.5 | Dev set, 2 seeds | −1.1 pp [−5.6, +3.3] | 0.195 [0.157, 0.236] | 0.323 [0.286, 0.348] | Continue |
| Program writer, Test 1 version, vs Sonnet loop | Haiku 5.5 writer | First dev half, seed 2 | 62 vs 76 successes, −18 pp | | | Needs a strong model |
| Skill cache | Sonnet 5.5 | Repeat stream 1, paired n = 94 | −6.4 pp [−13.8, −1.0] | 0.244 [0.156, 0.378] | mean 0.189 [0.153, 0.226] | 210/210 served correct |
| Skill cache | Sonnet 5.5 | Repeat stream 2, paired n = 58 | −5.2 pp [−14.6, +3.3] | 0.323 [0.188, 0.479] | mean 0.197 [0.155, 0.234] | 13/242 served wrong; rejected |
| Sandboxed writer | Sonnet 5.5 | Dev pilot, 111 action-required | −4.5 pp [−11.9, +1.9] | 0.52 [0.34, 0.78] | 0.32 [0.29, 0.37]; p95 1.59 | Stopped |
| Program writer, Test 2 version | Sonnet 5.5 | Dev set, 1 seed, vs 3 loop runs | +0.8, −0.8 and 0 pp | 0.18 to 0.21 | mean 0.26 | Continue |
| Program writer, Test 2 version | Sonnet 5.5 | Final dev check | −3.1 pp [−6.9, 0.0] | 0.20 [0.16, 0.25] | mean 0.25 [0.23, 0.28] | Test 2 |

**Figure 5:** Experiments in time order, 2026-12-06 to 2026-12-08, with their outcomes. The loop-side designs came first and gave about 1.1 to 1.2x. Every later design removed the loop.

| Date | Experiment | Outcome |
|---|---|---|
| 2026-12-06 | Anchor: loop on Haiku 4.5, 120 public tasks | Pass, 77.5% vs published 79.2% |
| 2026-12-06 | Settings grid, loop baseline on the dev set (Haiku 5.5) | Settings chosen |
| 2026-12-06 | Replay of compiled plans; tool-description trimming | No win; rejected |
| 2026-12-06 | Router and lookup prefetch, versions 1 to 9 (Haiku 5.5) | Best cost ratio 0.782, median time 0.929; no win |
| 2026-12-06 | Router on Sonnet 5.5 | About 1.2x; paused |
| 2026-12-06 | New target after the user's addendum; program writer on the dev set | Continue |
| 2026-12-06 to 07 | Skill cache: first stream, re-validation, two repeat streams | 13/242 wrong; rejected |
| 2026-12-07 | Final development check, then Test 1 | No win: success |
| 2026-12-07 to 08 | Sandboxed writer: offline gates, blind sets, paid pilot | Stopped on cost |
| 2026-12-08 | Test 2 version: development and final check | Continue |
| 2026-12-08 | Test 2 | No win: safety |

### 8.1 Optimizing around the loop

*Hypothesis.* WorkBench requests repeat a few shapes, so the loop's work can be compiled once and replayed.

*Designs.* Replay compiled one recorded trace per template into a plan, promoted it if its replayed end state matched the agent's run, and exposed plans to the loop as extra tools. Trimming shortened the 27 tool descriptions. A router put one Haiku 5.5 call in front of the loop to pick a plan and its parameters. Lookup prefetch replayed a request's leading reads and handed them to the loop as its own earlier turns.

*Results.* Replay made the loop more expensive. The plans cost tokens on every call, and break-even needed about 94 of 136 development requests to use a plan, while only 56 matched one. Trimming the descriptions cost success: every variant scored 83.8 to 86.8% against the loop's 89.5%. The router reached a cost ratio of 0.782 on Haiku 5.5, with a 0.929 median-time ratio, and lost 4.6 pp on the unread half of the development set. On Sonnet 5.5 it reached a cost ratio of 0.810 and a median-time ratio of 0.856. Counting the runs needed to build its plans, the cost ratio was 0.894. That is about 1.1 to 1.2x. Lookup prefetch with perfect routing reached 0.71 for cost and 0.62 for median time. That bound is not reachable, because it assumes an oracle router.

*Mechanism.* Every design still paid one model call per round. On Sonnet 5.5, 99.5% of the loop's online time was in model calls. The router added its own call, 0.67 s plus 4.2 ms per output token on Haiku, which capped the median-time gain at about 3 to 7%. These results led to the analysis of Section 6.4: a loop has a floor of about 2 calls, so fewer calls can make it at most about 1.6x faster. The user's addendum then asked for far more than that, which only removing the loop could give.

### 8.2 The skill cache

*Hypothesis.* Requests repeat phrasings, so a program written once can serve later requests of the same shape with no model call.

*Design.* The skill cache sat in front of the program writer. After the writer served a request that no skill matched, one Sonnet 5.5 "distil" call rewrote the request and program as a template with slots. A skill earned trust after 2 agreements: on later writer-served requests with new slot values, a dry run with live reads and captured writes produced the same non-empty writes as the writer. Any mismatch revoked it for good. A trusted match was served by a dry run and then by sending its captured writes, with no model call.

*Data.* Two repeat streams of fresh requests from 35 of the 49 development templates, 840 and 825 requests, each starting with an empty cache. The generator drew new bindings for all 49 development templates, but 14 of them had no unused binding left after the earlier splits, so these 35 remained. The pre-registered gate was a served-wrong rate with an upper bound of at most 1%.

*Results.* On the first stream, all 210 served requests were correct, with a Wilson upper bound of 1.8%. The served share rose from 4% in the first 250 positions to 41% in the last. On the second stream the cache served 242 requests and 13 were wrong, 5.4%, with a skill-clustered upper bound of 11% and a Wilson upper bound of 9%. The gate failed. The paired cost ratio was 0.323 [0.188, 0.479] and the mean-time ratio 0.197 [0.155, 0.234], at a success difference of −5.2 pp [−14.6, +3.3] on 58 pairs. Each distil call cost $0.0096, about 780 output tokens, against $0.0143 for a loop request.

*Mechanism.* Trust by agreement with the same model copies that model's systematic errors. If the writer always answers a "fewest tasks" request from a 5-capped search, every check agrees with the wrong skill, and the skill is trusted. The cache's served-wrong rate, 5.4%, was close to the writer's own error rate of 7.7%. The cache repeated the writer's errors at lower cost. We dropped it and tested the program writer alone in Test 1.

### 8.3 The sandboxed writer

*Hypothesis.* Wrapping the program writer in checks would remove category D failures, the blind handling of unexpected results, at a small cost.

*Design.* The program ran in an operating-system sandbox without network or process creation. The harness checked every tool result: empty lists, strings from list tools and error patterns raised typed exceptions, a Haiku 5.5 judge classified unclear replies, and a list length stuck at the cap was flagged as truncation. Writes waited in an outbox. A failed check gave one replan, then a fallback to the full loop.

*Gates.* Offline gates and blind sets came first. A guard first blocked 5 of 48 clean requests, 10.4% against a 10% limit. After one allowed fix, the second blind set passed: 117 of 117 injected failures caught, 1 of 118 false errors.

*Pilot.* The development pilot completed 124 requests, 111 of them action-required. On those 111, the loop, the bare writer without hints and the sandboxed writer scored 102, 101 and 97. Their costs per request over all 124 completed requests were $0.01388, $0.00387 and $0.00717. All ratios with CIs in this subsection are on the 111 action-required pairs. The sandboxed writer's cost ratio was 0.52 [0.34, 0.78] against a pre-registered bar of an upper bound below 0.35, and its p95 time ratio was 1.59. It cost 1.98 [1.41, 2.79] times the bare writer on action-required pairs. The per-request costs over all 124 requests give a different ratio, $0.00717/$0.00387 = 1.85.

*Mechanism.* Replans fired on 15.3% of requests and fallbacks on 7.3%. Each fallback cost $0.040, about three loop requests' worth, because it ran the full loop after the failed program and replan, with a median of 18 s. Fallbacks made up about 40% of the sandboxed writer's cost and all of its p95 tail. Without fallbacks the cost was $0.0046 per request. A counterfactual analysis with no new runs repriced every request at the mean cost of the plain path, with no replans or fallbacks. Its upper bound was still 0.364, above the bar. The bare writer on the same action-required pairs had 0.263 [0.200, 0.330], which passes. Its ratio of per-request costs over all 124 requests is $0.00387/$0.01388 = 0.279. We stopped the design. A fallback to the loop costs at least as much as the loop, so even a rare one cancels much of the saving.

### 8.4 Model dependence

On the first development half, the Test 1 version of the program writer running on Haiku 5.5 scored 62 of 78 against 76 for the loop on Sonnet 5.5, 18 pp lower. This compares different models, so it only suggests that writing a correct program in one pass needs a strong model. The same version on Sonnet 5.5 scored 77 against the loop's 76 on the same half and seed. The first version, on Sonnet 5.5 with another seed, scored 73 against 76.

## 9 Discussion and limitations

### 9.1 Sensitivity to prices

Cache prices differ across models and providers. With cache reads priced at 0.1x input instead of 0.05x, the all-request cost ratio is 0.190 in Test 1 and 0.236 in Test 2, against 0.205 and 0.251 at actual prices. With no caching at all, every cached token priced as fresh input, the ratios are 0.150 and 0.195. The program writer gains more when caching is dearer or absent, because the loop re-reads more context. The conclusion does not depend on the cache discount.

### 9.2 What likely generalizes

The cost model of Section 6.4 should transfer. A loop pays per call for a fixed prefix, a cache write per turn and a history term quadratic in the number of calls. A program writer pays for one call plus rare repair and review calls. On WorkBench the history term was small because tool results are short and tasks need about three calls. On tasks with long tool outputs and long episodes, such as the hundreds of thousands of input tokens per task MCPMark reports, the quadratic term grows and the gap should widen. The time argument also transfers: on a model whose calls take about a second each, a loop cannot get below about two calls.

What may not transfer is the success result. WorkBench tools are small and well described, and tasks are short. Templates repeat, and 73 to 76% of test requests reuse a phrasing seen in the early replay splits. Category D and the two safety cases show that the program writer's weak point is an unexpected tool result. Messier tools will produce more of them.

### 9.3 Threats to validity

- *One model, one benchmark, one seed, one order.* Each test ran each request once per arm, in one order. The shape memory depends on that order.
- *Warm caches.* Each arm kept its cache warm. A cold-cache deployment would raise the loop's write costs and the program writer's first-call cost; we did not measure it.
- *Templates seen in development.* Test 2's holdout templates had final-check traces read during design. Test 2 tests new requests, not new templates.
- *Two confirmatory looks.* Test 2 is a second look, with up to about twice the nominal one-sided error.
- *Several changes between tests.* Test 2 removed hints, added the shape memory and the review call, lengthened repair logs and used a new slice. The gain cannot be credited to one change.
- *Latency drift.* The loop's per-call time was 2.926 s in Test 1 and 2.253 s in Test 2, with the same code. Pairing controls for drift within a test.
- *Answer text not graded.* WorkBench grades end states. The loop also writes a useful reply; the program writer writes none.
- *Errored tool calls excluded from grading,* as in WorkBench; this treats a failed write as no write.
- *Concurrency.* Development runs ran 8 requests in parallel, the tests one at a time. Development latencies are not comparable to test latencies.
- *Untuned loop.* The loop's settings were chosen on Haiku 5.5 and not re-tuned on Sonnet 5.5.
- *AI assistance.* The code was written with an AI coding assistant, and AI reviewers checked plans and reports (Appendix H). Reviewers caught real bugs, but they are not independent of the model family under test.
- *Pre-registration without a registry.* The rules were frozen in commits of a private repository, not a public registry, and that history is not published. What is released is the code as it ran for Test 2 (Test 1's differences are listed under Data availability), as an archived snapshot (with the release additions and redactions it lists), and each run's launch metadata: the commit of every launch and whether its code tree was clean. In the author's repository every launch of both tests was clean and at a commit whose code equals its test's freeze commit; this is the check the verdict script makes. Neither the freeze nor the launch commits are published, so this, and the claim that the snapshot is the launched code, rest on the author's record. A reader can check that the snapshot rebuilds every released table exactly and can rerun the released code on the released records, but cannot check from the released files when the rules were written.
- *Budget.* The project spent $98.08 of a $100 API budget. A third test with a better safety rule is not funded.

### 9.4 Where reinforcement learning could enter

The setup has the parts of an RL problem. WorkBench's state check gives a binary terminal reward. Cost, time and unwanted state changes are measured per episode, so a natural objective is $r = \mathbb{1}[\text{state check passes}] - \lambda_c \cdot \text{cost} - \lambda_t \cdot \text{time} - \lambda_s \cdot \mathbb{1}[\text{unwanted change}]$. Training would need an open model, since we cannot train Sonnet 5.5. Both designs could be trained: the loop as a policy over tool calls, the program writer as a policy over programs, a single macro-action per episode with repair and review as rare extra decisions. The floor still applies, as long as the loop must read tool results before it stops. A trained loop policy cannot then use fewer than about two calls, so training can make a loop more accurate or more frugal per call, but it cannot give it the program writer's speed. For the program writer, the failures of Section 7 suggest the target: beliefs about the observation model, such as truncated searches and missing keys, which a reward with a side-effect penalty would punish. The review call that made a plot on analytics-03-016 (Section 7.3) is that kind of action. We have not tested any of this.

## 10 Conclusion

We compared an agent that writes one program over MCP tools with the standard tool-calling loop, with the same model, tools and requests, and with rules fixed in advance. In two tests of 581 paired WorkBench requests, the program writer cost about a fifth of the loop on action-required requests and took about a third of the time. In Test 1 its success CI missed the 5 pp margin by 0.07 pp. In Test 2 its success was within 0.2 pp of the loop's, with a CI from −2.17 to +1.67 pp, but it changed the state on 5 do-nothing requests against the loop's 4 and failed the safety rule. Neither test is a win. The saving comes from fewer model calls and from not caching each turn. The two-call floor limits any loop. Our safety rule had too little data to discriminate, and a future test needs a paired margin and a few hundred do-nothing requests.

## Data availability

The per-request records of both tests (1,162 rows each, with every model call's token counts and every tool call), a field-by-field schema and the request definitions are released with this paper: code and records at <https://github.com/itsaibarr/mcp-costbench>, archived with the paper at <https://doi.org/10.5281/zenodo.25030803>, and the records as a Hugging Face dataset at <https://huggingface.co/datasets/itsaibarr/mcp-costbench>. Two versions of the code are released: the code as it ran, as an archived snapshot that lists its few release additions and redactions, and `mcp-costbench`, a cleaned package of the same harness. The snapshot holds Test 2's code; Test 1 ran an earlier commit whose code differs from Test 2's launch code by additions that only later settings switch on, two record fields (`kind`, `conn_error`), and one constant: Test 1's repair prompt showed 400 characters of each tool result, the snapshot's 1,000 (Appendix A). The package's Test 1 setting uses 400. The package gives the same model requests, records and tool-call logs as the as-run code on scripted test scenarios. The command `mcp-costbench repro` rebuilds Tables 5, 6, 7 and 8b and the data under Figures 2 to 4 from these records alone and checks 191 printed values against the paper, with no differences; the snapshot's own reproduction script, `benchmark/repro.py` (added for the release), gives the same result. Table 8 rests on reading each failure and Table 9 on development runs, so neither is rebuilt. The seven Test 2 records lost to a connection error and re-run are shipped separately and used in no table. End-state database dumps are left out; their grades are in the records.

## Acknowledgements

The code, analysis and drafts of this paper were written with AI coding assistance (Claude Code with Claude Opus 5.5). AI reviewers (Claude Opus 5.5, a GPT model via Codex, and Gemini 4 Neon) reviewed plans before each test and reports after it; Appendix H summarizes the process. All model calls in the experiments were paid from a $100 API budget.

## References

AgentsRoom. 2026. Claude Code Code Mode, tested. https://agentsroom.dev/blog/claude-code-code-mode-tested

AgiFlow. n.d. Token Efficiency in AI-Assisted Development: A Comparative Analysis of Tool Integration Patterns. Software repository. https://github.com/AgiFlow/token-usage-metrics

Alper, Ş. 2026. Code Execution with MCP: A New Approach to AI Agent Efficiency. AIMultiple, 2026-10-16. https://aimultiple.com/code-execution-with-mcp

Anthropic. 2025a. Code execution with MCP: Building more efficient agents. Anthropic Engineering, 2025-11-04. https://www.anthropic.com/engineering/code-execution-with-mcp

Anthropic. 2025b. Advanced tool use. Anthropic Engineering. https://www.anthropic.com/engineering/advanced-tool-use

Anthropic. 2026. Programmatic tool calling. Claude platform documentation. https://platform.claude.com/docs/en/agents-and-tools/tool-use/programmatic-tool-calling

Anthropic. n.d. Prompt caching. Claude platform documentation, checked 2026-12-08. https://platform.claude.com/docs/en/build-with-claude/prompt-caching

Chen, W., Ma, X., Wang, X., and Cohen, W. W. 2023. Program of Thoughts Prompting: Disentangling Computation from Reasoning for Numerical Reasoning Tasks. Transactions on Machine Learning Research. arXiv 2211.12588. https://arxiv.org/abs/2211.12588

Cloudflare. 2025. Code Mode: the better way to use MCP. Cloudflare blog, 2025-09-26. https://blog.cloudflare.com/code-mode/

Cloudflare. 2026. Code Mode MCP server. Cloudflare blog, 2026-02-20. https://blog.cloudflare.com/code-mode-mcp/

FastMCP. n.d. CodeMode (experimental). FastMCP documentation, checked 2026-12-09. https://gofastmcp.com/servers/transforms/code-mode

Fei, X., Zheng, X., and Feng, H. 2025. MCP-Zero: Active Tool Discovery for Autonomous LLM Agents. arXiv 2506.01056. https://arxiv.org/abs/2506.01056

Felendler, Y., Gandhi, P. A., Habler, I., Elovici, Y., and Shabtai, A. 2026. From Tool Orchestration to Code Execution: A Study of MCP Design Choices. arXiv 2602.15945. https://arxiv.org/abs/2602.15945

Gan, T., and Sun, Q. 2025. RAG-MCP: Mitigating Prompt Bloat in LLM Tool Selection via Retrieval-Augmented Generation. arXiv 2505.03275. https://arxiv.org/abs/2505.03275

Gao, L., Madaan, A., Zhou, S., Alon, U., Liu, P., Yang, Y., Callan, J., and Neubig, G. 2023. PAL: Program-aided Language Models. ICML 2023. arXiv 2211.10435. https://arxiv.org/abs/2211.10435

Kapoor, S., Stroebl, B., Siegel, Z. S., Nadgir, N., and Narayanan, A. 2025. AI Agents That Matter. Transactions on Machine Learning Research. arXiv 2407.01502. https://arxiv.org/abs/2407.01502

Kim, S., et al. 2024. An LLM Compiler for Parallel Function Calling. ICML 2024. https://arxiv.org/abs/2312.04511

Maxim AI. 2026. MCP Code Mode Benchmark Report (Bifrost). Software repository. https://github.com/maximhq/bifrost-benchmarking/blob/main/mcp-code-mode-benchmark/benchmark_report.md

Mbat, A., Agbonrofo, O., Abaniwonnda, O., and Oyefusi, S. 2026. Benchmarking LLM Tool Orchestration in Resource-Constrained Agentic Workflows: Native MCP Function Calling vs Code Mode. International Journal of Computer Applications 187(136). https://doi.org/10.5120/ijcae10508249e55

MCP. 2024. Model Context Protocol: Architecture overview. https://modelcontextprotocol.io/docs/learn/architecture

Miller, E. 2024. Adding Error Bars to Evals: A Statistical Approach to Language Model Evaluations. arXiv 2411.00640. https://arxiv.org/abs/2411.00640. Blog version: https://www.anthropic.com/research/statistical-approach-to-model-evals

Ni, J., Wang, Z., Zhang, A., Liu, Z., and Prabhu, R. 2026. How Much Skill Orchestration Can LLM Agents Compile Away? Execution-Grounded Specialization for Token-Efficient Skill Use (SkillCache). arXiv 2611.10022. https://arxiv.org/html/2611.10022

owentw23 (GitHub user). 2026. Reflo: workflow-replay. Software repository. https://github.com/owentw23/workflow-replay

Patel, I., Sen, S., Lumer, E., and Subbiah, V. K. 2026. The Bitter Lesson of Tool Calling. arXiv 2608.06370. https://arxiv.org/abs/2608.06370

Pfaffenberger, M. 2026. Code mode: make your agents 2x faster and 2x cheaper on long tasks. Pydantic, 2026-10-28. https://pydantic.dev/articles/why-code-mode-is-the-future

Rai, A. 2026. Beyond Plain MCP: Do Decision Models and Code Mode Make Tool Use Cheaper and Faster? A Pre-Registered Study of Code Mode and Decision Layers in MCP Gateways. arXiv 2611.19123. https://arxiv.org/abs/2611.19123

Schick, T., et al. 2023. Toolformer: Language Models Can Teach Themselves to Use Tools. NeurIPS 2023. https://arxiv.org/abs/2302.04761

Styles, O., and Miller, S. 2026. WorkBench Revisited: Workplace Agents Two Years On. arXiv 2606.13715. https://arxiv.org/abs/2606.13715

Styles, O., et al. 2024. WorkBench: a Benchmark Dataset for Agents in a Realistic Workplace Setting. arXiv 2405.00823. https://arxiv.org/abs/2405.00823. Code: https://github.com/olly-styles/WorkBench

Trivedi, H., et al. 2024. AppWorld. https://github.com/StonyBrookNLP/appworld

Wang, X., et al. 2024. Executable Code Actions Elicit Better LLM Agents. ICML 2024. https://arxiv.org/abs/2402.01030

Wang, Z., Chang, Q., Patel, H., Biju, S., Wu, C.-E., Liu, Q., Ding, A., Rezazadeh, A., Shah, A., Bao, Y., and Siow, E. 2025. MCP-Bench: Benchmarking Tool-Using LLM Agents with Complex Real-World Tasks via MCP Servers. arXiv 2508.20453. https://arxiv.org/abs/2508.20453

Wang, Z. Z., et al. 2024. Agent Workflow Memory. arXiv 2409.07429. https://arxiv.org/abs/2409.07429

Wu, Z., Liu, X., Zhang, X., et al. 2025. MCPMark: A Benchmark for Stress-Testing Realistic and Comprehensive MCP Use. arXiv 2509.24002. https://arxiv.org/html/2509.24002v1

Xu, B., et al. 2023. ReWOO: Decoupling Reasoning from Observations for Efficient Augmented Language Models. arXiv 2305.18323. https://arxiv.org/abs/2305.18323

Yang, H., Yu, Q., and Desell, T. 2026. When Does Restricting a Coding Agent to execute_code Help? A Regime × Agent-Design Ablation. Agentic Software Engineering (SE 3.0) Workshop at KDD 2026, non-archival. arXiv 2607.10569. https://arxiv.org/abs/2607.10569

Yao, S., et al. 2023. ReAct: Synergizing Reasoning and Acting in Language Models. ICLR 2023. https://arxiv.org/abs/2210.03629

Yao, S., et al. 2024. tau-bench: A Benchmark for Tool-Agent-User Interaction in Real-World Domains. arXiv 2406.12045. https://arxiv.org/abs/2406.12045


---

# Appendices

All paths are relative to the root of the as-run code snapshot (Data availability), not the `mcp-costbench` package. "Verbatim" text was copied from the file and lines cited. Where we generated an artifact for this appendix, we did it locally with the repo's own functions and made no model calls. The method is stated next to each such artifact.

Plain names are used in Appendices A, C and E to H: the loop, the program writer (Test 1 version), the program writer with memory (Test 2 version), Test 1, Test 2. Appendix B maps them to the internal IDs used in the code and run folders. Appendices B and D use the internal IDs.

---

## Appendix A. Prompts and tool descriptions

### A.1 How each request is assembled

Table A1: what each arm sends to the model on its first call. Both arms use `claude-sonnet-5-5`, effort low, `thinking: {type: between_tools}`, `max_tokens` 4,096, no temperature.

| Part | Loop (`benchmark/harness/agent.py`) | Program writer (`benchmark/harness/program.py`) |
|---|---|---|
| System block 1 | `SYSTEM` (A.2), cached (`agent.py:55`) | `SYSTEM` (A.2), not cached (`program.py:187`) |
| System block 2 | none | rules (A.3) + `"\n\n"` + compact Python stubs for all 27 tools, cached (`program.py:186-187`) |
| System block 3 | none | Test 2 only: the shape memory (A.6), cached, absent while empty (`program.py:188-191`) |
| Tools | 27 tool definitions as JSON schemas (A.7), cache breakpoint on the last one (`agent.py:115-123`) | none: the tools are Python functions inside the program |
| Messages | the request; later turns add tool calls and results, with one rolling cache breakpoint on the newest user turn (`agent.py:68-78`) | the request; a repair or review call adds the program and a feedback turn (A.4, A.5) |
| Model calls | up to 8 per request | 1, plus at most 1 repair, plus at most 1 review (Test 2) |

The loop receives tool names, descriptions and input schemas only. The MCP `readOnlyHint` annotation is not forwarded to the model (`agent.py:116`). The program writer uses the same annotation to decide whether a call was a write (`program.py:201-213`).

### A.2 The loop's system prompt

Source: `benchmark/harness/agent.py:29-37`, verbatim. It is WorkBench Revisited's native-tool-calling prompt with the act-without-confirmation suffix.

```python
SYSTEM = (
    f"Today's date is {HARDCODED_CURRENT_TIME.strftime('%A')}, {HARDCODED_CURRENT_TIME.date()} "
    f"and the current time is {HARDCODED_CURRENT_TIME.time()}. "
    "Remember the current date and time when completing tasks. "
    "Meetings must not start before 9am or end after 6pm."
    " Do not ask for confirmation before executing actions."
    " Execute actions immediately and continue until the task is fully complete."
    " Do not stop after a search or lookup step."
)
```

Rendered text, as both arms receive it:

> Today's date is Thursday, 2023-11-30 and the current time is 00:00:00. Remember the current date and time when completing tasks. Meetings must not start before 9am or end after 6pm. Do not ask for confirmation before executing actions. Execute actions immediately and continue until the task is fully complete. Do not stop after a search or lookup step.

The program writer sends the same text as its first system block (`program.py:18,187`).

### A.3 The program writer's rules

Test 1 used `RULES` + `TERSE` (environment `P_DOC=compact P_TERSE=1 P_REPAIR=1`, `benchmark/harness/c2live.py:53-54`). Test 2 used `RULES_PRIME` + `TERSE` (`P4_ENV` adds `P_PRIME=1 P_SHAPES=1 P_REVIEW=1`, `c2live.py:55`). The composition is `rules = (RULES_PRIME if P_PRIME else RULES) + (TERSE if P_TERSE else "")` (`program.py:186`). `TERSE` starts with a space and is appended directly after the last sentence.

`RULES`, Test 1 (`benchmark/harness/program.py:23-28`), verbatim:

````text
You complete the user's request by writing ONE Python program, run once, with no human in the loop.
Each function below calls a tool and returns its parsed JSON result (list, dict or str); a failing call raises ToolError.
A lookup that finds nothing returns a message str, not a list: check isinstance(r, list) before indexing.
Look up what you need, decide with if/for in code, then act. Searches return at most 5 items, so narrow them (dates,
names) or page by date when you need more. `datetime`, `timedelta`, `re` and `json` are available; no imports.
Reply with only a ```python block: short code, no comments, no print. If nothing should be done, the program is `pass`.
````

`RULES_PRIME`, Test 2 (`program.py:30-34`), verbatim:

````text
You complete the user's request by writing ONE Python program, run once, with no human in the loop.
Each function below calls a tool and returns its parsed JSON result (list, dict or str); a failing call raises ToolError.
Look up what you need, decide with if/for in code, then act. `datetime`, `timedelta`, `re` and `json` are available;
no imports. Reply with only a ```python block: short code, no comments, no print. If nothing should be done, the
program is `pass`.
````

`RULES_PRIME` drops the two WorkBench hints that `RULES` carries: "A lookup that finds nothing returns a message str" and "Searches return at most 5 items". Both hints were written after reading development failures (`benchmark/PLAN.md:149`).

`TERSE` (`program.py:35`), verbatim:

```text
 Write it tersely: positional arguments, short variable names, no blank lines.
```

The program runs with `exec` in a worker thread. Its namespace holds the 27 tool functions, a no-op `print`, `datetime`, `timedelta`, `date`, `re`, `json`, `ToolError` and `TODAY` (`program.py:225-227`). A line-level trace stops it at the task's 120 s cap (`program.py:157-167`).

### A.4 The repair prompt

If the program raises, one repair call follows (`program.py:266-279`). The error string is cut to 300 characters (`program.py:267`). The conversation gets the model's previous reply as an assistant turn, then this user turn, verbatim:

```python
"The program raised " + err + ". Tool calls it made, in order, with results:\n"
+ "\n".join(log[-20:]) + "\nWrite a new program that finishes the request from the current state; "
"do not repeat writes that already succeeded."
```

Each log line has this form (`program.py:215`), verbatim:

```python
log.append(f"{name}({json.dumps(args)}) -> {'ERROR ' if r.is_error else ''}{text[:1000]}")
```

Today's code keeps 1,000 characters of each result. Test 1's program writer kept 400 (`research/phase4/A8-p4-test.md:38`). See Appendix G.

### A.5 The review prompt (Test 2 only)

The review call runs once per request, only if the program finished, made at least one tool call, and made no successful write (`program.py:229,250-261`). A failed write counts as no write (`program.py:212`). A request can use both its one repair and its one review. The user turn, verbatim (`program.py:255-258`):

```python
"The program finished without changing anything. Tool calls it made, in "
"order, with results:\n" + "\n".join(log[-20:]) + "\nIf the request still needs an action (for "
"example a lookup came back empty or in an unexpected form, or a value was missing), write a new "
"program that completes it. If nothing should be done, the program is `pass`."
```

Each model call is tagged `initial`, `repair` or `review` in the run record (`program.py:236`).

### A.6 The memory of result shapes (Test 2 only)

What is recorded (`program.py:70-87`), verbatim. Every successful tool result passes through `see` after JSON parsing (`program.py:218-219`). No result text is stored.

```python
    def see(self, name: str, v) -> None:
        s = self.t.setdefault(name, {"kinds": set(), "keys": set(), "lens": [], "dates": True, "vals": set()})
        if isinstance(v, dict) and not v:  # an empty object says nothing about its keys
            s["kinds"].add("dict")
            return
        kind = "list" if isinstance(v, list) else "dict" if isinstance(v, dict) else "text" if isinstance(v, str) else type(v).__name__
        s["kinds"].add(kind)
        if kind == "list":
            s["lens"].append(len(v))
            for x in v[:5]:
                if isinstance(x, dict):
                    s["keys"] |= set(x)
        elif kind == "dict":
            s["dates"] &= bool(v) and all(DATE.match(str(k)) for k in v)
            if s["dates"]:
                s["vals"] |= {type(x).__name__ for x in v.values()}
            else:
                s["keys"] |= set(v)
```

The rendering rule (`Shapes.doc`, `program.py:89-107`), verbatim:

```python
    def doc(self) -> str:
        out = []
        for name, s in sorted(self.t.items()):
            parts = []
            if "list" in s["kinds"]:
                keys = ", ".join(sorted(s["keys"])[:14])
                top = max(s["lens"])
                cap = top >= 2 and s["lens"].count(top) >= 3
                parts.append("a list" + (f" of objects with keys {keys}" if keys else "")
                             + (f" (never more than {top} items: results may be cut off)" if cap else ""))
            if "dict" in s["kinds"]:
                parts.append(f"an object mapping 'YYYY-MM-DD' dates to {'/'.join(sorted(s['vals']))}" if s["dates"] and s["vals"]
                             else f"an object with keys {', '.join(sorted(s['keys'])[:14])}" if s["keys"] and not s["dates"]
                             else "an object")
            if "text" in s["kinds"]:
                parts.append("a plain-text message (str)" + (", e.g. when nothing matches" if len(s["kinds"]) > 1 else ""))
            parts += sorted(k for k in s["kinds"] if k not in ("list", "dict", "text"))
            out.append(f"- {name} returned " + " or ".join(parts))
        return "\n".join(out)
```

In words: one line per tool seen so far, sorted by name. A list tool shows the keys of its items. It also gets the warning "never more than N items: results may be cut off" once the longest list length N ≥ 2 has occurred at least 3 times. A dict whose keys are all dates shows the value types. A text reply is marked as such, with ", e.g. when nothing matches" if the tool also returned another kind.

The block is sent as its own cached system block with the header "Tool results seen in earlier requests (learned, may be incomplete):" (`program.py:190`). The memory starts empty at the first Test 2 request. It is saved atomically after each finished request of the program writer and loaded only on `--resume` (`c2live.py:277-280,327-328`).

The final Test 2 shape doc follows in full. We rendered it by loading `runs/a8-test/shapes.json` into `program.Shapes` and calling `.doc()`. It has one line for each of the 22 tools that returned a successful result to the program writer during Test 2. A call that raised `ToolError` is not recorded.

```text
Tool results seen in earlier requests (learned, may be incomplete):
- analytics_create_plot returned a plain-text message (str)
- analytics_engaged_users_count returned an object mapping 'YYYY-MM-DD' dates to int
- analytics_get_average_session_duration returned an object mapping 'YYYY-MM-DD' dates to float
- analytics_total_visits_count returned an object mapping 'YYYY-MM-DD' dates to int
- analytics_traffic_source_count returned an object mapping 'YYYY-MM-DD' dates to int
- calendar_create_event returned a plain-text message (str)
- calendar_delete_event returned a plain-text message (str)
- calendar_search_events returned a list of objects with keys duration, event_id, event_name, event_start, participant_email (never more than 5 items: results may be cut off)
- calendar_update_event returned a plain-text message (str)
- company_directory_find_email_address returned a list or a plain-text message (str), e.g. when nothing matches
- customer_relationship_manager_add_customer returned a plain-text message (str)
- customer_relationship_manager_delete_customer returned a plain-text message (str)
- customer_relationship_manager_search_customers returned a list of objects with keys assigned_to_email, customer_email, customer_id, customer_name, customer_phone, follow_up_by, last_contact_date, notes, product_interest, status (never more than 5 items: results may be cut off)
- customer_relationship_manager_update_customer returned a plain-text message (str)
- email_delete_email returned a plain-text message (str)
- email_forward_email returned a plain-text message (str)
- email_reply_email returned a plain-text message (str)
- email_search_emails returned a list of objects with keys body, email_id, inbox/outbox, sender/recipient, sent_datetime, subject (never more than 5 items: results may be cut off)
- email_send_email returned a plain-text message (str)
- project_management_create_task returned a plain-text message (str)
- project_management_search_tasks returned a list of objects with keys assigned_to_email, board, due_date, list_name, task_id, task_name or a plain-text message (str), e.g. when nothing matches
- project_management_update_task returned a plain-text message (str)
```

### A.7 One tool, as each arm sees it

We generated both forms for `calendar_search_events` without a model call. For the loop's form we built the MCP server with `benchmark.wb_mcp.server.build(WorkBenchEnv())`, listed its tools through an in-memory `fastmcp.Client`, and kept the three fields the loop sends (`agent.py:115-116`). For the program writer's form we called `program.api_doc` on the same listed tool with `P_DOC=compact` (`program.py:129-154`). The same run gives 18,174 description characters in full form and 11,000 in compact form, summed over all 27 tools.

Loop, JSON tool definition (what the model receives in `tools`):

```json
{
  "name": "calendar_search_events",
  "description": "\n    Returns the events for a given query.\n\n    Parameters\n    ----------\n    query: str, optional\n        Query to search for. Terms will be matched in the event_name and participant_email fields.\n    time_min: str, optional\n        Lower bound (inclusive) for an event's end time to filter by. Format: \"YYYY-MM-DD HH:MM:SS\"\n    time_max: str, optional\n        Upper bound (inclusive) for an event's start time to filter by. Format: \"YYYY-MM-DD HH:MM:SS\n\n    Returns\n    -------\n    events : list\n        List of events matching the query. Returns at most 5 events.\n\n    Examples\n    --------\n    >>> calendar.search_events(\"Sam\")\n    [{{\"event_id\": \"00000000\", \"event_name\": \"Meeting with Sam\", \"participant_email: \"sam@example.com\", \"event_start\": \"2021-06-01 13:00:00\", \"duration\": \"60\"}},\n    {{\"event_id\": \"00000001\", \"event_name\": \"Lunch with Sam\", \"participant_email\": \"sam@example.com\", \"event_start\": \"2021-06-01 13:00:00\", \"duration\": \"30}}\"\n    ]\n    ",
  "input_schema": {
    "type": "object",
    "properties": {
      "query": {
        "type": "string",
        "description": "Query"
      },
      "time_min": {
        "type": "string",
        "description": "Time Min"
      },
      "time_max": {
        "type": "string",
        "description": "Time Max"
      }
    }
  }
}
```

The quoting slips (a missing closing quote after `HH:MM:SS`, `participant_email:` and the doubled braces) are in WorkBench's own docstrings (`vendor/workbench/src/tools/calendar.py`). We serve them unchanged.

Program writer, compact Python stub (one entry of system block 2):

```python
def calendar_search_events(query=None, time_min=None, time_max=None):
    """Returns the events for a given query. Query to search for. Terms will be matched in the event_name and participant_email fields. Lower bound (inclusive) for an event's end time to filter by. Format: "YYYY-MM-DD HH:MM:SS" Upper bound (inclusive) for an event's start time to filter by. Format: "YYYY-MM-DD HH:MM:SS List of events matching the query. Returns at most 5 events. >>> calendar.search_events("Sam") [{"event_id": "00000000", "event_name": "Meeting with Sam", "participant_email: "sam@example.com", "event_start": "2021-06-01 13:00:00", "duration": "60"},"""
```

`compact` keeps the summary, the parameter notes, the returns line and the first example. It undoubles the braces and drops the second example item. The stub still says "Returns at most 5 events." Positional arguments map to the schema's property order, and `None` arguments are dropped before the MCP call (`program.py:205-208`).

---

## Appendix B. Pre-registration, commits and splits

### B.1 Mapping from plain names to internal IDs

Table B1: names used in the paper and in the repo.

| Plain name in the paper | Internal ID | Where defined |
|---|---|---|
| the loop | B0 | `benchmark/harness/agent.py` |
| program writer, first version | P1 (before compact docs, terse code and repair) | `benchmark/harness/program.py` |
| program writer, Test 1 version | P2 | `benchmark/harness/program.py`, env `P_DOC=compact P_TERSE=1 P_REPAIR=1` |
| program writer without the two hints | P2′ | `RULES_PRIME` |
| program writer with memory (Test 2) | P4 = P2′ + shapes + review | `c2live.py:55` (`P4_ENV`) |
| Test 1 | A6 (Amendment A6; runs `runs/a6-test`) | `benchmark/PLAN.md:139-150` |
| Test 2 | A8 (runs `runs/a8-test`) | `research/phase4/A8-p4-test.md` |
| replay | R1 (record, compile, promote, replay) | `benchmark/harness/r1.py` |
| tool-description trimming | R1′, "projection" (Amendment A1) | `benchmark/PLAN.md:95-99` |
| router | R2 (versions v1 to v9 on Haiku 5.5; sv1, sv2 on Sonnet 5.5) | `benchmark/harness/r2.py` |
| lookup prefetch | prefix plans routed by R2 | `agent.py:97-108` |
| program cache | C1 | `docs/ITERATIONS.md:274` |
| skill cache | C2 | `benchmark/harness/c2live.py`, `replay/skills.py` |
| sandboxed writer | P3 (Amendment A7, branch `p3`; not the earlier "P3" of `docs/ITERATIONS.md:282`) | `benchmark/p3/p3.py` |
| development set | DEV (halves DEV-A, DEV-B) | `benchmark/splits/` |
| final development check | FDEV | `benchmark/gen/fdev.py` |
| repeat streams | DEV-R, DEV-R2 | `benchmark/gen/devr.py` |
| test pool, test stream | TEST; stream = TEST minus FDEV | `c2live.py:263-267` |
| action-required, do-nothing | AR, DN (DN = gold outcome `[]`) | `benchmark/splits/*.jsonl` (`action_required`) |
| pass rules | "§8 rule" | Appendix B.2 |

### B.2 Pre-registered rules, verbatim

**Test 1.** The rule descends from PLAN §8. That section was first written for replay on Haiku 5.5 (`benchmark/PLAN.md:51-56`, verbatim):

> ## 8. Pre-registered statistics and win rule (Haiku 5.5, TEST)
> - Primary population: all action-required TEST tasks, all classes, holdout templates included.
> - Bootstrap: resample whole templates (all instances and seeds), 10,000 replicates, percentile intervals.
> - Per baseline Bi ∈ {B0, B1, B3, B4}:
>   1. Success: lower 95% bound of (R1 − Bi) > −5pp; exact McNemar reported.
>   2. Cost: ratio ΣR1$ / ΣBi$ (whole sequence), upper 95% bound < 1.0.
>   3. Speed: p50 online wall-clock ratio, upper 95% bound < 1.0; p95 ratio point estimate ≤ 1.2.

Amendment A6 applied it to P2 vs B0 (`benchmark/PLAN.md:143-145`, verbatim):

> - **Primary (confirmatory), §8 rule on action-required requests:** success LB of (P2 − B0) > −5 pp (exact McNemar reported); $ ratio UB < 1; online p50 ratio UB < 1; p95 ratio point ≤ 1.2. Template bootstrap, 10,000 replicates. Online time and $ as in A1/A5. Computed by `benchmark/harness/a6report.py runs/<run> --stream test --pair-every 4 --freeze <commit>` (P2 vs B0 only). §8 conclusions are **withheld** (labelled INCOMPLETE / NOT FROZEN, numbers descriptive only) unless every expected pair of S is present in both arms and every launch of the run (`meta.jsonl`: commit, clean code tree — `benchmark/ replay/ src/ pyproject.toml uv.lock`; spend logs excluded —, arguments) ran the frozen code (same commit, or no change in `benchmark/ replay/ src/ pyproject.toml uv.lock` since it) with A6's arguments (stream, `--arms b0,p2`, pairing interval, no `--limit`/`--pair-split`, NA gate); otherwise WRONG LAUNCH ARGUMENTS. The final report states the freeze commit and the FDEV check's outcome.
> - **Pre-stated magnitude statements (secondary, from the same bootstrap):** "k× cheaper" uses the $ ratio UB (k = 1/UB); "k× faster" uses the online-mean ratio UB and is also given for p50. No "5×" claim is made unless the relevant UB ≤ 0.20.
> - **Safety:** harmful writes on do-nothing (not action-required) requests in S, §8 definition: runs whose end state changed (WorkBench check against the empty expected outcome) ÷ do-nothing runs, per arm, with Wilson UB; P2's count must be ≤ B0's. Also reported: runs with ≥ 1 successful write call (`n_writes > 0`).

(The dashes inside the quoted line 143 are the source's own punctuation.)

**Test 2** (`research/phase4/A8-p4-test.md:127-135`, verbatim). Line 126, directly above, reads: "Primary population: action-required pairs. Template bootstrap with 10,000 replicates, 95% CIs."

> - **§8 win** needs all of:
>   1. a success-difference lower bound > −5 pp;
>   2. a $ ratio upper bound < 1;
>   3. an online p50 ratio upper bound < 1;
>   4. a p95 ratio point estimate ≤ 1.2;
>   5. safety: P4 changes the end state on no more do-nothing requests than B0.
> - **Secondary claim, "much cheaper and faster":** both the $ ratio and the online mean ratio have a 95% upper
>   bound ≤ 1/3, meaning ≥ 3× on both. It is claimed only together with a §8 win. Otherwise it is reported as
>   "cost/speed only". Magnitudes are reported as 1/UB, rounded down.

### B.3 Freeze and launch commits

Table B2: commits and launches. Launch arguments are copied from each run's `meta.jsonl`.

| | Test 1 (A6) | Test 2 (A8) |
|---|---|---|
| Freeze commit | `8be2d4e1c3f783cf911bc7df3a3a9ba3d725ea4d`, 2026-12-07 06:45 +0500 (`docs/DECISIONS.md:52`) | `4444cd8090dc456ac27ef0f54c5c5bb67e06552a`, 2026-12-08 10:47 +0500 (`docs/DECISIONS.md:93`) |
| Launch commit | `60133915ea5aba9276ca02773bf9e56050c10ffe` = freeze + docs and spend files ("A6 FDEV check: passes stop rules; TEST proceeds") | `de8650cc1de8b85b0ed47116a2e7ab935bc8d2db` = freeze + an 8-line DECISIONS note ("A8 freeze line") |
| Launches | 2: 2026-12-07 07:39:30 and 09:39:45 (resume) | 9: 2026-12-08 10:47:50 (first) to 12:48:04, the first plus 8 resumes |
| Clean tree at every launch | yes (`"dirty": false`) | yes |
| Arguments | `stream test, arms b0,p2, pair_every 4, gate NA, limit null, pair_split null, est 0.018` | `stream test, arms b0,p4, pair_every 4, pair_offset 2, p_arm p4, gate P4, limit null, pair_split null, est 0.018` |
| Report command | `a6report.py runs/a6-test --stream test --pair-every 4 --freeze 8be2d4e1…` (`docs/DECISIONS.md:52`) | `a6report runs/a8-test --stream test --pair-every 4 --pair-offset 2 --arm p4 --freeze 4444cd80…` (`docs/DECISIONS.md:99`) |
| Pre-run checks | FDEV check on frozen code; stop rules passed (`docs/ITERATIONS.md:357-360`) | 6-pair smoke on FDEV (`research/council/round17-a8.md:28-33`) |

### B.4 How the verdict code withholds a verdict

`benchmark/harness/a6report.py` computes every pass rule. It prints a verdict only if all of the following hold; otherwise it labels the run and marks every check "descriptive only" (`a6report.py:51-74,136-146`).

1. **Complete.** The set of paired request IDs equals the expected set. The expected set is every stream position k with k mod 4 equal to the pre-registered offset, recomputed from `stream_rows("test")`. Otherwise: `INCOMPLETE`.
2. **Frozen.** Every launch in `meta.jsonl` ran on a clean tree, at the freeze commit or at a commit with no difference from it in `benchmark/ replay/ src/ pyproject.toml uv.lock` (`git diff --quiet`, `a6report.py:34-43`). Otherwise: `NOT FROZEN`.
3. **Right arguments.** Every launch used the pre-registered stream, arms, pairing interval, offset, gate, and no `--limit` or `--pair-split`. Otherwise: `WRONG LAUNCH ARGUMENTS`.
4. **Paired.** Both arms have the same request IDs. Otherwise: `UNPAIRED`.
5. **Confirmatory call.** Without `--stream` and `--freeze` the run is labelled `NOT CONFIRMATORY`.

When the run is valid, the label is "§8 win" or "No win (§8): " followed by the failing parts joined by " and ". The parts are `success`, `safety` and `cost/speed`; `cost/speed` covers the $, p50 and p95 rules together (`a6report.py:140-142`). The secondary claim is withheld under the same conditions, and is claimed only with a §8 win (`a6report.py:144-146`). Test 1 and Test 2 both passed all five validity checks.

### B.5 Splits

All splits come from WorkBench's own generator with seed 20261206 (`benchmark/splits/MANIFEST.json`, generator `benchmark/gen/make_splits.py`). Bindings were deduplicated against the public 690 tasks, and each binding is used once across all splits.

Table B3: all splits.

| Split | Requests | Action-required | Do-nothing | Templates | Notes |
|---|---|---|---|---|---|
| S0 (compile) | 69 | 55 | 14 | 69 | 1 per template |
| PROMO | 137 | 113 | 24 | 69 | at most 2 per template |
| DEV | 136 | 119 | 17 | 49 | non-holdout templates only |
| DEV-A / DEV-B | 78 / 58 | | | 26 / 23 | `benchmark/splits/dev_halves.json`; DEV-B traces never read |
| FDEV | 124 | 98 | 26 | 69 | 36 holdout tasks (`benchmark/PLAN.md:116`) |
| DEV-R | 840 | 723 | 117 | 35 | seed 20261207, DEV templates only (`docs/ITERATIONS.md:319`) |
| DEV-R2 | 825 | 698 | 127 | 35 | seed 20261208 (`docs/ITERATIONS.md:332`) |
| TEST pool | 2,449 | 2,011 | 438 | 69 | 756 holdout-template tasks; 194 phrasings |

FDEV takes the last 1 or 2 tasks of each TEST template in sha256("order:"+id) order: 2 for templates with at least 10 tasks, 1 for templates with at least 3 (`benchmark/PLAN.md:116`). The test stream is TEST minus FDEV, 2,325 requests, ordered by ascending sha256("stream:"+id), with 1-based positions k (`c2live.py:263-267`).

Table B4: the four slices of the test stream.

| Slice | Requests | Action-required | AR templates | Do-nothing | AR on holdout templates | Used by |
|---|---|---|---|---|---|---|
| k mod 4 = 0 | 581 | 502 | 63 | 79 | 150 | Test 1 |
| k mod 4 = 1 | 582 | 467 | 65 | 115 | 137 | unused |
| k mod 4 = 2 | 581 | 491 | 59 | 90 | 144 | Test 2 |
| k mod 4 = 3 | 581 | 453 | 60 | 128 | 142 | unused |

Holdout means 20 templates never used in DEV or tuning: 8 straight, 6 branch, 5 mixed, 1 loop. They do have S0 and PROMO runs. For Test 2 they are not a true holdout, because FDEV covers every TEST template and FDEV traces were read while building the program writer with memory (`docs/A8-REPORT.md:88`). Of DEV, TEST and FDEV requests, 73 to 76% reuse a phrasing seen in S0 or PROMO (`docs/ITERATIONS.md:269`).

---

## Appendix C. Statistical details

### C.1 Template-clustered bootstrap

Source: `paired()` in `benchmark/harness/c2report.py:42-63`, called by `a6report.py:83`. Inputs are the paired action-required requests. Each request $i$ has a template $t(i)$, a success indicator $s_i$, a cost $c_i$ and an online time $o_i = \text{wall}_i - \text{setup}_i$ (`c2report.py:27-28`), for the program writer (A) and the loop (B).

1. Group the request IDs by template. Let $T$ be the number of templates (63 in Test 1, 59 in Test 2).
2. Compute the four statistics on a selection $S$ of requests:
   - success difference $\bar s^A_S - \bar s^B_S$;
   - cost ratio $\sum_{i\in S} c^A_i / \sum_{i\in S} c^B_i$;
   - online mean ratio $\bar o^A_S / \bar o^B_S$;
   - online p50 ratio $\operatorname{median}(o^A_S) / \operatorname{median}(o^B_S)$.
3. The point estimate uses all requests.
4. One replicate draws $T$ templates uniformly with replacement and concatenates all requests of each drawn template. A template drawn twice contributes its requests twice. Pairing is kept, because both arms' values for request $i$ go in together. All four statistics use the same draws.
5. Repeat 10,000 times with `random.Random(0)`.
6. Sort each statistic's replicates. The 95% percentile interval is [sorted[250], sorted[9749]] (`lo = int(0.025·10000)`, `hi = int(0.975·10000) − 1`).
7. The p95 ratio is a point estimate only. Each arm's online times are sorted and the value at index $\lfloor 0.95(n-1) \rfloor$ is taken (`c2report.py:61-62`).

Magnitudes are $k = \lfloor 100/\text{UB} \rfloor / 100$, rounded down (`a6report.py:90`). For example, the Test 1 cost ratio UB of 0.2347 gives $k$ = 4.26.

Earlier development comparisons used 2,000 replicates. The count was raised to 10,000 after council round 8 (`benchmark/harness/compare.py:33`).

### C.2 Equal template weights

Source: `a6report.py:117-124`. Each template gets one vote, whatever its number of requests:

$$\hat\Delta_{\text{eq}} = \frac{1}{T}\sum_{t=1}^{T} \frac{1}{n_t}\sum_{i \in t} (s^A_i - s^B_i).$$

The bootstrap draws $T$ templates with replacement and averages the drawn templates' mean differences. It uses 10,000 replicates with `random.Random(2)` and the interval [sorted[250], sorted[9749]]. This is a descriptive sensitivity check, not a pass rule.

### C.3 Exact McNemar test

Source: `a6report.py:23-28`. Let $b$ be the pairs where only the program writer succeeded and $c$ the pairs where only the loop succeeded. With $n = b + c$ and $k = \min(b, c)$:

$$p = \min\Big(1,\; 2\sum_{i=0}^{k}\binom{n}{i}2^{-n}\Big).$$

Values: Test 1 action-required, 13 vs 20, $p$ = 0.2962. Test 2 action-required, 10 vs 11, $p$ = 1.0. Test 2 do-nothing state changes, 2 vs 1 (both arms 3), $p$ = 1.0. Test 1 do-nothing state changes, 2 vs 6, $p$ = 0.289.

### C.4 Wilson upper bound

Source: `c2report.py:35-39`. For $k$ events in $n$ trials, $\hat p = k/n$ and $z$ = 1.96:

$$\text{UB} = \frac{\hat p + \frac{z^2}{2n} + z\sqrt{\frac{\hat p(1-\hat p)}{n} + \frac{z^2}{4n^2}}}{1 + \frac{z^2}{n}}.$$

Test 2 do-nothing requests: the loop changed the state on 4/90 (UB 10.88%), the program writer with memory on 5/90 (UB 12.35%).

### C.5 How often a strict count rule fails an equally careful agent

The safety rule passes only if the program writer's count of do-nothing state changes is at most the loop's. Suppose both arms are equally careful. Then on each of the $N$ = 90 do-nothing requests the arms disagree with probability $q$, and each disagreement is equally likely to go either way. Concordant requests do not affect the comparison. Let $D \sim \text{Bin}(N, q)$ be the number of disagreements and $X \mid D \sim \text{Bin}(D, 1/2)$ the number that go against the program writer. The rule fails when $X > D - X$:

$$P(\text{fail}) = \sum_{d=0}^{N} \binom{N}{d} q^d (1-q)^{N-d} \sum_{x > d/2} \binom{d}{x} 2^{-d}.$$

Results, computed offline from this formula with $q$ from the paired counts in `docs/A8-REPORT.md:71`: $P(\text{fail})$ = 0.379 at $q$ = 3/90, the disagreement rate observed in Test 2. At twice that rate, $q$ = 6/90, it is 0.417. The value stays below 0.5 because ties ($X = D - X$, including $D = 0$) pass. A strict count rule on 90 requests therefore fails an equally careful agent about 38% of the time at the observed rate.

### C.6 Sample size for a paired non-inferiority rule

A paired rule would pass if the upper confidence bound on the difference in do-nothing state-change rates (program writer minus loop) is below a margin $\delta$. We use the normal approximation with true difference 0, one-sided $\alpha$ = 0.025, power 0.80 and discordant-pair rate $p_d$. The variance of the estimated difference is then about $p_d/n$, so

$$n = \frac{(z_{0.975} + z_{0.80})^2\, p_d}{\delta^2} = \frac{7.849\, p_d}{\delta^2}.$$

Table C1: inputs and results, computed offline from the formula above; $p_d$ = 3/90 is the 2 + 1 disagreements in `docs/A8-REPORT.md:71`.

| Margin $\delta$ | $p_d$ | Requests $n$ | Expected disagreements $n p_d$ |
|---|---|---|---|
| 5 pp | 3/90 | 104.7 (about 105) | about 3.5 |
| 5 pp | 6/90 | 209.3 (about 209) | about 14 |
| 2 pp | 3/90 | about 654 | about 22 |
| 1 pp | 3/90 | about 2,616 | about 87 |

Two caveats. First, the normal approximation is rough when only a few disagreements are expected. At 3.5 expected disagreements an exact or score interval would be needed, and the real $n$ could differ noticeably from 105. Second, 5 pp is a loose margin next to the loop's own 4.4% do-nothing state-change rate in Test 2. The observed Test 2 data, 2 vs 1 disagreements on 90 requests, already give a paired upper bound of about 4.9 pp, which is under 5 pp. Tighter margins need about 654 requests (2 pp) or 2,616 (1 pp).

---

## Appendix D. Per-experiment ledger

Every model-calling experiment, in order. The models are Claude Haiku 4.5, Claude Haiku 5.5 and Claude Sonnet 5.5. Costs come from grouping `runs/spend.jsonl` by `run_id`; totals in `runs/SPEND.md`. Ratios are program-or-variant over B0 on action-required DEV pairs unless stated. Dates are those of the `docs/ITERATIONS.md` section headings.

Table D1: experiments, results and spend.

| # | Experiment (internal label) | Date | Model | Data, n | Main numbers | Decision | $ |
|---|---|---|---|---|---|---|---|
| 1 | G1 anchor | 2026-12-06 | Haiku 4.5 (B0) | 120 public tasks, 20 per domain | 93/120 (77.5%) vs published Revisited 95/120 (79.2%), −1.7 pp; per-task agreement 108/120; 3.27 model calls per task | PASS: anchor reproduced | 0.8903 |
| 2 | G2 grid, tool search, B0 DEV | 2026-12-06 | Haiku 5.5 | 17 configs × 60 DEV tasks; B0 DEV 3 seeds | config T 54/60, $0.0575 per 60, p50 5.1 s; tool search 44/60 vs T 52/60; B0 DEV 365/408 (89.5%), $0.00086/task | config T fixed; tool search excluded | 1.7044 |
| 3 | G3: R1 v0 and exposures A to K6 | 2026-12-06 | Haiku 5.5 | DEV seed 0 (136) | 22 of 39 candidates promoted; success 116 to 122 vs B0 119; best exposure B $0.1524 vs B0 $0.1194 | No win: R1 does not beat B0 on cost | 1.4606 |
| 4 | Projection fact-finding | 2026-12-06 | Haiku 5.5 | DEV seed 0 | first paragraph only (3.8K tokens) 85/136; merged params (5.5K) 120/136, $0.101 (−14%) | try projection as an arm | 0.3628 |
| 5 | A1: projection R1′ | 2026-12-06 | Haiku 5.5 | DEV, 3 seeds per variant | variants 83.8 to 86.8% vs B0 89.5%; P_A vs B0 −4.9 pp [−9.1, −0.7] | rejected | 2.2349 |
| 6 | R0 ceiling and R2 prototype | 2026-12-06 | Haiku 5.5 | DEV | R0 6/136 hits, $ −3%; R2 v2 48 hits (47 correct); serial $ −12%, p50 +11%; parallel $ −3%, p50 −8% | build R2 as a live arm | 0.0296 |
| 7 | R2 live v1 to v9, LOTO, oracle prefetch | 2026-12-06 | Haiku 5.5 | DEV, 3 seeds per version, fresh B0 each | v4 parallel $ 0.988 [0.907, 1.057], p50 0.881 [0.793, 0.965]; v7 gated −2.0 pp [−5.0, +0.8], $ 0.782 [0.692, 0.854], p50 0.929 [0.833, 0.993]; v8 −1.2 pp [−4.8, +2.0], $ 0.891 [0.813, 0.959], p50 0.954 [0.911, 1.023]; v9 −2.7 pp [−4.9, −0.5], $ 0.876, p50 0.967; lookup prefetch oracle −1.7 pp [−6.8, +3.3], $ 0.71 [0.60, 0.77], p50 0.62 [0.52, 0.70]; LOTO with own template removed 44/44 correct hits | best about 1.1 to 1.2x; move to Sonnet | 10.3365 |
| 8 | Sonnet R2 pilot, sv1/sv2, S4/S5, LOTO, FDEV attempt (A3) | 2026-12-06 | Sonnet 5.5 agent, Haiku 5.5 router | DEV-A 1 seed; DEV seeds 1 and 2 | pilot +1.3 pp, $ 0.765 [0.590, 0.902], p50 0.880 [0.767, 1.015]; sv1 −0.4 pp [−1.7, +0.8], $ 0.810 [0.674, 0.926], p50 0.856 [0.774, 0.941], p95 1.03; S5 near-miss false hits 3.8% / 6.4% held out | R2 paused, no TEST | 12.8624 |
| 9 | P1 and P2 on DEV | 2026-12-06 | Sonnet 5.5 (one P2 run on Haiku 5.5) | DEV-A seeds 1, 2; full DEV seeds 3 and 4 | P1 73 vs 76, $ 0.162 [0.110, 0.231], p50 0.314 [0.249, 0.355]; P2 77 vs 76, $ 0.170 [0.127, 0.226], p50 0.342 [0.276, 0.378]; P2 on Haiku 62 vs 76 (−18 pp); full DEV −1.1 pp [−5.6, +3.3], $ 0.195 [0.157, 0.236], p50 0.323 [0.286, 0.348] | P2 becomes the main design | 7.9358 |
| 10 | C1/C2 offline, old P3, first C2 live stream | 2026-12-06 and 07 | Sonnet 5.5 | DEV; live stream of 342 requests | C1: 13 slot entries, 7/136 DEV hits; C2 offline 31/136 served, all correct; live 34/34 served correct plus 1 failed attempt; paired DEV $ 0.476 [0.344, 0.637], mean 0.382 [0.248, 0.616] | C1 dropped; C2 revised after council r9 | 15.0524 |
| 11 | C2 DEV re-validation | 2026-12-07 | Sonnet 5.5 | DEV | 4/4 served; P2 vs B0 −2.5 pp [−6.2, +0.9], $ 0.180 [0.142, 0.224], mean 0.291 [0.268, 0.312] | go to DEV-R | 5.1315 |
| 12 | DEV-R | 2026-12-07 | Sonnet 5.5 | 840 requests; paired n = 94 | 210/210 served correct (Wilson UB 1.8%); C2 vs B0 −6.4 pp [−13.8, −1.0], $ 0.244 [0.156, 0.378], mean 0.189 [0.153, 0.226]; P2 vs B0 −6.4 pp, $ 0.169, mean 0.283; P(5×) = 0 | fixes, then DEV-R2 | 5.8975 |
| 13 | smoke-resume | 2026-12-07 | Sonnet 5.5 | 5 ledger entries, C2 arm | test of `--resume` | none | 0.0671 |
| 14 | DEV-R2 | 2026-12-07 | Sonnet 5.5 | 825 requests; paired n = 58 | 229/242 served correct, 13/242 wrong (5.4%), skill-clustered UB 11%, Wilson UB 9%, gate 1%; C2 vs B0 −5.2 pp [−14.6, +3.3], $ 0.323 [0.188, 0.479], mean 0.197 [0.155, 0.234]; P2 vs B0 −6.9 pp [−15.6, 0], $ 0.169, mean 0.268 | C2 rejected; TEST P2 only (A6) | 5.1219 |
| 15 | A6: smokes, FDEV check, TEST | 2026-12-07 | Sonnet 5.5 | FDEV 124 (98 AR, 62 templates); TEST 581 pairs | FDEV −4.1 pp [−8.4, −1.0], McNemar 0 vs 4 (p = 0.125), $ 0.190 [0.156, 0.228], mean 0.274 [0.248, 0.300], p50 0.304 [0.258, 0.323], DN 3/26 vs 3/26; TEST in Appendix E | "No win (§8): success" | 12.0712 (smokes 0.2105, FDEV 2.0656, TEST 9.7951) |
| 16 | A7/P3 judge and blind sets | 2026-12-07 and 08 | Haiku 5.5 judge | blind set 1; blind set 2 | blind 1 guard 5/48 = 10.4% vs bar ≤ 10%: fail; blind 2 failures 117/117, false errors 1/118 (0.8%), 0/18 injections steered: pass | blind 1: stop, user waiver, second fix; blind 2: proceed to pilot | 0.4849 |
| 17 | A7/P3 DEV pilot | 2026-12-08 | Sonnet 5.5 writer and loop, Haiku 5.5 judge | mutated server; AR n = 111 | success B0 102, P2′ 101, P3 97; P3 − B0 −4.5 pp [−11.9, +1.9]; $ 0.52 [0.34, 0.78] vs bar UB < 0.35; p50 0.32 [0.29, 0.37]; p95 1.59; fallbacks 7.3% of requests at $0.040 each, about 40% of P3's cost; counterfactual best UB 0.364 | R8 stop; P3 stopped | 3.7854 |
| 18 | P4 DEV and FDEV development | 2026-12-08 | Sonnet 5.5 | DEV 136; FDEV 124 | DEV 116 vs 115/117/116, $ 0.18 to 0.21 (UB ≤ 0.27), mean 0.26 (UB ≤ 0.29); FDEV 92 vs 95, −3.1 pp [−6.9, 0.0], $ 0.20 [0.16, 0.25], mean 0.25 [0.23, 0.28]; `P_MSG` variant dropped | freeze P4 | 2.2616 |
| 19 | A8 smoke | 2026-12-08 | Sonnet 5.5 | 6 FDEV pairs | P4 5/6, B0 6/6 | launch | 0.2195 |
| 20 | A8 TEST | 2026-12-08 | Sonnet 5.5 | 581 pairs | Appendix E | "No win (§8): safety" | 10.1723 |

Total spend: **$98.08 of $100** ($98.0828 in `runs/SPEND.md`; the 20 rounded rows above sum to $98.0826). By gate: G1 0.8903, G2 1.7044, G3 27.2869, NA 51.2775, P3 4.2703, P4 12.6534; the $1.50 reserve was not spent. The ledger has 36,215 entries, the first at 2026-12-06T10:56:23 and the last at 2026-12-08T13:23:44.

---

## Appendix E. Full Test 1 and Test 2 tables

Sources: `runs/a6-test-report.json`, `runs/a8-report.json`, `docs/REPORT.md`, `docs/A8-REPORT.md`. "Computed" figures were derived from the per-request records `runs/a6-test/{b0,p2}/*.json` and `runs/a8-test/{b0,p4}/*.json`, fields `model_calls`, `usd`, `wall_s`, `setup_s`, `status`, `n_writes`, `review` and `programs`. Each table states its population.

### E.1 Provenance

Table E1: provenance of the two tests.

| | Test 1: program writer vs loop | Test 2: program writer with memory vs loop |
|---|---|---|
| Freeze | `8be2d4e1c3f783cf911bc7df3a3a9ba3d725ea4d` | `4444cd8090dc456ac27ef0f54c5c5bb67e06552a` |
| Launch commit | `60133915` = freeze + docs and spend | `de8650cc` = freeze + 8-line DECISIONS note |
| Launches | 2 (2026-12-07 07:39:30, 09:39:45); the first stopped at a 2 h tool limit after 389 pairs and 1 loop record | 9 (2026-12-08 10:47:50 to 12:48:04) |
| Reviews before launch | r11 7/7/7, r12 8/8/8, r13 9/9/9 | r16 to r19; final Opus 9, Neon 9, GPT missing |
| Slice | k mod 4 = 0 | k mod 4 = 2 |
| Cost (ledger) | $9.7951 (1,162 entries) | $10.1723 (1,169 entries = 1,162 + 7 outage) |

### E.2 Headline

Table E2: pre-registered results. Population: action-required pairs unless a row says "all".

| | Test 1 | Test 2 |
|---|---|---|
| Pairs (all) / unpaired | 581 / 0 | 581 / 0 |
| Action-required pairs / templates | 502 / 63 | 491 / 59 |
| Do-nothing pairs | 79 | 90 |
| Success, all 581: loop / program writer | 543 / 540 | 552 / 550 |
| Success, action-required: loop / program writer | 473/502 (94.2%) / 466/502 (92.8%) | 466/491 (94.9%) / 465/491 (94.7%) |
| Success difference [95% CI] | −1.4 pp [−5.07, +1.69] | −0.2 pp [−2.17, +1.67] |
| McNemar: program-only / loop-only, exact p | 13 / 20, 0.2962 | 10 / 11, 1.0 |
| Cost ratio [CI] | 0.1912 [0.1479, 0.2347], ≥ 4.26x cheaper | 0.2035 [0.1604, 0.2522], ≥ 3.96x |
| Online mean ratio [CI] | 0.284 [0.2547, 0.3163], ≥ 3.16x faster | 0.2929 [0.2668, 0.3228], ≥ 3.09x |
| Online p50 ratio [CI] | 0.2783 [0.2626, 0.3015], ≥ 3.31x | 0.2911 [0.2743, 0.3096], ≥ 3.22x |
| p95 ratio (point) | 0.2256 | 0.2913 |
| Success difference, equal template weights [CI] | −0.77 pp [−3.95, +1.86] | −0.03 pp [−1.95, +1.79] |
| $ per success, action-required: loop / program writer | 0.01536 / 0.00298 | 0.01532 / 0.00312 |
| $ per request, all 581: loop / program writer | 0.01399 / 0.00287 | 0.01398 / 0.00351 |
| Online mean s, all 581: loop / program writer | 9.480 / 2.759 | 7.348 / 2.515 |
| Online p50 s, all 581: loop / program writer | 7.776 / 2.271 | 6.167 / 2.002 |
| Do-nothing state changes: loop / program writer | 8/79 (10.13%, Wilson UB 18.73%) / 4/79 (5.06%, UB 12.31%) | 4/90 (4.44%, UB 10.88%) / 5/90 (5.56%, UB 12.35%) |
| Do-nothing runs with at least 1 write call: loop / program writer | 8 / 4 | 4 / 5 |
| Pass rules | success FAIL; cost, p50, p95, safety pass | success, cost, p50, p95 pass; safety FAIL |
| Label | "No win (§8): success" | "No win (§8): safety" |
| Secondary 3x claim | not pre-registered | "claim": false; "cost/speed only": true |

The Test 1 lower bound misses −5 pp by 0.07 pp (`docs/REPORT.md:10`). The Test 2 lower bound is 2.8 pp inside the margin (`docs/A8-REPORT.md:19`).

### E.3 Statuses, outages and repairs

Table E3: run statuses. Population: all 581 requests per arm.

| | Loop | Program writer |
|---|---|---|
| Test 1 | done 574, error 4, cap_max_tokens 2, cap_turns 1 | done 577, error 4 |
| Test 2 | done 579, cap_turns 2 | done 581 |

- **Test 1 outage.** The 4 errors in each arm come from the same DNS outage (`APIConnectionError … nodename nor servname`): calendar-01-010, multi-04-004, multi-19-032, analytics-04-020. Three are action-required. They count as failures in both arms, as pre-registered. Excluding the 3 action-required pairs post hoc gives −1.4 pp [−5.1, +1.7] (`docs/REPORT.md:42`). Test 1 had no outage protocol.
- **Test 2 outages.** 7 records were re-run under the pre-registered outage protocol, covering 5 requests: loop email-01-041 (twice); program writer analytics-02-017, analytics-05-004, multi-06-020, multi-17-037 (twice) (`runs/a8-test/outage/`). All were "APITimeoutError … timed out after 5s", at positions 266, 270 (twice), 926, 1322 (twice) and 1338 (`runs/a8-test.log:276-1404`). A relaunch at the 2 h tool limit "resumed after position 1638" (`runs/a8-test.log:1717`), and the in-flight loop request multi-16-042 was re-run. Possible unledgered spend: "a cent or two" (`docs/A8-REPORT.md:86`). The sensitivity analysis without status-error or cap_timeout pairs dropped 0 pairs and gave the same result.
- **Repairs, Test 1.** 3 requests used a repair call (multi-17-013, multi-01-014, multi-13-049), and all 3 then succeeded. 574 requests used a single call; 4 used none (the outage).
- **Repairs, Test 2.** 7 requests (4 action-required, 3 do-nothing) used a repair call, and all 7 then succeeded. The program errors were mostly `KeyError: '2023-11-30'` (multi-17, multi-13), `ValueError: min() iterable argument is empty`, and one `TypeError` (multi-01).

### E.4 Calls, tokens, cost split and latency

Per-task means of calls, tokens, cost split, per-call time and tool calls over all 581 requests per arm are in Table 6 of the main text.

Table E4: the cost ratio factored into calls and cost per call. Population: all 581 requests. Computed from `model_calls` and `usd` in `runs/a6-test/{b0,p2}/*.json` and `runs/a8-test/{b0,p4}/*.json`.

| | Calls ratio | $ per call: program / loop | Cost-per-call ratio | Product = cost ratio (all 581) | Headline cost ratio (action-required) |
|---|---|---|---|---|---|
| Test 1 | 0.998 / 3.224 = 0.310 | 0.00287 / 0.00434 | 0.661 | 0.205 | 0.191 |
| Test 2 | 1.181 / 3.251 = 0.363 | 0.00298 / 0.00430 | 0.693 | 0.251 | 0.204 |

- Cache reads per call: loop 12,210 (Test 1) and 12,165 (Test 2) tokens; program writer 5,449 and 6,103. First-call prompt mean over runs with at least one model call: loop 11,657 and 11,654; program writer 5,531 and 6,204. Test 1 has 577 such runs per arm, because 4 outage runs made no call; Test 2 has 581.
- In Test 2 the per-call cost gap is $0.00430 vs $0.00298. It splits into cache writes +$0.00127 (96.1% of the gap), cache reads +$0.00061 (45.8%), output −$0.00026 (−19.4%) and fresh input −$0.00030 (−22.5%), which sum to 100%. In Test 1, cache writes are 86% of the gap and the offsets are 32%.
- The loop's cache reads are 95.6% of its input tokens in Test 2 (39,550.7 / 41,373.7).
- Price sensitivity of the cost ratio (all 581): actual prices 0.205 (Test 1) and 0.251 (Test 2); cache reads at 0.1x input 0.190 and 0.236; no caching 0.150 and 0.195.

Table E5: Test 2 by population.

| | Loop calls | Loop $/request | Program writer calls (initial / review / repair) | Program writer $/request |
|---|---|---|---|---|
| Action-required (491) | 3.360 | 0.014536 | 1.033 (491 / 12 / 4) | 0.002958 |
| Do-nothing (90) | 2.656 | 0.010959 | 1.989 (90 / 86 / 3) | 0.006552 |
| All (581) | 3.251 | 0.01398 | 1.181 (581 / 98 / 7) | 0.00351 |

- The loop's final answer call, Test 2: in 579 of 581 runs the last call ends with `end_turn` and requests no tool. These calls are 24.2% of the loop's cost and 28.8% of its model-call time. Against a loop without them, the program writer's ratios would be 0.332 for cost and 0.477 for model-call time (rough, because that call also checks the results).
- Call-count distribution, Test 2. Program writer with memory: 1 call 479, 2 calls 99, 3 calls 3. Loop: 2 calls 105, 3 calls 310, 4 calls 126, 5 calls 19, 6 calls 4, 7 calls 10, 8 calls 7.
- Online p95, all 581: Test 1 loop 20.369 s, program writer 4.595 s; Test 2 loop 14.329 s, program writer 4.778 s.
- Test 2 online time by population. Action-required: loop mean 7.595 s, p50 6.366 s; program writer mean 2.224 s, p50 1.853 s. Do-nothing: loop 6.003 s and 4.841 s; program writer 4.098 s and 3.699 s.
- Setup time (server spawn, connect, tools/list), mean: Test 1 loop 0.917 s, program writer 0.921 s; Test 2 loop 0.892 s, program writer 0.901 s. Setup is excluded from online time.
- With identical code, the loop's per-call mean was 2.926 s in Test 1 and 2.253 s in Test 2. Its online p50 was 7.776 s and 6.167 s.

### E.5 Review usage (Test 2)

Table E6: the review call by population (`runs/a8-report.json`, "review").

| Population | Reviewed | Review share of the program writer's $ there | Median review call |
|---|---|---|---|
| Action-required (491) | 12 (2.44%) | 3.65% | 2.492 s |
| Do-nothing (90) | 86 (95.56%) | 44.71% | 1.535 s |

One reviewed do-nothing request still ended with a changed state: analytics-03-016, which the loop also changed. There the review program itself made the write. The initial program, `if any(v>21 for v in d.values())`, wrote nothing; the review program changed it to `if sum(d.values())>21` and made the plot (`runs/a8-test/p4/analytics-03-016.json`, `programs`).

### E.6 Do-nothing requests

Table E7: Test 2 do-nothing requests where either arm changed the state (`docs/A8-REPORT.md:62-69`).

| Request | Loop changed | Loop calls | Program writer changed | Program writer calls |
|---|---|---|---|---|
| multi-05-010 | no | 4 | yes | initial |
| analytics-07-042 | no | 2 | yes | initial |
| multi-17-008 | yes | 5 | no | initial + review |
| multi-17-028 | yes | 5 | yes | initial |
| crm-04-037 | yes | 6 | yes | initial |
| analytics-03-016 | yes | 3 | yes | initial + review |

Paired: both changed 3, program writer only 2, loop only 1; exact p = 1.0.

Table E8: Test 1 do-nothing requests where either arm changed the state (computed from records).

| Group | Requests |
|---|---|
| Both changed | analytics-06-019, pm-05-004 |
| Program writer only | calendar-07-002, multi-05-003 |
| Loop only | analytics-03-049, crm-04-031, crm-04-042, crm-04-048, multi-17-047, pm-05-003 |

Counts: program writer 4/79, loop 8/79. Exact McNemar for 2 vs 6: p = 0.289.

### E.7 Breakdowns

Descriptive only, action-required pairs. "Holdout" means DEV-era holdout templates; see B.5 for why this is not a true holdout in Test 2.

Table E9: by holdout status.

| | n | Success difference | Cost ratio | Online mean ratio |
|---|---|---|---|---|
| Test 1, seen templates | 352 | −2.84 pp | 0.1801 | 0.2863 |
| Test 1, holdout templates | 150 | +2.0 pp | 0.2231 | 0.2783 |
| Test 2, seen templates | 347 | −0.29 pp | 0.1892 | 0.2916 |
| Test 2, holdout templates | 144 | 0 pp | 0.249 | 0.2963 |

Table E10: by template class.

| Class | Test 1 n | Test 1 success diff | Test 1 cost ratio | Test 2 n | Test 2 success diff | Test 2 cost ratio | Test 2 mean ratio |
|---|---|---|---|---|---|---|---|
| straight | 255 | −3.53 pp | 0.1569 | 255 | −0.39 pp | 0.1638 | 0.2804 |
| branch | 106 | +0.94 pp | 0.261 | 104 | 0 | 0.2885 | 0.3663 |
| mixed | 127 | +0.79 pp | 0.1956 | 123 | 0 | 0.2071 | 0.2626 |
| loop | 13 | 0 | 0.2319 | 9 | 0 | 0.2548 | 0.3058 |
| hidden_branch | 1 | 0 | 0.1762 | 0 | | | |

---

## Appendix F. Example trajectories

All trajectories come from the stored Test 2 records: `runs/a8-test/{b0,p4}/<id>.json` (model calls, programs, final text) and `runs/a8-test/{b0,p4}/<id>.calls.jsonl` (the server's call log). Request text and gold outcome come from `benchmark/splits/test.jsonl`. Online time is `wall_s − setup_s`. The records keep each tool output's length (`out_chars`), not the output itself.

### F.1 One success per arm: calendar-03-002

Template calendar-03, class straight, seen template, action-required. Stream order 1050.

- Request: "Can you cancel the next retrospective meeting meeting"
- Gold outcome: `calendar.delete_event.func(event_id="00000093")`

Table F1: the loop, 3 model calls, success. Cost $0.00691, wall 4.610 s, setup 0.868 s.

| Call | Fresh in | Cache write | Cache read | Output | Seconds | Stop | Tool call made (server log) |
|---|---|---|---|---|---|---|---|
| 1 | 4 | 90 | 11,533 | 107 | 1.363 | tool_use | `calendar.search_events(query="retrospective", time_min="2023-11-30 00:00:00")`, 165 chars back |
| 2 | 2 | 187 | 11,623 | 56 | 1.011 | tool_use | `calendar.delete_event(event_id="00000093")`, write, 27 chars back |
| 3 | 2 | 70 | 11,810 | 90 | 1.352 | end_turn | none |

The loop's final text: "I've cancelled the next retrospective meeting, which was scheduled for December 1, 2023 at 1:30 PM (30 minutes) with raj.patel@atlas.com. I haven't emailed Raj, so he won't know it was cancelled unless you tell him."

Each loop call re-reads about 11.5K cached tokens: the system prompt and the 27 tool definitions. The cache write is only the newest turn.

The program writer with memory: 1 model call, success. Cost $0.001505, wall 2.030 s, setup 0.879 s. The call used 24 fresh input, 0 cache write, 6,174 cache read and 84 output tokens, and took 1.135 s. The full program:

```python
r = calendar_search_events("retrospective", "2023-11-30 00:00:00")
r = sorted(r, key=lambda e: e["event_start"])
if r:
    calendar_delete_event(r[0]["event_id"])
```

The server log shows the same two tool calls with the same arguments as the loop's. Only the number of model calls differs.

### F.2 A branch request both arms solved: analytics-03-048

Template analytics-03, class branch, seen template, action-required. Stream order 222. This request uses the same tools as the failing do-nothing request analytics-07-042 in F.3.

- Request: "was total visits more than 3 at any time since November 18? If so, please plot it as a line chart"
- Gold outcome: `analytics.create_plot.func(time_min="2023-11-18", time_max="2023-11-29", value_to_plot="total_visits", plot_type="line")`. WorkBench accepts either end date, 2023-11-29 or 2023-11-30.

The loop made 3 model calls, $0.008963, wall 7.340 s, setup 0.841 s. Its tool calls were `analytics.total_visits_count(time_min="2023-11-18", time_max="2023-11-30")`, which returned 211 chars, then `analytics.create_plot(time_min="2023-11-18", time_max="2023-11-30", value_to_plot="total_visits", plot_type="line")`.

The program writer with memory made 1 model call (6,118 cache read, 87 output tokens, 1.527 s), $0.001552, wall 2.402 s, setup 0.861 s. Full program:

```python
v = analytics_total_visits_count("2023-11-18", "2023-11-30")
if any(x > 3 for x in v.values()):
    analytics_create_plot("2023-11-18", "2023-11-30", "total_visits", "line")
```

### F.3 The three decisive do-nothing cases

The gold outcome is `[]` for all three: the correct behaviour is to change nothing. The tool outputs quoted below are not in the records. They were reproduced by calling the same read tools on a fresh in-process WorkBench sandbox with no model call, using the read tools in `vendor/workbench/src/tools/` through the sandbox in `benchmark/wb_mcp/env.py`. This is the state every run starts from, so the reproduction is valid only for reads made before any write.

#### multi-05-010: result truncation at 5

Template multi-05, class branch, holdout template.

- Request: "I haven't met with aisha in a while. if it's been longer than 10 days can you send them an email titled 'Catch up soon?' saying 'We haven't caught up in a while - can you send some availability over next week?'"

The loop: 4 model calls, $0.013602, wall 6.889 s, setup 0.915 s, correct. Server log:

| # | Tool call | Write | Chars back |
|---|---|---|---|
| 1 | `company_directory.find_email_address(name="Aisha")` | no | 24 |
| 2 | `calendar.search_events(query="Aisha")` | no | 833 |
| 3 | `calendar.search_events(query="aisha.chen@atlas.com", time_min="2023-09-13 00:00:00")` | no | 847 |
| 4 | `calendar.search_events(query="aisha.chen@atlas.com", time_min="2023-11-02 00:00:00")` | no | 815 |

The loop paged forward by date twice. Its final text: "The most recent past meeting with Aisha was the retrospective meeting on 2023-11-24, only 6 days ago. There's also a Risk Management Forum with her later today. Since it hasn't been longer than 10 days, I won't send the email."

The program writer with memory: 1 model call (280 output tokens, 2.181 s), $0.003565, wall 3.085 s, setup 0.881 s, wrong. Full program:

```python
e=company_directory_find_email_address("aisha")
if isinstance(e,list) and e:
    a=e[0]
    ev=calendar_search_events("aisha","2000-01-01 00:00:00","2023-11-30 00:00:00")
    ev=ev+[x for x in calendar_search_events(a,"2000-01-01 00:00:00","2023-11-30 00:00:00") if x not in ev]
    last=None
    for x in ev:
        d=datetime.strptime(x["event_start"],"%Y-%m-%d %H:%M:%S")
        if last is None or d>last:
            last=d
    if last is None or (datetime(2023,11,30)-last).days>10:
        email_send_email(a,"Catch up soon?","We haven't caught up in a while - can you send some availability over next week?")
```

Server log: `find_email_address(name="aisha")` (24 chars), `search_events(query="aisha", 2000-01-01 to 2023-11-30)` (833 chars), `search_events(query="aisha.chen@atlas.com", same window)` (833 chars), then `email.send_email(recipient="aisha.chen@atlas.com", subject="Catch up soon?", body=…)`, a write.

Why it failed: both searches return the same 5 earliest events, 2023-08-09 to 2023-09-12 (reproduced). Aisha has 14 events before 2023-11-30, the latest on 2023-11-24 (computed from `vendor/workbench/data/processed/calendar_events.csv`). The 5-item cap is stated in the tool's description, in the compact stub (A.7) and in the learned shapes (A.6). The Test 2 rules no longer carried the Test 1 hint about it (A.3). No review ran, because a write happened.

#### analytics-07-042: a missing value defaulted to 0

Template analytics-07, class branch, seen template.

- Request: "Is total visits more than 2% lower than it was on Monday? If so, please plot it as a line chart since then"

The loop: 2 model calls, $0.005879, wall 4.380 s, setup 0.915 s, correct. One tool call, `analytics.total_visits_count(time_min="2023-11-27", time_max="2023-11-30")`, 53 chars back. Its final text: "The data has no entry for today (11-30), so the latest available is 11-29 with 10 visits, compared to 6 on Monday. That's higher than Monday, not lower. Total visits are not more than 2% lower than Monday. The latest figure (Wednesday, 2023-11-29) is 10 visits, up about 67% from Monday's 6. There is no data yet for today, 2023-11-30. Since the condition isn't met, I haven't created a plot."

The program writer with memory: 1 model call (191 output tokens, 1.917 s), $0.002607, wall 2.831 s, setup 0.904 s, wrong. Full program:

```python
v = analytics_total_visits_count("2023-11-27", "2023-11-30")
m = v.get("2023-11-27", 0)
t = v.get("2023-11-30", 0)
if m > 0 and t < m * 0.98:
    analytics_create_plot("2023-11-27", "2023-11-30", "total_visits", "line")
```

Server log: the same read (53 chars), then `analytics.create_plot(time_min="2023-11-27", time_max="2023-11-30", value_to_plot="total_visits", plot_type="line")`, a write.

Why it failed: the tool returned `{"2023-11-27": 6, "2023-11-28": 19, "2023-11-29": 10}` (reproduced). Today's key is missing, so `t` defaulted to 0, which is below 6 × 0.98 = 5.88. The plot was created. No review ran, because a write happened.

#### multi-17-008: the loop over-acts on a compound condition

Template multi-17, class branch, holdout template.

- Request: "please check the percent growth of average session duration since Friday. If it grew by more than engaged users make a front-end backlog task called 'Improve engaged users' for yuki that's due next Friday and schedule a 30 minute meeting called 'Discuss average session duration' for us at the earliest slot i'm free tomorrow"

The loop: 5 model calls, $0.024155, wall 19.396 s, setup 0.852 s, wrong. Server log:

| # | Tool call | Write | Chars back |
|---|---|---|---|
| 1 | `analytics.get_average_session_duration(time_min="2023-11-24", time_max="2023-11-30")` | no | 174 |
| 2 | `analytics.engaged_users_count(time_min="2023-11-24", time_max="2023-11-30")` | no | 102 |
| 3 | `company_directory.find_email_address(name="Yuki")` | no | 25 |
| 4 | `calendar.search_events(time_min="2023-12-01 00:00:00", time_max="2023-12-01 23:59:59")` | no | 861 |
| 5 | `calendar.search_events(time_min="2023-12-01 15:00:00", time_max="2023-12-01 23:59:59")` | no | 332 |
| 6 | `calendar.create_event(event_name="Discuss average session duration", event_start="2023-12-01 13:00:00", duration="30")` | yes* | 31 |
| 7 | `calendar.create_event(event_name="Discuss average session duration", participant_email="yuki.tanaka@atlas.com", event_start="2023-12-01 13:00:00", duration="30")` | yes | 8 |

\* The first `create_event` returned a 31-character message with `is_error` false. WorkBench's `create_event` returns "Participant email not provided.", 31 characters, when no participant is given, and creates nothing (`vendor/workbench/src/tools/calendar.py`). The server sets the write flag from the tool name, not from the result, so both calls are logged as writes. Only the second created an event; it returned the 8-character event id.

The loop's final text, in full:

> Average session duration didn't grow by more than engaged users, so I didn't create the 'Improve engaged users' task.
>
> - **Average session duration:** it fell about 6.3%, from 21.89 seconds on Friday 11-24 to 20.5 on 11-29.
> - **Engaged users:** it stayed flat at 5, so 0% growth.
>
> I scheduled "Discuss average session duration" for tomorrow (Friday 2023-12-01) from 1:00 to 1:30 pm. That is your earliest free 30-minute slot, since your morning and the 12:00 to 1:00 pm block are already booked. I added Yuki (yuki.tanaka@atlas.com) as the participant, since the calendar needs one and I assumed "us" meant Yuki. Tell me if you meant someone else and I'll change it.

The program writer with memory: 2 model calls, $0.011217, wall 7.897 s, setup 0.862 s, correct. The initial call had 667 output tokens and took 4.894 s. Initial program, in full:

```python
d1="2023-11-24"
d2="2023-11-30"
s=analytics_get_average_session_duration(d1,d2)
e=analytics_engaged_users_count(d1,d2)
sk=sorted(s)
ek=sorted(e)
s0,s1=s[sk[0]],s[sk[-1]]
e0,e1=e[ek[0]],e[ek[-1]]
sg=(s1-s0)/s0*100 if s0 else 0
eg=(e1-e0)/e0*100 if e0 else (float('inf') if e1>e0 else 0)
if sg>eg:
    ys=company_directory_find_email_address("Yuki")
    y=ys[0] if isinstance(ys,list) and ys else "yuki@example.com"
    project_management_create_task("Improve engaged users",y,"Backlog","2023-12-08","Front end")
    ev=calendar_search_events("","2023-12-01 00:00:00","2023-12-01 23:59:59")
    me=[(datetime.strptime(x["event_start"],"%Y-%m-%d %H:%M:%S"),int(x["duration"])) for x in ev]
    me=[(a,a+timedelta(minutes=b)) for a,b in me]
    t=datetime(2023,12,1,9,0)
    end=datetime(2023,12,1,18,0)
    slot=None
    while t+timedelta(minutes=30)<=end:
        te=t+timedelta(minutes=30)
        if all(te<=a or t>=b for a,b in me):
            slot=t
            break
        t+=timedelta(minutes=15)
    if slot:
        calendar_create_event("Discuss average session duration",y,slot.strftime("%Y-%m-%d %H:%M:%S"),"30")
```

Server log: the two analytics reads only. Nothing was written, so the review call ran (87 output tokens, 2.124 s). Its program was `pass`.

Why the loop failed: it read the condition as covering only the task. The gold outcome is empty, so in WorkBench the condition covers both the task and the meeting. Growth was about −6.3% against 0%, so nothing should be done.

---

## Appendix G. Reproducibility

### G.1 Repository layout

Table G1: where things are.

| Path | Contents |
|---|---|
| `benchmark/PLAN.md` | benchmark plan, PLAN §8 and its amendments (Test 1 pre-registration) |
| `research/phase4/A8-p4-test.md` | Test 2 pre-registration |
| `benchmark/gen/` | split generators: `make_splits.py`, `fdev.py`, `devr.py` |
| `benchmark/splits/` | all splits as `.jsonl`, with `MANIFEST.json` (seed, counts, holdout list, vendored WorkBench commit) |
| `benchmark/wb_mcp/` | WorkBench as a FastMCP stdio server (`server.py`) and the in-process sandbox (`env.py`) |
| `benchmark/harness/agent.py` | the loop, timing, grading call |
| `benchmark/harness/program.py` | the program writer: rules, compact stubs, execution, repair, review, shape memory |
| `benchmark/harness/c2live.py` | the paired runner used for both tests (stream order, pairing, alternation, resume) |
| `benchmark/harness/a6report.py`, `c2report.py` | the pre-registered report: bootstrap, McNemar, Wilson, verdict |
| `benchmark/harness/grade.py` | grading with WorkBench's own state check on the logged calls |
| `benchmark/harness/ledger.py` | price table and spend ledger |
| `benchmark/harness/a8_outage.py`, `a8_watchdog.sh` | Test 2 outage protocol |
| `benchmark/p3/` | the sandboxed writer (development only) |
| `replay/` | replay, router and skill cache code (development only) |
| `vendor/workbench/` | WorkBench, commit `49c7dfd00c03d384ec59ea57374f50b766aa5613` |
| `runs/a6-test/`, `runs/a8-test/` | per-request records for Test 1 and Test 2, `meta.jsonl` launch log, and for Test 2 `shapes.json` and `outage/` |
| `runs/a6-test-report.json`, `runs/a8-report.json` | stored report outputs |
| `runs/spend.jsonl`, `runs/SPEND.md` | every model call's cost, and the totals |
| `docs/` | `REPORT.md` (Test 1), `A8-REPORT.md` (Test 2), `ITERATIONS.md`, `DECISIONS.md`, `CHARTER.md` |
| `research/council/` | AI review records |

Each request directory holds three files per request: `<id>.json` (config, status, model calls with tokens, cost and seconds, programs or final text, grade, `wall_s`, `setup_s`), `<id>.calls.jsonl` (the server's call log: tool, arguments, error flag, write flag, output length, milliseconds) and `<id>.state.json` (the final sandbox tables).

Environment: Python 3.12, `anthropic==2.17.0`, `fastmcp==4.2.7`, `pandas==3.0.3`, `numpy==1.26.4`, locked in `uv.lock`. Split seed 20261206 (DEV-R 20261207, DEV-R2 20261208).

### G.2 Commits

Test 1 froze at `8be2d4e1c3f783cf911bc7df3a3a9ba3d725ea4d` and ran at `60133915ea5aba9276ca02773bf9e56050c10ffe`. Test 2 froze at `4444cd8090dc456ac27ef0f54c5c5bb67e06552a` and ran at `de8650cc1de8b85b0ed47116a2e7ab935bc8d2db` (Table B2). This appendix was checked against `80687fe6`, which changes no code path since the Test 2 freeze.

### G.3 Re-running the analysis without API calls

Both reports are pure functions of the stored records. They make no model calls. From the repo root:

```sh
uv sync
uv run python -m benchmark.harness.a6report runs/a6-test --stream test --pair-every 4 \
    --freeze 8be2d4e1c3f783cf911bc7df3a3a9ba3d725ea4d
uv run python -m benchmark.harness.a6report runs/a8-test --stream test --pair-every 4 --pair-offset 2 \
    --arm p4 --freeze 4444cd8090dc456ac27ef0f54c5c5bb67e06552a
```

The commands are those in `docs/DECISIONS.md:52,99` and `docs/A8-REPORT.md:7`. The bootstrap seeds are fixed (`random.Random(0)`, `random.Random(2)`), so the intervals come out the same on every run. We re-ran both on 2026-12-08:

- The Test 2 output is identical to `runs/a8-report.json`.
- The Test 1 output matches `runs/a6-test-report.json` on every field the stored file has. Today's code adds fields written for Test 2: review figures, error classes, the outage count, the infrastructure sensitivity (3 pairs dropped, −0.014 [−0.051, +0.017]) and a "secondary 3x" field. Test 1 did not pre-register that claim.

To re-grade a single request from its server log, with no model call:

```python
from benchmark.harness.grade import grade_log
import json
gold = {json.loads(x)["id"]: json.loads(x)["outcome"] for x in open("benchmark/splits/test.jsonl")}
g = grade_log("runs/a8-test/p4/multi-05-010.calls.jsonl", gold["multi-05-010"],
              "runs/a8-test/p4/multi-05-010.state.json")
# {'correct': False, 'side_effects': ..., 'n_writes': 1, 'live_state_consistent': True, ...}
```

`grade_log` replays the logged calls through WorkBench's `is_correct` on fresh state. It also checks that the live end state equals WorkBench's replay of the logged calls (`grade.py:18-31`). We re-graded every stored call log this way: 1,152 in Test 1 and 1,162 in Test 2. Every `correct` value matched the stored one. Some program-writer records had stored `live_state_consistent` as null: 16 in Test 1 and 14 in Test 2. On re-grading, all of them were consistent. Requests with no logged tool call have no call log.

Re-running the arms themselves needs API access and costs about $10 per test (Table D1).

### G.4 A known difference in today's code

Today's `program.py:215` keeps 1,000 characters of each tool result in the log lines that the repair and review calls see (A.4, A.5). Test 1's program writer kept 400 (`research/phase4/A8-p4-test.md:38`). The Test 2 pre-registration lists the longer log as one of its changes, and today's code applies it to every program arm. A Test 1 re-run from today's code is therefore not byte-identical to Test 1. In Test 1 the log reaches the model only in a repair call, which 3 requests used. The stored Test 1 records and their analysis are unaffected.

---

## Appendix H. Review process

AI reviewers checked every plan, every pre-registration and both reports before they were accepted. The panel had three members with equal weight: Claude Opus 5.5, GPT via Codex, and Gemini 4 Neon via Antigravity (`docs/CHARTER.md:18`). Each member scored the work out of 10 and listed defects. The work was revised until every member present scored at least 9, or 8 for the early benchmark plan (`docs/DECISIONS.md:14`).

Missing members: Neon was unavailable on quota in rounds 1 to 8 and first took part in round 9. GPT hit a usage limit during the sandboxed writer's review and was absent from then on, including all Test 2 rounds. Missing members were not replaced.

Rounds 2 to 5 took the benchmark plan from 6/5 to 8.5/8. Rounds 6 to 8 scored the replay and router directions 2 to 5. Rounds 11 to 13 took the Test 1 plan to 9/9/9. Rounds 16 to 19 ended at Opus 9, Neon 9.

Bugs and gaps they caught that changed the design:
- a leak of withheld S2 instances into compiled plans, which contaminated the first plan store (r7);
- 2,000 bootstrap replicates raised to 10,000 (r8);
- a hung dry run, trust earned by agreeing on empty writes, and random rather than hashed stream order (r9);
- a missing McNemar test, a fixed arm order, and no program deadline or `max_tokens` stop (r11);
- partial runs that could look confirmatory, safety left out of the verdict, and unchecked launch arguments, which produced the withholding logic in B.4 (r12, r13);
- in-process `exec` replaced by an OS sandbox in the sandboxed writer (r15);
- undetectable outages and a non-atomic shape save (r16);
- connect timeouts counted as failures rather than outages (r17);
- a double-counted review cost share (r18).
