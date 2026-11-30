"""ReAct tool-calling agent loop backed by a local Ollama model."""

import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional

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


def _format_args(args: dict[str, Any]) -> str:
    return ", ".join(f"{k}={v!r}" for k, v in args.items())


def _summarize_tool_output(name: str, output: str) -> str:
    if name in {"list_files", "list_existing_folders"}:
        try:
            data = json.loads(output)
            if isinstance(data, list):
                if name == "list_files":
                    return f"{len(data)} file(s)"
                return f"{len(data)} folder(s): {data}"
        except json.JSONDecodeError:
            pass
    single_line = " ".join(output.split())
    if len(single_line) > 100:
        return single_line[:97] + "..."
    return single_line


def run_agent(
    target_dir: Path,
    model: str = "qwen2.5:7b",
    instruction: Optional[str] = None,
    limit: int = 25,
    max_steps: int = 12,
    verbose: bool = False,
    on_trace: Optional[Callable[[str], None]] = None,
) -> list[PlanItem]:
    """Run the ReAct tool-calling loop until `submit_plan` is called or `max_steps` is hit."""
    root = Path(target_dir)
    tools = get_tool_schemas()

    def emit(line: str) -> None:
        if verbose:
            print(line, flush=True)
        if on_trace is not None:
            on_trace(line)

    user_prompt = f"Organize up to {limit} newest files in the target folder."
    if instruction:
        user_prompt += f"\nAdditional instructions: {instruction}"

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": _build_system_prompt()},
        {"role": "user", "content": user_prompt},
    ]

    client = _get_ollama()
    for step in range(1, max_steps + 1):
        t0 = time.perf_counter()
        emit(f"[step {step}/{max_steps}] Calling {model}...")
        response = client.chat(model=model, messages=messages, tools=tools)
        llm_elapsed = time.perf_counter() - t0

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
            raw_content = (
                message.get("content", "")
                if isinstance(message, dict)
                else getattr(message, "content", "") or ""
            )
            snippet = " ".join(str(raw_content).split())[:80]
            emit(
                f"  [no tool call] ({llm_elapsed:.2f}s) "
                f"{snippet or '(empty response)'} -> nudging model"
            )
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

        emit(f"  [model] {len(tool_calls)} tool call(s) ({llm_elapsed:.2f}s)")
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
                plan = _extract_plan_items(args)
                emit(f"  -> submit_plan({len(plan)} item(s))")
                return plan

            emit(f"  -> {name}({_format_args(args)})")
            t_tool = time.perf_counter()
            tool_output = _dispatch_tool(root, name, args, default_limit=limit)
            tool_ms = (time.perf_counter() - t_tool) * 1000
            emit(f"     <- {_summarize_tool_output(name, tool_output)} ({tool_ms:.0f}ms)")
            messages.append({"role": "tool", "content": tool_output})

    emit(f"[done] Reached max_steps ({max_steps}) without submit_plan.")
    return []
