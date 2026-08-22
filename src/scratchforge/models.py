"""Core data structures passed between the orchestrator and executors.

Kept deliberately small. These are the only objects that cross the queue
boundary in bus.py, so they double as the harness contract.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class BriefSpec(BaseModel):
    """What the planner (orchestrator model) is allowed to decide about a task.

    The planner proposes the *what* (title, instruction). It never decides the
    *scope* (which tools the executor may touch): the orchestrator assigns that
    deterministically from policy, so a handoff can never widen its own
    permissions. See DESIGN.md, 'least privilege on handoff'.
    """

    title: str = Field(description="Short label for the subtask, 3 to 6 words.")
    instruction: str = Field(
        description="Self-contained instruction for one executor. Must name the "
        "exact source(s) to read and the question to answer from them."
    )


class Plan(BaseModel):
    """The orchestrator model's decomposition of a goal into parallel subtasks."""

    reasoning: str = Field(description="One or two sentences on how the goal was split.")
    briefs: list[BriefSpec] = Field(description="One brief per independent subtask.")


class TaskBrief(BaseModel):
    """A dispatched unit of work. Built by the orchestrator, run by one executor."""

    task_id: str
    title: str
    instruction: str
    scope: list[str] = Field(default_factory=list, description="Allowed tool names.")
    attempt: int = 1


class TaskResult(BaseModel):
    """An executor's report back to the orchestrator (the 'notification')."""

    task_id: str
    title: str = ""
    status: str = "done"  # "done" | "failed" | "needs_human"
    output: str = ""
    evidence: list[str] = Field(default_factory=list)  # sources actually read
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0
    error: str | None = None
