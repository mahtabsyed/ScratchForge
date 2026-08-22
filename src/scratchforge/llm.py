"""The model boundary: everything that calls a provider SDK for the orchestrator
tier lives here (the executor tier lives in executor.py). The orchestrator depends
on the Planner / Synthesizer *protocols*, not on any provider, so both are trivially
faked in tests (see fakes.py) and swapped per config (see factory.py).

Two implementations of each role:
  - Anthropic native  (claude via the Messages API): keeps adaptive thinking,
    `effort`, structured `parse`, and prompt caching. Preferred for the capable brain.
  - OpenAI-compatible (any provider or local via base_url): the universal path,
    lowest-common-denominator but portable across GLM / Kimi / DeepSeek / Qwen /
    OpenAI / Ollama / vLLM.
"""

from __future__ import annotations

import json
from typing import Any, Protocol

import anthropic

from scratchforge.config import Settings, cost_usd
from scratchforge.memory import EventLog
from scratchforge.models import Plan, TaskResult
from scratchforge.tools import Registry

PLANNER_SYSTEM = (
    "You are the ORCHESTRATOR in an orchestrator-executor agent harness. "
    "Decompose the user's goal into independent subtasks that can each run in "
    "parallel on a separate executor. Each brief must be self-contained and "
    "name the exact file(s) an executor should read and the question to answer "
    "from them. Prefer 2 to 5 briefs. Do not do the work yourself; only plan. "
    "The executors are read-only, so only propose subtasks answerable by reading."
)

SYNTH_SYSTEM = (
    "You are the ORCHESTRATOR synthesizing verified results from your executors "
    "into one answer for the user. Use only what the executors reported. Cite the "
    "source each claim came from. If the evidence does not support an answer, say "
    "so plainly rather than guessing (cite or refuse)."
)


class Planner(Protocol):
    def plan(self, goal: str) -> Plan: ...


class Synthesizer(Protocol):
    def synthesize(self, goal: str, results: list[TaskResult]) -> str: ...


# -- shared helpers --------------------------------------------------------------


def _results_digest(results: list[TaskResult]) -> str:
    blocks = []
    for r in results:
        src = ", ".join(r.evidence) or "(no sources)"
        blocks.append(f"### {r.title} [{r.status}] (sources: {src})\n{r.output}")
    return "\n\n".join(blocks) if blocks else "(no executor results)"


def _parse_plan(text: str) -> Plan:
    """Validate a Plan from possibly-messy model text (OpenAI-compatible path)."""
    try:
        return Plan.model_validate_json(text)
    except Exception:
        start, end = text.find("{"), text.rfind("}")
        if start != -1 and end != -1 and end > start:
            return Plan.model_validate_json(text[start : end + 1])
        raise


# -- Anthropic native ------------------------------------------------------------


class AnthropicPlanner:
    def __init__(self, client: anthropic.Anthropic, settings: Settings, registry: Registry, log: EventLog):
        self._client = client
        self._settings = settings
        self._registry = registry
        self._log = log
        self.last_cost_usd = 0.0

    def plan(self, goal: str) -> Plan:
        listing = self._registry.dispatch("list_dir", {"path": "."}, ["list_dir"])[0]
        response = self._client.messages.parse(
            model=self._settings.orchestrator_model,
            max_tokens=8000,
            system=PLANNER_SYSTEM,
            messages=[
                {
                    "role": "user",
                    "content": f"Goal:\n{goal}\n\nWorkspace files at root:\n{listing}\n\nProduce the plan.",
                }
            ],
            output_format=Plan,
        )
        self.last_cost_usd = cost_usd(
            self._settings.orchestrator_model, response.usage.input_tokens, response.usage.output_tokens
        )
        self._log.emit(
            "planner_usage",
            provider="anthropic",
            model=self._settings.orchestrator_model,
            tokens_in=response.usage.input_tokens,
            tokens_out=response.usage.output_tokens,
            cost_usd=round(self.last_cost_usd, 6),
        )
        return response.parsed_output


class AnthropicSynthesizer:
    def __init__(self, client: anthropic.Anthropic, settings: Settings, log: EventLog):
        self._client = client
        self._settings = settings
        self._log = log
        self.last_cost_usd = 0.0

    def synthesize(self, goal: str, results: list[TaskResult]) -> str:
        response = self._client.messages.create(
            model=self._settings.orchestrator_model,
            max_tokens=16000,
            thinking={"type": "adaptive"},
            output_config={"effort": self._settings.orchestrator_effort},
            system=SYNTH_SYSTEM,
            messages=[
                {"role": "user", "content": f"Goal:\n{goal}\n\nExecutor results:\n{_results_digest(results)}"}
            ],
        )
        self.last_cost_usd = cost_usd(
            self._settings.orchestrator_model, response.usage.input_tokens, response.usage.output_tokens
        )
        self._log.emit(
            "synth_usage",
            provider="anthropic",
            model=self._settings.orchestrator_model,
            tokens_in=response.usage.input_tokens,
            tokens_out=response.usage.output_tokens,
            cost_usd=round(self.last_cost_usd, 6),
        )
        return next((b.text for b in response.content if b.type == "text"), "").strip()


# -- OpenAI-compatible (universal path) ------------------------------------------


def _openai_usage(usage: Any) -> tuple[int, int]:
    if usage is None:
        return (0, 0)
    return (getattr(usage, "prompt_tokens", 0) or 0, getattr(usage, "completion_tokens", 0) or 0)


class OpenAICompatiblePlanner:
    def __init__(self, client: Any, settings: Settings, registry: Registry, log: EventLog):
        self._client = client
        self._settings = settings
        self._registry = registry
        self._log = log
        self.last_cost_usd = 0.0

    def plan(self, goal: str) -> Plan:
        listing = self._registry.dispatch("list_dir", {"path": "."}, ["list_dir"])[0]
        schema = json.dumps(Plan.model_json_schema())
        response = self._client.chat.completions.create(
            model=self._settings.orchestrator_model,
            max_tokens=8000,
            response_format={"type": "json_object"},
            messages=[
                {
                    "role": "system",
                    "content": PLANNER_SYSTEM
                    + "\nRespond with ONLY a JSON object matching this JSON Schema:\n"
                    + schema,
                },
                {
                    "role": "user",
                    "content": f"Goal:\n{goal}\n\nWorkspace files at root:\n{listing}\n\nReturn the plan as JSON.",
                },
            ],
        )
        tin, tout = _openai_usage(response.usage)
        self.last_cost_usd = cost_usd(self._settings.orchestrator_model, tin, tout)
        self._log.emit(
            "planner_usage",
            provider="openai",
            model=self._settings.orchestrator_model,
            tokens_in=tin,
            tokens_out=tout,
            cost_usd=round(self.last_cost_usd, 6),
        )
        return _parse_plan(response.choices[0].message.content or "")


class OpenAICompatibleSynthesizer:
    def __init__(self, client: Any, settings: Settings, log: EventLog):
        self._client = client
        self._settings = settings
        self._log = log
        self.last_cost_usd = 0.0

    def synthesize(self, goal: str, results: list[TaskResult]) -> str:
        response = self._client.chat.completions.create(
            model=self._settings.orchestrator_model,
            max_tokens=16000,
            messages=[
                {"role": "system", "content": SYNTH_SYSTEM},
                {"role": "user", "content": f"Goal:\n{goal}\n\nExecutor results:\n{_results_digest(results)}"},
            ],
        )
        tin, tout = _openai_usage(response.usage)
        self.last_cost_usd = cost_usd(self._settings.orchestrator_model, tin, tout)
        self._log.emit(
            "synth_usage",
            provider="openai",
            model=self._settings.orchestrator_model,
            tokens_in=tin,
            tokens_out=tout,
            cost_usd=round(self.last_cost_usd, 6),
        )
        return (response.choices[0].message.content or "").strip()
