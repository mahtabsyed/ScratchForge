"""Command-line UI for the harness.

Runs the Orchestrator in the main thread and shows a live status table that
flips each task from 'running' to its outcome as the executor threads report
back (visibility of system status). Use --offline to run the whole loop with no
API key using the deterministic fakes.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from rich.console import Console
from rich.live import Live
from rich.panel import Panel
from rich.table import Table

from scratchforge import orchestrator
from scratchforge.bus import Bus
from scratchforge.config import Settings
from scratchforge.memory import EventLog
from scratchforge.models import Plan, TaskBrief, TaskResult
from scratchforge.orchestrator import Reporter
from scratchforge.tools import Registry

_STATUS_STYLE = {"running": "yellow", "done": "green", "failed": "red"}


class RichReporter(Reporter):
    def __init__(self, console: Console) -> None:
        self.console = console
        self._live: Live | None = None
        self._rows: dict[str, tuple[str, str, float]] = {}  # id -> (title, status, cost)
        self.reasoning = ""

    def bind(self, live: Live) -> None:
        self._live = live

    def _table(self) -> Table:
        table = Table(title="Executors", expand=True)
        table.add_column("Task", style="cyan", no_wrap=True)
        table.add_column("Title")
        table.add_column("Status", justify="center")
        table.add_column("Cost $", justify="right")
        for tid in sorted(self._rows):
            title, status, cost = self._rows[tid]
            style = _STATUS_STYLE.get(status.split()[0], "magenta")
            table.add_row(tid, title, f"[{style}]{status}[/{style}]", f"{cost:.4f}")
        return table

    def _refresh(self) -> None:
        if self._live is not None:
            self._live.update(self._table())

    def on_plan(self, plan: Plan, briefs: list[TaskBrief]) -> None:
        self.reasoning = plan.reasoning

    def on_dispatch(self, brief: TaskBrief) -> None:
        self._rows[brief.task_id] = (brief.title, "running", 0.0)
        self._refresh()

    def on_retry(self, brief: TaskBrief, failed: TaskResult) -> None:
        self._rows[brief.task_id] = (brief.title, f"retry #{brief.attempt}", 0.0)
        self._refresh()

    def on_result(self, result: TaskResult) -> None:
        self._rows[result.task_id] = (result.title, result.status, result.cost_usd)
        self._refresh()


def _build(settings: Settings, offline: bool, registry: Registry, log: EventLog):
    """Factory: wire planner, worker_fn, synthesizer for offline or live mode."""
    if offline:
        from scratchforge.fakes import FakePlanner, FakeSynthesizer, make_fake_worker

        return FakePlanner(registry), make_fake_worker(registry, log), FakeSynthesizer()

    from scratchforge.factory import build_live_components

    return build_live_components(settings, registry, log)


def run_goal(goal: str, settings: Settings, offline: bool, console: Console) -> None:
    run_id = f"run-{int(time.time())}"
    run_dir = settings.run_dir(run_id)
    log = EventLog(run_dir)
    registry = Registry(settings.workspace_root)

    planner, worker_fn, synth = _build(settings, offline, registry, log)
    bus = Bus(n_workers=settings.n_workers, worker_fn=worker_fn)
    reporter = RichReporter(console)

    console.print(
        f"[dim]run {run_id} · root={settings.workspace_root} · "
        f"orchestrator={settings.orchestrator_provider}:{settings.orchestrator_model} · "
        f"executor={settings.executor_provider}:{settings.executor_model} · "
        f"workers={settings.n_workers} · {'OFFLINE' if offline else 'LIVE'}[/dim]"
    )
    try:
        with Live(reporter._table(), console=console, refresh_per_second=8) as live:
            reporter.bind(live)
            outcome = orchestrator.run(goal, planner, bus, synth, log, settings, reporter)
    finally:
        bus.shutdown()

    orch_cost = getattr(planner, "last_cost_usd", 0.0) + getattr(synth, "last_cost_usd", 0.0)
    total = outcome.executor_cost_usd + orch_cost
    console.print(Panel(outcome.answer or "(no answer)", title="Answer", border_style="green"))
    console.print(
        f"[dim]plan: {reporter.reasoning}[/dim]\n"
        f"[bold]cost[/bold] executors=${outcome.executor_cost_usd:.4f} "
        f"orchestrator=${orch_cost:.4f} total=${total:.4f} · "
        f"log: {log.path}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(prog="scratchforge", description="Orchestrator-executor agent harness.")
    parser.add_argument("goal", nargs="*", help="Goal to run. Omit for an interactive prompt.")
    parser.add_argument("--offline", action="store_true", help="Run with deterministic fakes, no API key.")
    parser.add_argument("--workers", type=int, default=None, help="Number of executor threads.")
    parser.add_argument("--root", type=Path, default=None, help="Workspace root the tools may read.")
    parser.add_argument("--orchestrator-model", default=None)
    parser.add_argument("--executor-model", default=None)
    args = parser.parse_args()

    settings = Settings()
    if args.workers is not None:
        settings.n_workers = args.workers
    if args.root is not None:
        settings.workspace_root = args.root.resolve()
    if args.orchestrator_model:
        settings.orchestrator_model = args.orchestrator_model
    if args.executor_model:
        settings.executor_model = args.executor_model

    console = Console()

    def _run(goal: str) -> None:
        try:
            run_goal(goal, settings, args.offline, console)
        except Exception as exc:  # keep the REPL alive; surface the cause
            import anthropic

            if isinstance(exc, anthropic.AuthenticationError):
                console.print(
                    "[red]No Anthropic credentials found.[/red] Run [bold]ant auth login[/bold] "
                    "or set ANTHROPIC_API_KEY, or try [bold]--offline[/bold]."
                )
            else:
                console.print(f"[red]Run failed:[/red] {type(exc).__name__}: {exc}")

    if args.goal:
        _run(" ".join(args.goal))
        return

    console.print("[bold]ScratchForge[/bold] interactive. Type a goal, or 'exit'.")
    while True:
        try:
            goal = console.input("[cyan]goal>[/cyan] ").strip()
        except (EOFError, KeyboardInterrupt):
            console.print("\nbye")
            return
        if goal.lower() in {"exit", "quit"}:
            return
        if goal:
            _run(goal)


if __name__ == "__main__":
    sys.exit(main())
