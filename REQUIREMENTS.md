# REQUIREMENTS

## Goal

Build **ScratchForge**, from scratch: a command-line **agent harness** using the
**orchestrator-executor** pattern, in the spirit of Claude Code, OpenCode, and
Hermes Code, but not code-only. One main thread runs an Orchestrator agent that plans
work and delegates it to Executor agents running on separate threads, receiving
results back as notifications, then assembles a finished deliverable.

## What ScratchForge produces (the point of the tool)

ScratchForge is a **deliverable forge**. The same orchestrator-executor spine drives
every output; only the tools and the final artifact change.

- **Deliverables:** code (multi-file), Word (`.docx`), PowerPoint (`.pptx`),
  Excel (`.xlsx`), PDF, diagrams (drawio / Excalidraw / Mermaid), charts, and
  Markdown / HTML pages.
- **Research and synthesis:** controlled-document Q&A (cite or refuse), research
  briefs, vendor comparisons, weekly briefs.
- **Analysis:** read-only data analyst (SELECT-only), codebase audit / security
  review, log and on-call triage.
- **Governance and triage:** compliance checker, permit / procedure gap analysis,
  inbox triage (draft-only), meeting scheduler (tentative holds).

Office and PDF artifacts are rendered via the Anthropic code-execution sandbox
(`python-docx`, `python-pptx`, `openpyxl`, `matplotlib`, `pillow`, `pypdf`).

## Business rationale

- A capable model (the Orchestrator) is worth its cost for planning, judgment,
  synthesis, verification, and stopping decisions. The bulk of the token-heavy
  work can run on a cheaper model (Executors) in parallel.
- The metric that matters is **cost per completed task**, not cost per token.
- The harness, not the model, is what makes the system safe and useful: it owns
  permissions, stop conditions, logging, and recovery.

## Functional requirements

| #    | Requirement                                                                       |
|------|-----------------------------------------------------------------------------------|
| F1   | Orchestrator runs in one main thread; Executors run on a pool of worker threads.  |
| F2   | The Orchestrator decomposes a goal into independent, scoped task briefs.           |
| F3   | Briefs are dispatched to executors; the main thread is notified back per result.   |
| F4   | Support 1 or many concurrent executors (configurable worker count).                |
| F5   | The Orchestrator synthesizes one grounded answer or deliverable from results.       |
| F6   | Failed briefs are retried up to a bounded number of attempts.                      |
| F7   | A command-line UI shows live per-executor status and final output plus cost.        |
| F8   | Every step (plan, dispatch, tool call, result, synthesis) is logged to disk.        |
| F9   | The whole loop runs offline with deterministic fakes and no API key.               |
| F10  | An executor can render a file deliverable (code, `.docx`, `.pptx`, `.xlsx`, PDF).   |

## Non-functional requirements

| #    | Requirement                                                                       |
|------|-----------------------------------------------------------------------------------|
| N1   | Least privilege: a handoff never inherits the parent's full permissions.           |
| N2   | Reversibility: file/draft/findings outputs are reversible; irreversible actions gated. |
| N3   | Safety enforced by infrastructure (scope checks, read-only, path confinement),     |
|      | not by prompt text alone.                                                          |
| N4   | Fail fast on bad input/config; executors never crash the orchestrator.             |
| N5   | Testable without real credentials; mock at the model boundary.                     |
| N6   | Throttling protection on the external API (SDK retry/backoff on 429/5xx).           |
| N7   | Supply-chain cooldown on dependencies (`exclude-newer` in `pyproject.toml`).        |

## Expandability constraints (must not be designed away)

- The nine harness-1.0 components (see `DESIGN.md`) are the target surface. v0 is a
  thin slice of them; later phases fill in the rest without rearchitecting.
- The model boundary is an interface (Planner / Synthesizer / worker function) so
  providers or model tiers can be swapped by config.
- Every new artifact type is a new render tool in the registry, not a new pipeline.
- Adding a write-capable tool must go through a single reversibility gate, never by
  loosening a prompt.

## Out of scope for v0

Deliverable renderers, context compression, session resume, write tools,
sub-sub-agents, a provider-agnostic adapter, and MCP tool integration. All are
tracked in `TODOs.md`.
