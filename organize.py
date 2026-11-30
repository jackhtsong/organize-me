#!/usr/bin/env python3
"""CLI entry point for the Downloads Folder Organizer Agent."""

import argparse
from pathlib import Path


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
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    # TODO: wire up undo_last_run, ensure_model_available, run_agent, preview_plan,
    # prompt_user_selection, and execute_plan
    raise NotImplementedError(f"Scaffold only — received args: {args}")


if __name__ == "__main__":
    main()
