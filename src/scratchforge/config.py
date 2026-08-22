"""Runtime configuration and cost model.

Fail-fast principle: model IDs, pricing, and worker count are resolved here at
startup, not scattered through the code. Prices are Anthropic first-party
per-million-token rates and are used only to estimate cost-per-task for the
status view (the metric that matters in the orchestrator-executor economics).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import find_dotenv, load_dotenv

# Load .env (searching upward from the working directory) so the model tiers and
# other settings can be configured in one file without exporting shell variables.
# Real, already-exported environment variables still take precedence over .env.
load_dotenv(find_dotenv(usecwd=True))

# Per-million-token prices (input, output). Update when Anthropic pricing moves.
PRICING: dict[str, tuple[float, float]] = {
    "claude-opus-5": (5.0, 25.0),
    "claude-haiku-4-5": (1.0, 5.0),
    "claude-sonnet-5": (3.0, 15.0),
}


def cost_usd(model: str, tokens_in: int, tokens_out: int) -> float:
    pin, pout = PRICING.get(model, (0.0, 0.0))
    return tokens_in / 1e6 * pin + tokens_out / 1e6 * pout


@dataclass
class Settings:
    # The capable "brain": plans and synthesizes. Thinking is on by default.
    orchestrator_model: str = field(
        default_factory=lambda: os.getenv("SCRATCHFORGE_ORCH_MODEL", "claude-opus-5")
    )
    # The cheap "hands": bounded, tool-heavy work in parallel.
    executor_model: str = field(
        default_factory=lambda: os.getenv("SCRATCHFORGE_EXEC_MODEL", "claude-haiku-4-5")
    )

    # Provider per tier: "anthropic" (native SDK, keeps thinking/effort/parse/caching)
    # or "openai" (OpenAI-compatible endpoint: any provider or local via base_url).
    orchestrator_provider: str = field(
        default_factory=lambda: os.getenv("SCRATCHFORGE_ORCH_PROVIDER", "anthropic")
    )
    executor_provider: str = field(
        default_factory=lambda: os.getenv("SCRATCHFORGE_EXEC_PROVIDER", "anthropic")
    )
    # Optional per-tier endpoint + key. base_url points an OpenAI-compatible client at
    # a provider (or http://localhost:11434/v1 for Ollama); it also works for an
    # Anthropic-compatible endpoint. api_key is read from the env value if set.
    orchestrator_base_url: str | None = field(
        default_factory=lambda: os.getenv("SCRATCHFORGE_ORCH_BASE_URL") or None
    )
    executor_base_url: str | None = field(
        default_factory=lambda: os.getenv("SCRATCHFORGE_EXEC_BASE_URL") or None
    )
    orchestrator_api_key: str | None = field(
        default_factory=lambda: os.getenv("SCRATCHFORGE_ORCH_API_KEY") or None
    )
    executor_api_key: str | None = field(
        default_factory=lambda: os.getenv("SCRATCHFORGE_EXEC_API_KEY") or None
    )

    n_workers: int = field(default_factory=lambda: int(os.getenv("SCRATCHFORGE_WORKERS", "4")))
    max_attempts: int = 2  # one retry on a failed brief
    orchestrator_effort: str = "high"
    workspace_root: Path = field(default_factory=Path.cwd)
    runs_dir: Path = field(default_factory=lambda: Path.cwd() / ".scratchforge_runs")

    def run_dir(self, run_id: str) -> Path:
        return self.runs_dir / run_id
