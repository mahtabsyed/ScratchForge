# ScratchForge

[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

**A from-scratch orchestrator-executor agent harness that forges deliverables.**

ScratchForge runs as a command-line app, in the spirit of Claude Code, OpenCode, and
Hermes Code, but it is not code-only. One main thread runs an **Orchestrator** (a
capable model). It plans a goal into scoped task briefs, dispatches them onto a pool of
**Executor** threads (a cheaper model), and is notified back through a result queue as
each executor finishes. ScratchForge speaks both **Anthropic-native** and
**OpenAI-compatible** endpoints, chosen per tier in a `.env` file (see
[Configuration](#configuration)), so a tier can be Claude, OpenAI, GLM, Kimi, DeepSeek,
Qwen, Llama, or a local model (frontier or open-source) without touching code. The name
says the two things it is: built **from scratch** (minimal, readable, no framework), and
a **forge** (it turns a goal into a finished artifact).

```
        you ──goal──▶ Orchestrator (main thread, capable model)
                          │ plan → scoped briefs
                          ▼
                task_queue ──▶  Executor threads (cheaper model)  ──result_queue──▶ back to Orchestrator
                                (scoped tools, least privilege)
                          │
                          ▼
        working memory (JSONL on disk) · tool registry · permission layer
```

Why this shape: a capable model is worth its cost for planning and judgment; the
bulk of the token-heavy work runs cheaply underneath it in parallel. The metric
that matters is **cost per completed task**, not cost per token. See `DESIGN.md`.

## References

The concepts and economics ScratchForge is built on:

- **What is an agent harness?** https://arize.com/blog/what-is-an-agent-harness/
- **How cheap models changed multi-agent economics** https://arize.com/blog/how-cheap-models-changed-multi-agent-economics/

## What ScratchForge can do

One pattern, many outputs: the orchestrator fans work out to parallel executors that
gather or compute, then one executor renders a deliverable and the orchestrator
verifies it. Only the tools and the final artifact change.

**Deliverables it forges** (the "produce a file" family):

| Artifact             | Example                                                           |
|----------------------|------------------------------------------------------------------|
| Code (multi-file)    | Scaffolds, refactors, test suites, migrations                    |
| Word (`.docx`)       | Reports, proposals, compliance findings, briefing notes          |
| PowerPoint (`.pptx`) | Decks assembled from a source set                                |
| Excel (`.xlsx`)      | Trackers, data extracts, simple models                           |
| PDF                  | One-pagers, formatted reports                                    |
| Diagrams / charts    | drawio, Excalidraw, Mermaid, matplotlib charts                   |
| Markdown / HTML      | Wikis, dashboards, data-viz pages                                |

Office and PDF files are rendered by an executor running Python
(`python-docx`, `python-pptx`, `openpyxl`, `matplotlib`, `pillow`, `pypdf`) in a
code-execution sandbox, whether a provider's hosted code-execution tool or a local
sandbox, so it generates real files rather than hand-rolled output.

**Tasks the pattern fits (examples, not all built yet, see "What is built today" below):**

- **Research and synthesis:** controlled-document Q&A with cite-or-refuse,
  multi-source research briefs, vendor/competitive comparisons, weekly briefs.
- **Analysis:** read-only data analyst (SELECT-only, returns the answer plus the SQL),
  codebase audit or security review, log/on-call triage.
- **Governance and triage:** compliance checker (doc vs its controlling standard),
  permit/procedure gap analysis, inbox triage (draft-only, never sends), meeting
  scheduler (proposes tentative holds).

Only the read-only research-and-synthesis tasks run today. The rest need tools that are
not built yet (a mail API for inbox triage, a database connection for the data analyst,
a calendar for the scheduler), each of which lands as a scoped tool behind the
reversibility gate. See the roadmap in `TODOs.md`.

**The safety rule that unifies all of it:** the reversibility test. Producing a file,
a draft, or a findings report is reversible, so it runs fast. Sending, writing to a
system, or signing off is irreversible, so it goes behind the reversibility gate. A
deliverable forge is therefore almost entirely on the safe side by construction.

**What is built today:** v0 runs the read-only research-and-synthesis family
end-to-end (plan, parallel executors, grounded answer). The deliverable renderers
(code, `.docx`, `.pptx`, `.xlsx`) and the write-family tasks are the headline items
on the roadmap in `TODOs.md`, each landing behind the reversibility gate.

## Quick start

```bash
uv sync --extra dev

# One-shot, OFFLINE (no API key, deterministic fakes, real threads/tools):
uv run scratchforge --offline "your goal" --root .

# One-shot, LIVE (same command without --offline; needs credentials, see DEPLOY.md):
uv run scratchforge "your goal" --root .

# Interactive: omit the goal for a continuous goal> prompt (short alias: forge).
uv run scratchforge --offline --root .

# Optional: install as a global command (run `scratchforge` from anywhere, like `claude`):
uv tool install .
```

`"your goal"` is what you want done; `--root .` is the folder the read-only tools may
read, where `.` means the current directory (point it elsewhere with e.g. `--root ./docs`).
After `uv tool install .` you can drop the `uv run` prefix; see `DEPLOY.md` for updating
and removing the global command.

See `DEPLOY.md` for all flags, interactive mode, and credentials.

## Configuration

Settings live in a `.env` file at the project root, loaded automatically at startup
(via `python-dotenv`). Copy the template and edit it:

```bash
cp .env.example .env
```

| Variable                     | Default             | What it sets                                       |
|------------------------------|---------------------|---------------------------------------------------|
| `SCRATCHFORGE_ORCH_MODEL`    | `claude-opus-5`     | The capable orchestrator (planning, synthesis)    |
| `SCRATCHFORGE_EXEC_MODEL`    | `claude-haiku-4-5`  | The cheap executors (parallel, bounded work)      |
| `SCRATCHFORGE_ORCH_PROVIDER` | `anthropic`         | Orchestrator provider: `anthropic` or `openai`    |
| `SCRATCHFORGE_EXEC_PROVIDER` | `anthropic`         | Executor provider: `anthropic` or `openai`        |
| `SCRATCHFORGE_ORCH_BASE_URL` | (unset)             | Endpoint for the orchestrator tier (per provider) |
| `SCRATCHFORGE_EXEC_BASE_URL` | (unset)             | Endpoint for the executor tier (per provider)     |
| `SCRATCHFORGE_ORCH_API_KEY`  | (unset)             | Key for the orchestrator tier (else env default)  |
| `SCRATCHFORGE_EXEC_API_KEY`  | (unset)             | Key for the executor tier (else env default)      |
| `SCRATCHFORGE_WORKERS`       | `4`                 | Number of executor threads                        |
| `ANTHROPIC_API_KEY`          | (unset)             | Anthropic credentials; or use `ant auth login`    |

The two providers: `anthropic` uses the native SDK (keeps adaptive thinking, `effort`,
structured `parse`, and prompt caching, best for the capable brain); `openai` uses any
OpenAI-compatible endpoint (set `..._BASE_URL` to a provider or a local server such as
`http://localhost:11434/v1` for Ollama), the universal path for other providers and
open-weight/local models. The recommended hybrid is a native-Anthropic orchestrator
with OpenAI-compatible executors. See [the two endpoints](#frontier-and-open-source-models).

Precedence: an already-exported shell variable wins over `.env`, and the CLI flags
`--orchestrator-model` / `--executor-model` / `--workers` win over both for a single
run. Any model id in `config.PRICING` gets accurate cost tracking; other ids still
run, just without a price. `.env` is git-ignored; `.env.example` is the shared template.

### Frontier and open-source models

ScratchForge is model-agnostic in principle. The pattern only needs a **capable
orchestrator** paired with **cheap executors**, and each tier can be a frontier
(closed, hosted) model or an open-source (open-weight, hostable) one. You can even mix
them: a frontier brain directing open-source hands, or the reverse. Arize's own
benchmark mixed a strong orchestrator with cheaper open-weight (GLM-class) workers.

| Tier                         | Frontier options                                              | Open-source / open-weight options                                  |
|------------------------------|--------------------------------------------------------------|--------------------------------------------------------------------|
| Orchestrator (capable brain) | Claude Opus 5 / Sonnet 5, OpenAI GPT-5, Google Gemini 2.5 Pro | Moonshot Kimi K2, Zhipu GLM 4.6, DeepSeek V3 / R1, Meta Llama (large) |
| Executor (cheap hands)       | Claude Haiku 4.5, OpenAI GPT-5 mini, Gemini Flash            | Zhipu GLM Air / Flash, Alibaba Qwen, DeepSeek small, Meta Llama / Mistral |

Keep the orchestrator genuinely capable whichever camp it comes from: delegation
degrades fast on weak planners, so the split is deliberate (expensive brain, cheap
hands). Exact model ids vary by provider, and open-weight models can run via a hosted
API or self-hosted (Ollama, vLLM, or a provider endpoint).

**How this works under the hood:** ScratchForge ships two implementations of the same
`Planner` / `Synthesizer` / worker interfaces (in `llm.py` / `executor.py`), selected
per tier by `factory.py` from the `*_PROVIDER` config. The `anthropic` path uses the
native Messages API; the `openai` path uses `chat.completions`, which most providers
(GLM, Kimi, DeepSeek, Qwen, Llama, OpenAI itself) and local servers (Ollama, vLLM)
speak. So pointing a tier at a non-Claude model is a base-URL, key, and model-id change
in `.env`, not a rewrite of the loop. The orchestrator, bus, tools, and CLI never
change, because none of them knows which provider is underneath.

## Documentation

- `REQUIREMENTS.md`  what ScratchForge is for, what it can produce, and its constraints.
- `HOW_IT_WORKS.md`  a plain-language walk through the code path, from command to answer.
- `DESIGN.md`  architecture, the nine harness components, the threading model, data flow.
- `TODOs.md`  the build plan with checkable items and the review section.
- `DEPLOY.md`  install, run, test, and credential commands (single source of truth).
- `LESSONS.md`  bugs and corrections captured as they happen.

## Status

v0 walking skeleton: real orchestrator-executor loop with threads, a result-queue
notification path, scoped read-only tools, a permission layer, retries, JSONL
persistence, a live status UI, an offline mode, and per-tier provider selection
(Anthropic-native or OpenAI-compatible). Later phases (deliverable renderers, context
compression, resume, write tools behind the reversibility gate) are listed in `TODOs.md`.
