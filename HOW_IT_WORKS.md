# HOW IT WORKS

A plain-language walk through the ScratchForge code path, from the command you type to
the answer you get back. For the formal architecture (the nine harness components, the
threading model, data contracts) see `DESIGN.md`; for what the project is for and what
it can produce see `README.md` and `REQUIREMENTS.md`. This file sits in between: the
"read the code with me" explainer.

## The one-line idea

You give it a goal. One smart-but-expensive model (the **Orchestrator**) breaks the goal
into small jobs, hands them out to several cheaper models (the **Executors**) running at
the same time, waits for them all to finish, and then writes one final answer from what
they found. That is the whole thing.

Think of it like a **head chef and line cooks**: the head chef plans the dish and tastes
the final plate; the line cooks each do one prep task in parallel.

## Permissions in one look

**Today it is read-only.** ScratchForge can read files (list directories, read text
files, grep) and nothing else: it cannot write, delete, move, execute, or make network
calls, because no such tools exist. All file access is confined to the folder you pass
with `--root`. Tools arrive phase by phase (numbers follow `TODOs.md`):

| Phase             | Tools available                                 | What they do                                      | Reversible?            |
|-------------------|-------------------------------------------------|---------------------------------------------------|------------------------|
| Phase 0 (now)     | `list_dir`, `read_file`, `grep`                 | Read files/folders under `--root` only            | Yes (read-only)        |
| Phase 1 (planned) | `render_*` (docx, pdf, pptx, xlsx, code, chart) | Write a finished file into the run's `artifacts/` | Yes (creates a file)   |
| Phase 2 (planned) | reversibility gate, lifecycle hooks             | Require human approval before any write tool runs | n/a (the safety layer) |
| Phase 6 (planned) | write / system tools, MCP tools                 | Act on outside systems, always behind the gate    | Mixed (gated)          |

So write access lands in Phase 1 (produce a file), and the approval gate that guards it
lands in Phase 2. Both are on the safe side of the reversibility test by design.

**How permissions are decided (one line):** they are enforced in code, not by the model.
The orchestrator stamps each task with a fixed read-only tool scope, and every tool call
is checked against that scope (and confined to `--root`) before it runs. See the
permission layer in `tools.py` and `DESIGN.md` section 9.

## The entry point

When you type `uv run scratchforge "..."`, this happens:

```
scratchforge (command)  →  cli.py: main()  →  run_goal()  →  orchestrator.run()
```

- `pyproject.toml` maps the command `scratchforge` (and the alias `forge`) to
  `scratchforge.cli:main`.
- `cli.py:main()` (around line 120) just reads your command-line flags (`--offline`,
  `--root`, `--workers`, model overrides), builds a `Settings` object, and calls
  `run_goal()`.
- If you gave a goal, it runs once; if not, it drops into an interactive `goal>` prompt
  loop (around line 160). See `DEPLOY.md` for interactive mode.

## The main code: `run_goal()` in cli.py (around line 86)

This is the "wiring" step. It creates the pieces and connects them:

| Piece       | What it is                                                     |
|-------------|---------------------------------------------------------------|
| `log`       | writes every event to a file on disk (so a run is replayable) |
| `registry`  | the safe tools executors may use (list_dir, read_file, grep)  |
| `planner`   | the smart model that plans                                     |
| `worker_fn` | what one executor does with one job                           |
| `synth`     | the smart model that writes the final answer                  |
| `bus`       | the queues + executor threads that move work around           |
| `reporter`  | the live table you see updating in the terminal               |

Key detail: `_build()` (around line 74) picks **fakes** (deterministic, no API key) when
you pass `--offline`, or **real models** otherwise. Same loop either way, which is why
testing is easy.

## The actual loop: `orchestrator.run()` (orchestrator.py, around line 46)

Four steps, in order:

1. **PLAN** (around line 58): the smart model turns your goal into a list of small task
   briefs. Each brief is stamped with **read-only tools only**, in code, so the model can
   never grant itself more power (`DEFAULT_SCOPE`, around line 21).
2. **DISPATCH** (around line 72): every brief is thrown onto the task queue. This is
   non-blocking: all jobs go out at once, then the executors pick them up in parallel.
3. **COLLECT** (around line 84): the orchestrator sleeps on `bus.next_result()` and wakes
   up each time any executor finishes. If a job failed, it retries it (up to a limit). It
   loops until every job is accounted for.
4. **SYNTHESIZE** (around line 103): once all results are in, the smart model reads them
   and writes one grounded final answer.

## The engine that makes it parallel: bus.py

This is the cleanest part to understand. It is just **two queues and a pool of threads**:

```
Orchestrator ──put job──▶ [task queue] ──▶ Executor threads (many)
Orchestrator ◀─put result── [result queue] ◀── Executor threads
```

- Each executor thread loops: grab a job, run it, drop the result on the result queue
  (bus.py, around line 49).
- Dropping a result on the queue is the "notification" that wakes the orchestrator. No
  magic, just `queue.get()` / `queue.put()`.

## Why it is built this way (cost per task)

A capable model is expensive but great at planning and judgment. Most of the actual
token-heavy grunt work (reading files, grepping, summarizing chunks) does not need
brilliance, so it runs on cheap models in parallel. You pay for one expensive brain and
many cheap hands. The metric that matters is **cost per finished task**, not cost per
token. See the cost discussion in `DESIGN.md`.

## Where to go next

- `DESIGN.md`: the formal architecture, the nine harness components, and the data flow.
- `DEPLOY.md`: how to install, run (one-shot and interactive), and test.
- `TODOs.md`: what is built today and what is on the roadmap.
- `LESSONS.md`: bugs and corrections captured during the build.

> Note: the line numbers above are pointers to help you find the code, not exact
> anchors. They drift as the code changes. Search for the named function
> (`run_goal`, `orchestrator.run`, `_build`) if a number is off.
