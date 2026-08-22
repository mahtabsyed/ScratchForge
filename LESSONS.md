# LESSONS

Captured from bugs and corrections during the build (symptom, root cause, fix, lesson).

## L1: hatchling build failed on `uv sync` before README existed

- **Symptom:** `uv sync` failed with `OSError: Readme file does not exist: README.md`.
- **Root cause:** `pyproject.toml` declares `readme = "README.md"`; hatchling validates
  metadata at build time (editable install), and the file was written after the config.
- **Fix:** Create `README.md` before the first `uv sync`, or before any build.
- **Lesson:** When bootstrapping with an src-layout editable install, the files named in
  `[project]` metadata (readme, license) must exist before the first sync.

## L2: executor model tier dictates the request shape

- **Symptom (anticipated):** passing `effort` / adaptive-thinking to `claude-haiku-4-5`
  would 400.
- **Root cause:** Haiku 4.5 is a prior-tier model; `output_config.effort` and adaptive
  thinking are not accepted there.
- **Fix:** Executors use a plain manual tool loop with no `effort` / `thinking`. Only the
  Opus orchestrator uses adaptive thinking + `effort`.
- **Lesson:** The correct API surface is per model tier. Verify against the SDK reference
  before wiring a request, do not assume one shape fits all models.

## L3: console script broke after moving the project folder

- **Symptom:** `uv run scratchforge` failed with `ModuleNotFoundError: No module named
  'scratchforge'`, even though `uv run pytest` and `uv run python -c "import scratchforge"`
  worked in the same directory.
- **Root cause:** the editable install's path finder (`_editable_impl_scratchforge.pth`)
  hardcodes the absolute source path. After moving the folder, the marker still pointed at
  the old location, so the installed console-script entry point could not import the package.
- **Fix:** `uv sync --reinstall-package scratchforge` (or `rm -rf .venv && uv sync`)
  regenerates the editable marker against the new path.
- **Lesson:** After moving a project that has an editable install, rebuild the venv or
  reinstall the project; a stale editable `.pth` fails only through the installed entry
  points, not through `pytest`/`python -c`, which makes it easy to miss.
