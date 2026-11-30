#!/usr/bin/env python3
"""CLI entry point for the Downloads Folder Organizer Agent."""

import argparse
import sys
from pathlib import Path

from organizer.agent import ensure_model_available, run_agent
from organizer.executor import (
    execute_plan,
    preview_plan,
    prompt_user_selection,
    undo_last_run,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Organize a folder safely using a local Ollama AI agent."
    )
    parser.add_argument("target", type=Path, help="Folder to organize")
    parser.add_argument(
        "instruction",
        nargs="?",
        default=None,
        help="Optional natural-language rule (e.g. 'put tax PDFs in Finance/2026')",
    )
    parser.add_argument(
        "--model",
        default="qwen2.5:7b",
        help="Ollama model name (default: qwen2.5:7b)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=25,
        help="Max newest files to inspect per run (default: 25)",
    )
    parser.add_argument(
        "--undo",
        action="store_true",
        help="Undo the last organization run in the target folder",
    )
    parser.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        help="Hide live agent tool-call tracing output",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    target = args.target.expanduser()

    if not target.is_dir():
        print(f"Error: target folder does not exist: {target}", file=sys.stderr)
        sys.exit(1)

    if args.undo:
        undo_last_run(target)
        return

    try:
        ensure_model_available(args.model)
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)

    plan = run_agent(
        target_dir=target,
        model=args.model,
        instruction=args.instruction,
        limit=args.limit,
        verbose=not args.quiet,
    )
    preview_plan(plan)
    if not plan:
        return

    approved = prompt_user_selection(plan)
    if not approved:
        print("No changes applied.")
        return

    executed = execute_plan(target, approved)
    print(f"Applied {len(executed)} change(s). Run with --undo to revert.")


if __name__ == "__main__":
    main()
