"""ReAct tool-calling agent loop backed by a local Ollama model."""

from dataclasses import dataclass
from pathlib import Path
from typing import Optional


@dataclass
class PlanItem:
    source: str
    destination: str
    reason: str


def ensure_model_available(model: str) -> None:
    """Verify Ollama is reachable and `model` is pulled (offer to pull if missing)."""
    # TODO: check ollama.list(), prompt user to pull or create from Modelfile
    raise NotImplementedError


def run_agent(
    target_dir: Path,
    model: str = "qwen2.5:7b",
    instruction: Optional[str] = None,
    limit: int = 25,
    max_steps: int = 12,
) -> list[PlanItem]:
    """Run the ReAct tool-calling loop until `submit_plan` is called or `max_steps` is hit."""
    # TODO: build initial messages, loop ollama.chat(..., tools=...), dispatch tool calls
    raise NotImplementedError
