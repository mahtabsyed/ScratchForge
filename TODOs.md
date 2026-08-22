# TODOs

## Phase 0: v0 walking skeleton (DONE)

- [x] Project scaffold: `pyproject.toml` (uv), src layout, supply-chain cooldown.
- [x] `models.py`: `BriefSpec`, `Plan`, `TaskBrief`, `TaskResult`.
- [x] `bus.py`: two queues + worker pool; crash guard; `next_result` notification.
- [x] `tools.py`: read-only `list_dir` / `read_file` / `grep`; scope + path confinement.
- [x] `memory.py`: append-only JSONL event log (thread-safe).
- [x] `config.py`: settings, model IDs, pricing, cost model.
- [x] `llm.py`: `Planner` / `Synthesizer` protocols + Anthropic implementations.
- [x] `executor.py`: manual Haiku tool loop; never raises; tracks tokens/cost/evidence.
- [x] `orchestrator.py`: plan -> dispatch -> collect -> retry -> synthesize.
- [x] `fakes.py`: deterministic offline planner/worker/synthesizer.
- [x] `cli.py`: argument parsing, REPL, live status table, `--offline`.
- [x] Tests: bus, tools, orchestrator (all pass with no API key).
- [x] Verify offline run end-to-end and inspect the event log.
- [x] Brand as ScratchForge (package, CLI `scratchforge` / `forge`, env vars, docs).

## Phase 1: deliverable renderers (the "forge") 

The headline capability: an executor that renders a finished file. Each artifact type
is one new render tool in the registry, not a new pipeline. All outputs are files,
which are reversible, so they sit in front of the reversibility gate.

- [ ] Render executor pattern: gather briefs feed a final "render" brief.
- [ ] `render_docx` (python-docx) and `render_pdf` (pypdf / reportlab).
- [ ] `render_pptx` (python-pptx) deck from a source set.
- [ ] `render_xlsx` (openpyxl) tracker / extract.
- [ ] `render_code` (multi-file scaffold written under a sandboxed output dir).
- [ ] `render_chart` (matplotlib) and Markdown / HTML output.
- [ ] Route Office/PDF rendering through the Anthropic code-execution sandbox.
- [ ] Save every artifact under `<run-dir>/artifacts/` and log its path.

## Phase 2: safety and hooks

- [ ] Reversibility gate in `Registry.dispatch` for `read_only=False` tools.
- [ ] Pre/post-tool lifecycle hooks (allow/deny/modify), config-driven.
- [ ] Per-tool minimum permission mode (read-only / workspace-write / full).
- [ ] Human-in-the-loop approval prompt in the CLI on any gated action.

## Phase 3: context management (component #2)

- [ ] Compress orchestrator history when large; keep executor context small/isolated.
- [ ] Token-budget the synthesis input (summarize long executor outputs first).

## Phase 4: persistence and recovery (component #6)

- [ ] Resume an interrupted run from `events.jsonl` (replay completed tasks).
- [ ] `--resume <run-id>` flag.

## Phase 5: economics and observability

- [ ] Live per-executor token counter (stream progress, not just final).
- [ ] Cost-per-task and all-cheap vs mixed comparison in the summary.
- [ ] Optional OpenTelemetry / Arize tracing of the plan/dispatch/result spans.

## Phase 6: capability growth

- [x] Provider-agnostic model boundary: Anthropic-native + OpenAI-compatible impls,
      selected per tier via config (`factory.py`, `llm.py`, `executor.py`).
- [ ] Write-capable / system-touching tasks behind the reversibility gate
      (inbox draft, calendar hold, data analyst).
- [ ] MCP tool integration for executors.
- [ ] asyncio backend option for very high executor fan-out.
- [ ] Anthropic-compatible base_url reuse and per-provider pricing entries.

## Review section

**v0 review (build date recorded in git):**

- Scope delivered: the complete orchestrator-executor loop with real threads, a
  result-queue notification path, read-only tools with a permission layer, bounded
  retries, JSONL persistence, a live CLI status table, an offline mode, and full
  ScratchForge branding.
- Verification: 12 unit tests pass without credentials; an offline end-to-end run
  plans briefs, runs them on executor threads, collects results, synthesizes an
  answer, and writes a full event log.
- Known limitations (by design for v0): read-only research/synthesis only; the
  deliverable renderers that give the tool its name are Phase 1; no context
  compression or resume yet.
- Would a staff engineer approve: yes as a v0 skeleton. The interfaces (Planner /
  Synthesizer / worker / Bus) are clean seams for every later phase, including the
  render tools; safety is enforced by infrastructure, not prompts.
