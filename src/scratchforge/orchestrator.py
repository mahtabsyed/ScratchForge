"""The orchestrator: the single main-thread loop (harness components #1 + #4).

It owns decomposition, delegation, collecting notifications, retries, and the
stopping decision, then synthesizes. It calls the model only through the Planner
and Synthesizer protocols and moves work only through the Bus, so this whole
file is pure control flow and is tested with fakes (no network).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from scratchforge.bus import Bus
from scratchforge.config import Settings
from scratchforge.llm import Planner, Synthesizer
from scratchforge.memory import EventLog
from scratchforge.models import Plan, TaskBrief, TaskResult

# Least-privilege default: every research handoff gets read-only tools, assigned
# here in code, never widened by the planner model. See tools.py.
DEFAULT_SCOPE = ["list_dir", "read_file", "grep"]


class Reporter:
    """No-op reporter. The CLI subclasses this to drive a live status view."""

    def on_plan(self, plan: Plan, briefs: list[TaskBrief]) -> None: ...
    def on_dispatch(self, brief: TaskBrief) -> None: ...
    def on_result(self, result: TaskResult) -> None: ...
    def on_retry(self, brief: TaskBrief, failed: TaskResult) -> None: ...
    def on_synthesis(self, answer: str) -> None: ...


@dataclass
class RunOutcome:
    goal: str
    plan: Plan
    results: list[TaskResult] = field(default_factory=list)
    answer: str = ""

    @property
    def executor_cost_usd(self) -> float:
        return round(sum(r.cost_usd for r in self.results), 6)


def run(
    goal: str,
    planner: Planner,
    bus: Bus,
    synthesizer: Synthesizer,
    log: EventLog,
    settings: Settings,
    reporter: Reporter | None = None,
) -> RunOutcome:
    reporter = reporter or Reporter()

    # 1. PLAN (capable model decomposes the goal).
    plan = planner.plan(goal)
    briefs = [
        TaskBrief(
            task_id=f"t{i}",
            title=spec.title,
            instruction=spec.instruction,
            scope=list(DEFAULT_SCOPE),
        )
        for i, spec in enumerate(plan.briefs, start=1)
    ]
    log.emit("plan", goal=goal, reasoning=plan.reasoning, n_briefs=len(briefs))
    reporter.on_plan(plan, briefs)

    # 2. DISPATCH every brief onto the executor pool (non-blocking).
    by_id: dict[str, TaskBrief] = {}
    for brief in briefs:
        by_id[brief.task_id] = brief
        log.emit("dispatch", task_id=brief.task_id, title=brief.title, scope=brief.scope)
        reporter.on_dispatch(brief)
        bus.dispatch(brief)

    # 3. COLLECT notifications until every task is accounted for. Retry failures
    #    up to settings.max_attempts. This get() is where the main thread is
    #    woken by whichever executor finishes next.
    pending = {b.task_id for b in briefs}
    done: list[TaskResult] = []
    while pending:
        res = bus.next_result()
        if res.task_id not in pending:
            continue  # ignore a stray/duplicate result
        log.emit("result", **res.model_dump())

        brief = by_id[res.task_id]
        if res.status == "failed" and brief.attempt < settings.max_attempts:
            retry = brief.model_copy(update={"attempt": brief.attempt + 1})
            by_id[res.task_id] = retry
            log.emit("retry", task_id=retry.task_id, attempt=retry.attempt)
            reporter.on_retry(retry, res)
            bus.dispatch(retry)
            continue

        pending.discard(res.task_id)
        done.append(res)
        reporter.on_result(res)

    # 4. SYNTHESIZE a single grounded answer from the verified results.
    done.sort(key=lambda r: r.task_id)
    answer = synthesizer.synthesize(goal, done)
    log.emit("synthesis", chars=len(answer))
    reporter.on_synthesis(answer)

    return RunOutcome(goal=goal, plan=plan, results=done, answer=answer)
