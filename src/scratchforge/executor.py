"""The Executor worker: one scoped model-tool loop, run inside a pool thread.

Two implementations, both returning a WorkerFn suitable for Bus(worker_fn=...):

  - make_anthropic_worker: native Claude Messages API manual loop.
  - make_openai_worker:    OpenAI-compatible chat.completions manual loop, so an
    executor tier can run on any provider or a local server via base_url.

Neither may raise: any failure becomes TaskResult(status="failed") so the
orchestrator always gets its notification back. Each executor gets ONLY the tools
in its brief's scope, enforced at dispatch inside the registry (least privilege).
The executor tier deliberately uses no provider-specific reasoning knobs
(no thinking / effort), so the two loops stay close and portable.
"""

from __future__ import annotations

import json
from typing import Any

import anthropic
import openai

from scratchforge.bus import WorkerFn
from scratchforge.config import Settings, cost_usd
from scratchforge.memory import EventLog
from scratchforge.models import TaskBrief, TaskResult
from scratchforge.tools import Registry

MAX_TOOL_ITERATIONS = 8

EXECUTOR_SYSTEM = (
    "You are an EXECUTOR in an agent harness. Complete exactly the one task you "
    "are given by reading the named source(s) with your tools, then report a "
    "concise, grounded answer. Only claim what the sources actually say. You are "
    "read-only; do not attempt to modify anything."
)


def _result(brief: TaskBrief, *, status: str, output: str, evidence: list[str], model: str,
            tokens_in: int, tokens_out: int, error: str | None) -> TaskResult:
    return TaskResult(
        task_id=brief.task_id,
        title=brief.title,
        status=status,
        output=output,
        evidence=sorted(set(evidence)),
        tokens_in=tokens_in,
        tokens_out=tokens_out,
        cost_usd=round(cost_usd(model, tokens_in, tokens_out), 6),
        error=error,
    )


# -- Anthropic native ------------------------------------------------------------


def make_anthropic_worker(
    client: anthropic.Anthropic, registry: Registry, settings: Settings, log: EventLog
) -> WorkerFn:
    model = settings.executor_model

    def worker(brief: TaskBrief) -> TaskResult:
        log.emit("executor_start", task_id=brief.task_id, title=brief.title, attempt=brief.attempt)
        tokens_in = tokens_out = 0
        evidence: list[str] = []
        try:
            messages: list[dict] = [{"role": "user", "content": brief.instruction}]
            tool_defs = registry.schemas_for(brief.scope)
            final_text = ""
            for _ in range(MAX_TOOL_ITERATIONS):
                resp = client.messages.create(
                    model=model, max_tokens=4096, system=EXECUTOR_SYSTEM,
                    tools=tool_defs, messages=messages,
                )
                tokens_in += resp.usage.input_tokens
                tokens_out += resp.usage.output_tokens
                if resp.stop_reason != "tool_use":
                    final_text = next((b.text for b in resp.content if b.type == "text"), "")
                    break
                messages.append({"role": "assistant", "content": resp.content})
                tool_results = []
                for block in resp.content:
                    if block.type != "tool_use":
                        continue
                    content, is_error = registry.dispatch(block.name, block.input, brief.scope)
                    if not is_error and "path" in block.input:
                        evidence.append(str(block.input["path"]))
                    log.emit("tool_call", task_id=brief.task_id, tool=block.name,
                             input=block.input, is_error=is_error)
                    tool_results.append({
                        "type": "tool_result", "tool_use_id": block.id,
                        "content": content, "is_error": is_error,
                    })
                messages.append({"role": "user", "content": tool_results})
            result = _result(
                brief, status="done" if final_text else "failed",
                output=final_text or "(executor produced no final answer)",
                evidence=evidence, model=model, tokens_in=tokens_in, tokens_out=tokens_out,
                error=None if final_text else "no final answer within iteration cap",
            )
        except anthropic.APIError as exc:
            result = _result(brief, status="failed", output="", evidence=evidence, model=model,
                             tokens_in=tokens_in, tokens_out=tokens_out,
                             error=f"{type(exc).__name__}: {exc}")
        log.emit("executor_done", task_id=brief.task_id, status=result.status)
        return result

    return worker


# -- OpenAI-compatible (universal path) ------------------------------------------


def make_openai_worker(
    client: Any, registry: Registry, settings: Settings, log: EventLog
) -> WorkerFn:
    model = settings.executor_model

    def worker(brief: TaskBrief) -> TaskResult:
        log.emit("executor_start", task_id=brief.task_id, title=brief.title, attempt=brief.attempt)
        tokens_in = tokens_out = 0
        evidence: list[str] = []
        try:
            messages: list[dict] = [
                {"role": "system", "content": EXECUTOR_SYSTEM},
                {"role": "user", "content": brief.instruction},
            ]
            tool_defs = registry.openai_schemas_for(brief.scope)
            final_text = ""
            for _ in range(MAX_TOOL_ITERATIONS):
                resp = client.chat.completions.create(
                    model=model, max_tokens=4096, messages=messages, tools=tool_defs,
                )
                usage = getattr(resp, "usage", None)
                tokens_in += getattr(usage, "prompt_tokens", 0) or 0
                tokens_out += getattr(usage, "completion_tokens", 0) or 0
                msg = resp.choices[0].message
                calls = msg.tool_calls or []
                if not calls:
                    final_text = msg.content or ""
                    break
                messages.append({
                    "role": "assistant",
                    "content": msg.content or "",
                    "tool_calls": [
                        {"id": c.id, "type": "function",
                         "function": {"name": c.function.name, "arguments": c.function.arguments}}
                        for c in calls
                    ],
                })
                for c in calls:
                    try:
                        args = json.loads(c.function.arguments or "{}")
                    except json.JSONDecodeError:
                        args = {}
                    content, is_error = registry.dispatch(c.function.name, args, brief.scope)
                    if not is_error and "path" in args:
                        evidence.append(str(args["path"]))
                    log.emit("tool_call", task_id=brief.task_id, tool=c.function.name,
                             input=args, is_error=is_error)
                    messages.append({"role": "tool", "tool_call_id": c.id, "content": content})
            result = _result(
                brief, status="done" if final_text else "failed",
                output=final_text or "(executor produced no final answer)",
                evidence=evidence, model=model, tokens_in=tokens_in, tokens_out=tokens_out,
                error=None if final_text else "no final answer within iteration cap",
            )
        except openai.OpenAIError as exc:
            result = _result(brief, status="failed", output="", evidence=evidence, model=model,
                             tokens_in=tokens_in, tokens_out=tokens_out,
                             error=f"{type(exc).__name__}: {exc}")
        log.emit("executor_done", task_id=brief.task_id, status=result.status)
        return result

    return worker
