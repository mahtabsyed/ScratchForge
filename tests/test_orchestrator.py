"""End-to-end orchestrator loop with fakes: no network, no API key."""

import threading

from scratchforge.bus import Bus
from scratchforge.config import Settings
from scratchforge.fakes import FakePlanner, FakeSynthesizer, make_fake_worker
from scratchforge.memory import EventLog
from scratchforge.models import BriefSpec, Plan, TaskBrief, TaskResult
from scratchforge import orchestrator
from scratchforge.tools import Registry


def test_full_offline_run(tmp_path):
    (tmp_path / "one.md").write_text("# One\ncontent one", encoding="utf-8")
    (tmp_path / "two.md").write_text("# Two\ncontent two", encoding="utf-8")

    settings = Settings(workspace_root=tmp_path, n_workers=2)
    log = EventLog(tmp_path / ".runs" / "r1")
    reg = Registry(tmp_path)

    bus = Bus(n_workers=2, worker_fn=make_fake_worker(reg, log))
    outcome = orchestrator.run(
        "What do these files contain?", FakePlanner(reg), bus, FakeSynthesizer(), log, settings
    )
    bus.shutdown()

    assert len(outcome.results) == 2
    assert all(r.status == "done" for r in outcome.results)
    assert {e for r in outcome.results for e in r.evidence} == {"one.md", "two.md"}
    assert (log.path).exists()


def test_least_privilege_scope_assigned_by_orchestrator(tmp_path):
    """The planner never sets scope; the orchestrator assigns read-only tools."""
    seen_scopes: list[list[str]] = []

    class FixedPlanner:
        def plan(self, goal: str) -> Plan:
            return Plan(reasoning="x", briefs=[BriefSpec(title="t", instruction="i")])

    def spy_worker(brief: TaskBrief) -> TaskResult:
        seen_scopes.append(brief.scope)
        return TaskResult(task_id=brief.task_id, title=brief.title, status="done", output="ok")

    settings = Settings(workspace_root=tmp_path, n_workers=1)
    log = EventLog(tmp_path / ".runs" / "r2")
    bus = Bus(n_workers=1, worker_fn=spy_worker)
    orchestrator.run("g", FixedPlanner(), bus, FakeSynthesizer(), log, settings)
    bus.shutdown()

    assert seen_scopes == [orchestrator.DEFAULT_SCOPE]


def test_failed_task_is_retried_then_succeeds(tmp_path):
    attempts: dict[str, int] = {}
    lock = threading.Lock()

    class FixedPlanner:
        def plan(self, goal: str) -> Plan:
            return Plan(reasoning="x", briefs=[BriefSpec(title="flaky", instruction="i")])

    def flaky_worker(brief: TaskBrief) -> TaskResult:
        with lock:
            attempts[brief.task_id] = attempts.get(brief.task_id, 0) + 1
            n = attempts[brief.task_id]
        if n == 1:
            return TaskResult(task_id=brief.task_id, title=brief.title, status="failed", error="transient")
        return TaskResult(task_id=brief.task_id, title=brief.title, status="done", output="recovered")

    settings = Settings(workspace_root=tmp_path, n_workers=1, max_attempts=2)
    log = EventLog(tmp_path / ".runs" / "r3")
    bus = Bus(n_workers=1, worker_fn=flaky_worker)
    outcome = orchestrator.run("g", FixedPlanner(), bus, FakeSynthesizer(), log, settings)
    bus.shutdown()

    assert len(outcome.results) == 1
    assert outcome.results[0].status == "done"
    assert attempts["t1"] == 2  # failed once, retried once, succeeded
