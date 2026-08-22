"""Wiring for LIVE runs: pick the provider implementation per tier.

This is the one place that knows about concrete providers. The orchestrator tier
(planner + synthesizer) and the executor tier are chosen independently from config,
so the recommended hybrid (native Anthropic brain + OpenAI-compatible hands) is just
two config values. Everything it returns satisfies the Planner / Synthesizer / worker
interfaces the orchestrator depends on.
"""

from __future__ import annotations

import os

import anthropic
from openai import OpenAI

from scratchforge.bus import WorkerFn
from scratchforge.config import Settings
from scratchforge.executor import make_anthropic_worker, make_openai_worker
from scratchforge.llm import (
    AnthropicPlanner,
    AnthropicSynthesizer,
    OpenAICompatiblePlanner,
    OpenAICompatibleSynthesizer,
    Planner,
    Synthesizer,
)
from scratchforge.memory import EventLog
from scratchforge.tools import Registry


def _anthropic_client(base_url: str | None, api_key: str | None) -> anthropic.Anthropic:
    kwargs: dict = {}
    if base_url:
        kwargs["base_url"] = base_url
    if api_key:
        kwargs["api_key"] = api_key
    return anthropic.Anthropic(**kwargs)  # else resolves ANTHROPIC_API_KEY or an `ant` profile


def _openai_client(base_url: str | None, api_key: str | None) -> OpenAI:
    kwargs: dict = {}
    if base_url:
        kwargs["base_url"] = base_url
    # OpenAI client requires a key; fall back to OPENAI_API_KEY, then a placeholder so
    # local servers (Ollama, vLLM) that ignore auth still work.
    kwargs["api_key"] = api_key or os.getenv("OPENAI_API_KEY") or "not-needed"
    return OpenAI(**kwargs)


def build_live_components(
    settings: Settings, registry: Registry, log: EventLog
) -> tuple[Planner, WorkerFn, Synthesizer]:
    # Orchestrator tier: planner + synthesizer share one client.
    if settings.orchestrator_provider == "openai":
        oc = _openai_client(settings.orchestrator_base_url, settings.orchestrator_api_key)
        planner: Planner = OpenAICompatiblePlanner(oc, settings, registry, log)
        synth: Synthesizer = OpenAICompatibleSynthesizer(oc, settings, log)
    else:
        ac = _anthropic_client(settings.orchestrator_base_url, settings.orchestrator_api_key)
        planner = AnthropicPlanner(ac, settings, registry, log)
        synth = AnthropicSynthesizer(ac, settings, log)

    # Executor tier: independent provider and client.
    if settings.executor_provider == "openai":
        ec = _openai_client(settings.executor_base_url, settings.executor_api_key)
        worker: WorkerFn = make_openai_worker(ec, registry, settings, log)
    else:
        eac = _anthropic_client(settings.executor_base_url, settings.executor_api_key)
        worker = make_anthropic_worker(eac, registry, settings, log)

    return planner, worker, synth
