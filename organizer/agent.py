"""ReAct tool-calling agent loop backed by a local Ollama model."""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

try:
    import ollama
except ImportError:
    ollama = None  # type: ignore[assignment]

from organizer.tools import (
    DEFAULT_CATEGORIES,
    get_tool_schemas,
    list_existing_folders,
    list_files,
    peek_file,
)


def _get_ollama() -> Any:
    if ollama is not None:
        return ollama
    try:
        import ollama as _ollama

        return _ollama
    except ImportError as exc:
        raise RuntimeError(
            "The `ollama` package is not installed. Activate your virtualenv or install it with `pip install ollama`."
        ) from exc


@dataclass
class PlanItem:
    source: str
    destination: str
    reason: str


def _extract_model_name(entry: Any) -> str:
    if isinstance(entry, dict):
        return str(entry.get("model") or entry.get("name") or "")
    return str(getattr(entry, "model", None) or getattr(entry, "name", None) or "")


def _model_matches(target: str, available: str) -> bool:
    if available == target:
        return True
    if ":" not in target and available == f"{target}:latest":
        return True
    return False


def ensure_model_available(model: str) -> None:
    """Verify Ollama is reachable and `model` is pulled (offer to pull if missing)."""
    client = _get_ollama()
    try:
        response = client.list()
    except Exception as exc:
        raise RuntimeError(
            f"Could not connect to Ollama. Ensure Ollama is running (`ollama serve`). Error: {exc}"
        ) from exc

    raw_models = (
        response.get("models", [])
        if isinstance(response, dict)
        else getattr(response, "models", [])
    )
    available_names = [_extract_model_name(m) for m in raw_models]

    if any(_model_matches(model, name) for name in available_names):
        return

    answer = input(
        f"Ollama model '{model}' is not installed locally. Pull it now? [y/N]: "
    ).strip().lower()
    if answer in {"y", "yes"}:
        client.pull(model)
        return

    raise RuntimeError(
        f"Model '{model}' is not available in Ollama. "
        f"Run `ollama pull {model}` or create it from a Modelfile."
    )


def _build_system_prompt() -> str:
    categories = ", ".join(DEFAULT_CATEGORIES)
    return (
        "You are a careful local file-organization assistant.\n"
        "Your job is to inspect a messy folder using the provided read-only tools "
        "and propose a clean, logical organization plan by calling `submit_plan`.\n\n"
        "Guidelines:\n"
        "1. Start by calling `list_existing_folders` and `list_files`.\n"
        "2. Use `peek_file` only when a filename is ambiguous and you need context.\n"
        f"3. Reuse existing folders when appropriate; otherwise use categories such as: {categories}.\n"
        "4. All `source` and `destination` paths must be relative to the target folder "
        "(never use absolute paths or `..`).\n"
        "5. Do not include files that do not need to move or be renamed.\n"
        "6. When ready, call `submit_plan` with your proposed moves/renames and a brief reason for each."
    )


def _parse_tool_arguments(raw_args: Any) -> dict[str, Any]:
    if isinstance(raw_args, dict):
        return raw_args
    if isinstance(raw_args, str):
        try:
            parsed = json.loads(raw_args)
            return parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            return {}
    return {}


def _extract_plan_items(args: dict[str, Any]) -> list[PlanItem]:
    raw_items = args.get("items")
    if raw_items is None:
        raw_items = args.get("plan", [])
    if not isinstance(raw_items, list):
        return []

    plan: list[PlanItem] = []
    for entry in raw_items:
        if not isinstance(entry, dict):
            continue
        source = str(entry.get("source", "")).strip()
        destination = str(entry.get("destination", "")).strip()
        reason = str(entry.get("reason", "")).strip()
        if not source or not destination or source == destination:
            continue
        plan.append(PlanItem(source=source, destination=destination, reason=reason))
    return plan


def _serialize_message(message: Any) -> dict[str, Any]:
    if isinstance(message, dict):
        return message
    if hasattr(message, "model_dump"):
        return message.model_dump(exclude_none=True)
    result: dict[str, Any] = {
        "role": getattr(message, "role", "assistant"),
        "content": getattr(message, "content", "") or "",
    }
    tool_calls = getattr(message, "tool_calls", None)
    if tool_calls:
        result["tool_calls"] = tool_calls
    return result


def _dispatch_tool(
    target_dir: Path,
    name: str,
    args: dict[str, Any],
    default_limit: int,
) -> str:
    try:
        if name == "list_files":
            req_limit = int(args.get("limit", default_limit))
            return json.dumps(list_files(target_dir, limit=req_limit))
        if name == "list_existing_folders":
            return json.dumps(list_existing_folders(target_dir))
        if name == "peek_file":
            filename = str(args.get("filename", ""))
            max_chars = int(args.get("max_chars", 600))
            return peek_file(target_dir, filename=filename, max_chars=max_chars)
        return json.dumps({"error": f"Unknown tool: {name}"})
    except Exception as exc:
        return json.dumps({"error": str(exc)})


def run_agent(
    target_dir: Path,
    model: str = "qwen2.5:7b",
    instruction: Optional[str] = None,
    limit: int = 25,
    max_steps: int = 12,
) -> list[PlanItem]:
    """Run the ReAct tool-calling loop until `submit_plan` is called or `max_steps` is hit."""
    root = Path(target_dir)
    tools = get_tool_schemas()

    user_prompt = f"Organize up to {limit} newest files in the target folder."
    if instruction:
        user_prompt += f"\nAdditional instructions: {instruction}"

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": _build_system_prompt()},
        {"role": "user", "content": user_prompt},
    ]

    client = _get_ollama()
    for _ in range(max_steps):
        response = client.chat(model=model, messages=messages, tools=tools)
        message = (
            response["message"] if isinstance(response, dict) else response.message
        )
        messages.append(_serialize_message(message))

        tool_calls = (
            message.get("tool_calls")
            if isinstance(message, dict)
            else getattr(message, "tool_calls", None)
        )

        if not tool_calls:
            messages.append(
                {
                    "role": "user",
                    "content": (
                        "Please call the provided tools to inspect the folder and call "
                        "`submit_plan` once your organization plan is ready."
                    ),
                }
            )
            continue

        for tool_call in tool_calls:
            fn = (
                tool_call["function"]
                if isinstance(tool_call, dict)
                else tool_call.function
            )
            name = fn["name"] if isinstance(fn, dict) else fn.name
            raw_args = (
                fn.get("arguments", {})
                if isinstance(fn, dict)
                else getattr(fn, "arguments", {})
            )
            args = _parse_tool_arguments(raw_args)

            if name == "submit_plan":
                return _extract_plan_items(args)

            tool_output = _dispatch_tool(root, name, args, default_limit=limit)
            messages.append({"role": "tool", "content": tool_output})

    return []
