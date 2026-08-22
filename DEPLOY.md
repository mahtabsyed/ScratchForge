# DEPLOY

Single source of truth for install, run, and test commands. Other docs link here.

## Quick Commands

### Local development

```bash
# From the ScratchForge/ directory
uv sync --extra dev            # create the venv and install deps + dev tools
cp .env.example .env           # optional; only needed for LIVE (non-offline) runs
```

> Troubleshooting: `ModuleNotFoundError: No module named 'scratchforge'`. This project
> folder lives under `~/Documents`, which iCloud Drive syncs, and iCloud can revert or
> clobber the `.venv` (its editable install), which breaks the console command even
> though the source is fine. Rebuild the venv: `rm -rf .venv && uv sync --extra dev`.
> A plain `uv sync` will not fix it (it audits the broken venv as satisfied). To stop
> the recurrence, keep the project (or at least its venv) outside an iCloud-synced path.

### Run

Pass a goal in quotes to run once. Add `--offline` for the no-credentials path; drop it
for a LIVE run (claude-opus-5 orchestrator + claude-haiku-4-5 executors). `--root PATH`
is the folder the read-only tools may read (and cannot escape); `--root .` means the
current directory, `--root ./docs` limits them to that subfolder.

```bash
# OFFLINE: full loop with deterministic fakes, no API key, no network.
uv run scratchforge --offline "your goal" --root .

# LIVE: same command without --offline (needs credentials, see below).
uv run scratchforge "your goal" --root .
```

Console command `scratchforge` (short alias `forge`); also runnable as
`uv run python -m scratchforge ...`. Flags: `--offline`, `--workers N`, `--root PATH`,
`--orchestrator-model ID`, `--executor-model ID`. Env overrides:
`SCRATCHFORGE_ORCH_MODEL`, `SCRATCHFORGE_EXEC_MODEL`, `SCRATCHFORGE_WORKERS`.

### Interactive mode

Omit the goal argument to drop into a continuous prompt (in the spirit of Claude Code
or OpenCode). Each line you type at `goal>` is run as a fresh goal; type `exit` or
`quit` (or press Ctrl-D / Ctrl-C) to leave.

```bash
uv run scratchforge --offline --root .   # OFFLINE, no credentials
uv run scratchforge --root .             # LIVE, needs credentials (see below)
```

```text
ScratchForge interactive. Type a goal, or 'exit'.
goal> What do the docs in this folder cover?
   ... plans, runs executors in parallel, prints the answer ...
goal> Summarize REQUIREMENTS.md in 3 bullets
   ...
goal> exit
```

Notes:

- Launch-time flags (`--root`, `--workers`, `--orchestrator-model`, `--executor-model`,
  `--offline`) are set once and apply to every goal in the session.
- Each goal is an independent run with its own `run-<timestamp>` directory and event log.
  There is no cross-goal memory yet (persistent context / resume is on the roadmap in
  `TODOs.md`); the loop only saves you from relaunching the process per goal.

### Install as a global command

`uv tool install` puts `scratchforge` (and the `forge` alias) on your PATH so you can run
it from any directory without the `uv run` prefix, the way `claude` runs. The tool lives
in an isolated environment under `~/.local/share/uv/tools/` (outside this folder, so
iCloud cannot clobber it).

```bash
# From the ScratchForge/ directory. Build and install the global command:
uv tool install .

# Then, from anywhere:
scratchforge --offline "your goal" --root .
forge --root .

# Recreate / update it after code changes (snapshot install, so this is required):
uv tool install . --reinstall

# Track live code changes instead of a snapshot (better while developing):
uv tool install --editable . --reinstall

# Manage it:
uv tool list                    # show installed tools and their executables
uv tool uninstall scratchforge  # remove the global command
```

If the command is not found after install, add the tool bin dir to your PATH with
`uv tool update-shell` (then restart the shell).

### Tests

```bash
uv run pytest -q                       # full suite (no credentials required)
uv run pytest tests/test_bus.py -q     # a single file
uv run pytest -k retried -q            # a single test by keyword
```

## Environments

This is a local developer CLI, not a hosted service. The relevant "environments" are
credential sources for LIVE runs.

| Environment      | How ScratchForge runs           | Credentials                                   |
|------------------|---------------------------------|-----------------------------------------------|
| Dev, Local (off) | `uv run scratchforge --offline` | None. Deterministic fakes.                    |
| Dev, Local (live)| `uv run scratchforge ...`       | `ANTHROPIC_API_KEY` env var, or `ant auth login` profile. |
| CI               | `uv run pytest`                 | None. Suite mocks the model boundary.         |
| Prod             | _TBD_                           | Package + distribute later (Phase 6).         |

## Credentials for LIVE runs

The Anthropic SDK resolves credentials automatically in this order: `ANTHROPIC_API_KEY`
-> `ANTHROPIC_AUTH_TOKEN` -> an `ant auth login` profile. Pick one:

```bash
# Option A: interactive login (stores a profile the SDK reads automatically)
ant auth login

# Option B: export a key for this shell
export ANTHROPIC_API_KEY=sk-ant-...
```

If no credentials are found, a LIVE run prints guidance and you can fall back to
`--offline`. To run an interactive login from this session, type it with a leading
`!`, for example: `! ant auth login`.

## Supply-chain note

`pyproject.toml` pins `[tool.uv] exclude-newer` to a date about 10 days in the past so
a freshly compromised upstream release cannot be pulled in before the ecosystem
detects it. Bump that date deliberately as a security decision, then re-run `uv sync`.

## Artifacts and logs

Each run writes an append-only event log to `.scratchforge_runs/<run-id>/events.jsonl`
(plan, dispatch, tool calls, results, synthesis). Rendered deliverables (Phase 1) will
land under `.scratchforge_runs/<run-id>/artifacts/`. This directory is git-ignored.
