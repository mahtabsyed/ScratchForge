"""The bus is the notification mechanism, so it gets the most direct test."""

from scratchforge.bus import Bus
from scratchforge.models import TaskBrief, TaskResult


def _brief(n: int) -> TaskBrief:
    return TaskBrief(task_id=f"t{n}", title=f"task {n}", instruction="noop")


def test_many_executors_notify_back():
    def worker(brief: TaskBrief) -> TaskResult:
        return TaskResult(task_id=brief.task_id, title=brief.title, status="done", output="ok")

    bus = Bus(n_workers=3, worker_fn=worker)
    briefs = [_brief(i) for i in range(10)]
    for b in briefs:
        bus.dispatch(b)

    collected = {bus.next_result().task_id for _ in briefs}
    bus.shutdown()

    assert collected == {b.task_id for b in briefs}


def test_worker_crash_becomes_failed_result():
    def worker(brief: TaskBrief) -> TaskResult:
        raise RuntimeError("boom")

    bus = Bus(n_workers=1, worker_fn=worker)
    bus.dispatch(_brief(1))
    res = bus.next_result(timeout=5)
    bus.shutdown()

    assert res.status == "failed"
    assert "boom" in (res.error or "")
