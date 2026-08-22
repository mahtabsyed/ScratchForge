"""Deterministic, offline stand-ins for the model boundary.

These let you run the FULL harness (real threads, real queues, real read-only
tools) with no API key, via `scratchforge --offline`. Tests reuse them to exercise
the orchestrator and bus without the network. They mimic the real components'
interfaces exactly (Planner / Synthesizer / WorkerFn).
"""

from __future__ import annotations

from scratchforge.bus import WorkerFn
from scratchforge.memory import EventLog
from scratchforge.models import BriefSpec, Plan, TaskBrief, TaskResult
from scratchforge.tools import Registry

TEXT_SUFFIXES = {".md", ".txt", ".py", ".toml", ".json", ".rst", ".cfg", ".ini"}


class FakePlanner:
    """Makes one brief per readable text file at the workspace root (up to 5)."""

    def __init__(self, registry: Registry) -> None:
        self._registry = registry

    def plan(self, goal: str) -> Plan:
        listing = self._registry.dispatch("list_dir", {"path": "."}, ["list_dir"])[0]
        files = [
            name
            for name in listing.splitlines()
            if not name.endswith("/") and any(name.endswith(s) for s in TEXT_SUFFIXES)
        ][:5]
        if not files:
            files = ["."]  # degrade to a single directory-listing brief
        briefs = [
            BriefSpec(
                title=f"Read {name}",
                instruction=f"Read the file '{name}' and summarize what it contains "
                f"in the context of this goal: {goal}",
            )
            for name in files
        ]
        return Plan(reasoning=f"Split goal across {len(briefs)} local file(s).", briefs=briefs)


class FakeSynthesizer:
    def synthesize(self, goal: str, results: list[TaskResult]) -> str:
        lines = [f"Answer for: {goal}", ""]
        for r in results:
            src = ", ".join(r.evidence) or "n/a"
            lines.append(f"- [{r.status}] {r.title} (sources: {src}): {r.output}")
        return "\n".join(lines)


def make_fake_worker(registry: Registry, log: EventLog) -> WorkerFn:
    """A worker that actually reads the named file via the read-only tools."""

    def worker(brief: TaskBrief) -> TaskResult:
        log.emit("executor_start", task_id=brief.task_id, title=brief.title, attempt=brief.attempt)
        # Recover the target path from the brief title ("Read <name>").
        name = brief.title.removeprefix("Read ").strip()
        content, is_error = registry.dispatch("read_file", {"path": name}, brief.scope)
        summary = content.strip().replace("\n", " ")[:200]
        result = TaskResult(
            task_id=brief.task_id,
            title=brief.title,
            status="failed" if is_error else "done",
            output=(content if is_error else f"{summary}..."),
            evidence=[] if is_error else [name],
            error=content if is_error else None,
        )
        log.emit("executor_done", task_id=brief.task_id, status=result.status)
        return result

    return worker
