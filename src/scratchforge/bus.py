"""The thread bus: the heart of the orchestrator-executor pattern.

Two queues plus a worker pool implement exactly the mental model:

    main thread (orchestrator)  --tasks-->  N executor threads
    main thread (orchestrator)  <-results--  N executor threads

The orchestrator blocks on `next_result()`, which wakes the instant ANY
executor finishes. That wake IS the "notification back from 1 or many
executors". Nothing here calls an LLM; the bus only moves work and results.
"""

from __future__ import annotations

import queue
import threading
from collections.abc import Callable

from scratchforge.models import TaskBrief, TaskResult

WorkerFn = Callable[[TaskBrief], TaskResult]

# Sentinel placed on the task queue to tell a worker thread to exit.
_STOP = None


class Bus:
    """A fixed pool of executor threads fed by a task queue.

    Args:
        n_workers: number of Executor threads to spawn.
        worker_fn: runs one brief to completion and returns a TaskResult.
            It must NOT raise; wrap failures into a TaskResult(status="failed").
            The bus adds a last-resort guard anyway so one crash never wedges
            the orchestrator waiting on a result that will never arrive.
    """

    def __init__(self, n_workers: int, worker_fn: WorkerFn) -> None:
        self._worker_fn = worker_fn
        self._tasks: queue.Queue[TaskBrief | None] = queue.Queue()
        self._results: queue.Queue[TaskResult] = queue.Queue()
        self._threads = [
            threading.Thread(target=self._run, name=f"executor-{i + 1}", daemon=True)
            for i in range(n_workers)
        ]
        for t in self._threads:
            t.start()

    def _run(self) -> None:
        while True:
            brief = self._tasks.get()
            if brief is _STOP:
                return
            try:
                result = self._worker_fn(brief)
            except Exception as exc:  # last-resort guard, see worker_fn contract
                result = TaskResult(
                    task_id=brief.task_id,
                    title=brief.title,
                    status="failed",
                    error=f"executor thread crashed: {exc!r}",
                )
            self._results.put(result)  # <-- the notification to the main thread

    def dispatch(self, brief: TaskBrief) -> None:
        """Hand a brief to the pool. Returns immediately (non-blocking)."""
        self._tasks.put(brief)

    def next_result(self, timeout: float | None = None) -> TaskResult:
        """Block until any executor reports back. Raises queue.Empty on timeout."""
        return self._results.get(timeout=timeout)

    def shutdown(self) -> None:
        """Ask every worker to exit after it finishes its current brief."""
        for _ in self._threads:
            self._tasks.put(_STOP)
