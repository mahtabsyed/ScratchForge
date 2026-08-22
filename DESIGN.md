# DESIGN

> New here? `HOW_IT_WORKS.md` is a plain-language walk through the same code path, from
> the command you type to the answer you get back. This document is the formal reference.

> Model boundary: ScratchForge supports both **Anthropic-native** and
> **OpenAI-compatible** endpoints, chosen independently per tier (orchestrator and
> executor) in config. See sections 7 and 8.

## 1. What a harness is (and is not)

The **agent** is the reasoning-and-action loop (model plus tools plus memory aimed
at a goal). The **harness** is the runtime governance around that loop: the
iteration loop, context management, tool registry, permissions, persistence,
delegation, retries, stopping, and rollback. Two agents on the same model behave
completely differently depending on the harness. The governing safety rule is the
**reversibility test**: reversible actions can move fast, irreversible ones earn a
human checkpoint.

## 2. The orchestrator-executor pattern

At a glance (the model from *Agents and Agentic Systems - 2026*):

```
   Orchestrator Agent (master)
       ├──▶ Executor 1 (worker)   ┐  each worker: scoped tools, isolated context,
       ├──▶ Executor 2 (worker)   ┘  reports a result back to the master
       └──▶ Executor N (worker)
   Shared on disk: Harness Working Memory (event log) · Permissions layer
```

Why delegate: a capable model plans and judges; cheap models do the bounded,
token-heavy work in parallel. The metric that matters is **cost per completed
task**, not cost per token (a Fable-5 orchestrator over Sonnet-5 workers kept
~96% of the score at ~46% of the cost). Delegation pays off only when the
orchestrator itself is a capable model: expensive brain, cheap hands.

The detailed view:

```
                         you (CLI REPL)
                              │ goal
                              ▼
   ┌────────────────── MAIN THREAD: ORCHESTRATOR (claude-opus-5) ───────────────────┐
   │  1. plan(goal) -> [BriefSpec, ...]   (capable model, structured output)        │
   │  2. wrap each as a scoped TaskBrief; put on task_queue                         │
   │  3. block on result_queue.get()  ◀── notifications arrive here                 │
   │  4. verify / retry failures / decide done; then synthesize one answer          │
   └───────┬───────────────────────────────────────────────────────────────▲────────┘
           │ task_queue (TaskBrief)                                        │ result_queue (TaskResult)
           ▼                                                               │
   ┌───────┬──────── EXECUTOR THREAD POOL (1..N, claude-haiku-4-5) ────────┴────────┐
   │  each worker:  brief = task_queue.get()                                        │
   │               run a manual model-tool loop with ONLY brief.scope tools         │
   │               post TaskResult(status, output, evidence, cost) -> result_queue  │
   └────────────────────────────────────────────────────────────────────────────────┘
                              │ reads / writes
                              ▼
     working memory (events.jsonl) · tool registry · permission layer
```

The two `queue.Queue` objects are the notification mechanism. The orchestrator
calls `result_queue.get()` (via `Bus.next_result()`) and is woken the instant any
executor finishes, which is exactly "the main thread getting notified back from 1 or
many executor threads". The orchestrator stays single-threaded and easy to reason
about; parallelism lives entirely in the pool. LLM calls are IO-bound, so OS threads
give real concurrency here.

## 3. Module reference

| Module            | Responsibility                                                             |
|-------------------|---------------------------------------------------------------------------|
| `models.py`       | The objects that cross the queue: `BriefSpec`, `Plan`, `TaskBrief`, `TaskResult`. |
| `bus.py`          | `Bus`: two queues plus a worker-thread pool. The notification path.        |
| `tools.py`        | `Registry`: read-only tools, scope enforcement, path confinement.          |
| `memory.py`       | `EventLog`: append-only JSONL working memory (thread-safe).                |
| `config.py`       | `Settings`, model IDs, pricing, cost model.                               |
| `llm.py`          | Orchestrator model boundary: `Planner`/`Synthesizer` protocols + Anthropic-native and OpenAI-compatible impls. |
| `executor.py`     | Executor workers: one scoped manual tool loop, in Anthropic-native and OpenAI-compatible variants. |
| `factory.py`      | LIVE wiring: picks the provider implementation per tier from config.       |
| `orchestrator.py` | The main-thread loop: plan, dispatch, collect, retry, synthesize.          |
| `fakes.py`        | Deterministic offline stand-ins for the model boundary.                    |
| `cli.py`          | The command-line UI: argument parsing, REPL, live status table.            |

## 4. Data flow (one run)

1. `cli.run_goal` builds `Registry`, `EventLog`, and (via the `_build` factory) a
   `Planner`, a worker function, and a `Synthesizer`, then a `Bus` over the worker.
2. `orchestrator.run` calls `planner.plan(goal)` -> `Plan` (Opus, structured output).
3. Each `BriefSpec` becomes a `TaskBrief` with `scope = DEFAULT_SCOPE`, assigned in
   code (least privilege, F2/N1). Deterministic ids `t1..tN`.
4. Each brief is dispatched onto `task_queue`.
5. Executor threads each run a manual tool loop (Haiku), reading only their scoped
   tools, and post a `TaskResult` back on `result_queue`.
6. The orchestrator collects results, retrying a `failed` brief up to
   `max_attempts`, until none are pending.
7. `synthesizer.synthesize(goal, results)` produces one grounded answer (Opus).
8. Every step is logged to `.scratchforge_runs/<run>/events.jsonl`.

## 5. The nine harness-1.0 components (Arize; converged across Claude Code / Cursor / Codex / Windsurf)

Orchestrator-executor is component #4 plus economics. The table below is both the
reference (what each component does) and the v0 map (where it lives, how far built).

| #   | Component                       | What it does                                              | Where it lives in v0                                      | Status  |
|-----|---------------------------------|----------------------------------------------------------|----------------------------------------------------------|---------|
| 1   | Outer iteration loop            | while(not done): call model, run tools, feed results back | `orchestrator.run` (main) + executor manual loop         | Done    |
| 2   | Context management/compression  | Fit the token budget; summarize old turns, cap tool output | Tool output caps in `tools.py`; per-executor isolation    | Partial |
| 3   | Tool + skill management         | Tool registry, dispatch model calls, check permission first | `tools.Registry` (schemas, dispatch)                     | Done    |
| 4   | Subagent management             | Spawn isolated child sessions, restricted tools, report back | `bus.Bus` + `executor` (isolated, scoped, report back)   | Done    |
| 5   | Prepackaged skills              | Primitives (read/write/shell/search) + higher-level skills | Read-only primitives: `list_dir`, `read_file`, `grep`     | Partial |
| 6   | Session persistence + recovery  | Append-only JSONL of every message/tool result, resumable | `memory.EventLog` (append-only JSONL)                    | Partial |
| 7   | System-prompt assembly          | Build the prompt from project context + tools + env       | Static system prompts in `llm.py` / `executor.py`         | Partial |
| 8   | Lifecycle hooks                 | pre/post-tool hooks that allow/deny/modify                | Hook point in `Registry.dispatch` (reversibility gate)    | Stub    |
| 9   | Permission + safety layer       | Read-only / workspace-write / full, enforced at dispatch  | Scope check + read-only + path confinement in `tools.py`  | Done    |

The build order that fills in the Partial/Stub rows is the phased plan in `TODOs.md`.
ScratchForge's deliverable renderers (code, `.docx`, `.pptx`, `.xlsx`, PDF) are added
as new tools under component #5, so producing a finished artifact is a render brief
plus a render tool, never a new pipeline. See `TODOs.md` Phase 1.

## 6. Key design decisions

- **Least privilege in code, not prompt.** The planner proposes *what*; the
  orchestrator assigns *scope*. A handoff can never widen its own permissions.
- **Executors never crash the orchestrator.** `Bus._run` wraps the worker; any
  exception becomes a `failed` `TaskResult`, so `result_queue.get()` always returns.
- **Model boundary is an interface.** `orchestrator.run` depends on `Planner` /
  `Synthesizer` / a worker function, so tests and `--offline` inject fakes and no
  network is touched.
- **Deterministic ids** (`t1..tN`, `run-<epoch>`), so logs and retries are stable.
- **Cost per task** is computed per model from `config.PRICING` and surfaced in the
  UI, reflecting the economics that make this pattern worthwhile.
- **Threading over asyncio** for v0 because it maps 1:1 onto the "main thread spawns
  executor threads, gets notifications back" mental model and LLM calls are IO-bound.

## 7. Model tiering and providers

Two independent choices per tier: which **model** (the capable brain vs the cheap
hands) and which **provider** (`anthropic` native or `openai`-compatible). Both are set
in `.env`; the models below are the defaults.

| Role         | Default model      | Default provider | Why                                                       |
|--------------|--------------------|------------------|-----------------------------------------------------------|
| Orchestrator | `claude-opus-5`    | `anthropic`      | Planning/synthesis need judgment; thinking on by default. |
| Executor     | `claude-haiku-4-5` | `anthropic`      | Cheap, fast, bounded work in parallel. Manual tool loop.  |

**Provider paths.** The two implementations sit behind the same `Planner` /
`Synthesizer` / worker interfaces, selected by `factory.py`:

- **`anthropic` (native Messages API):** keeps adaptive thinking, `effort`, structured
  `parse`, and prompt caching. Preferred for the capable brain, where those features
  most improve quality and cost.
- **`openai` (OpenAI-compatible `chat.completions`):** the universal path, reachable via
  `base_url` for other providers (GLM, Kimi, DeepSeek, Qwen, OpenAI) and local servers
  (Ollama, vLLM). Lowest-common-denominator (no thinking/effort), which suits the cheap
  hands. Structured planning uses JSON-object mode with schema-in-prompt plus a lenient
  parse, since not every compatible endpoint supports strict JSON-schema output.

**Recommended hybrid:** a native-Anthropic orchestrator directing OpenAI-compatible
executors, so the brain keeps its premium features while the hands stay portable and
cheap. The tiers are fully independent, so any combination works.

**Model-tier note:** Haiku 4.5 is a prior-tier model, so the Anthropic executor uses a
plain manual tool loop with no `effort` and no adaptive-thinking parameter (both would
error on that model). The Opus orchestrator uses adaptive thinking plus `effort` for
synthesis and structured output for planning.

## 8. Independence / layering

The CLI (UI) depends only on `orchestrator.run` and the reporter interface. The
orchestrator depends only on the `Planner` / `Synthesizer` / worker abstractions and
the `Bus`. The model boundary (`llm.py`, `executor.py`, wired by `factory.py`) is the only place
that talks to a model provider, Anthropic-native or OpenAI-compatible, selected per tier.
This mirrors the UI / API / workflow decoupling principle: swapping provider, model tier,
or concurrency model is a change behind those interfaces, not a rewrite of the loop.
