"""Harness working memory: an append-only JSONL event log on disk.

This is harness component #6 (session persistence). Every meaningful event
(plan, dispatch, tool call, result, synthesis) is appended as one JSON line so
a run can be reconstructed later without guesswork. Writes are guarded by a
lock because executor threads log concurrently.
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any


class EventLog:
    def __init__(self, run_dir: Path) -> None:
        self.run_dir = run_dir
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.run_dir / "events.jsonl"
        self._lock = threading.Lock()

    def emit(self, event_type: str, **fields: Any) -> None:
        record = {"ts": round(time.time(), 3), "type": event_type, **fields}
        line = json.dumps(record, ensure_ascii=False, sort_keys=True)
        with self._lock:
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")
