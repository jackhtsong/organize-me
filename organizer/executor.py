"""Interactive plan preview, safe file execution, and --undo rollback."""

import json
import re
import shutil
from pathlib import Path

try:
    from rich.console import Console
    from rich.table import Table
except ImportError:
    Console = None  # type: ignore[assignment]
    Table = None  # type: ignore[assignment]

from organizer.agent import PlanItem
from organizer.tools import resolve_safe_path

UNDO_LOG_NAME = ".organizer_undo.json"


def preview_plan(plan: list[PlanItem]) -> None:
    """Render a numbered Rich table of proposed moves/renames and reasons."""
    if Console is None or Table is None:
        if not plan:
            print("No file changes proposed.")
            return
        for idx, item in enumerate(plan, start=1):
            print(f"{idx}. {item.source} -> {item.destination} ({item.reason})")
        return

    console = Console()
    if not plan:
        console.print("No file changes proposed.")
        return

    table = Table(title="Proposed Organization Plan")
    table.add_column("#", justify="right", style="cyan", no_wrap=True)
    table.add_column("Source", style="yellow")
    table.add_column("Destination", style="green")
    table.add_column("Reason")

    for idx, item in enumerate(plan, start=1):
        table.add_row(str(idx), item.source, item.destination, item.reason)

    console.print(table)


def prompt_user_selection(plan: list[PlanItem]) -> list[PlanItem]:
    """Prompt for [y]es / [n]o / skip 2,5 and return the approved subset."""
    if not plan:
        return []

    while True:
        try:
            response = input("Apply plan? [y]es / [n]o / skip 2,5: ").strip().lower()
        except EOFError:
            return []

        if response in {"y", "yes"}:
            return list(plan)
        if response in {"n", "no", ""}:
            return []
        if response.startswith("skip"):
            raw_indices = response[len("skip") :].strip().lstrip(":").strip()
            tokens = [tok for tok in re.split(r"[\s,]+", raw_indices) if tok]
            if not tokens:
                print("Please specify item numbers to skip, e.g. 'skip 2,5'.")
                continue
            try:
                skip_indices = {int(tok) for tok in tokens}
            except ValueError:
                print("Invalid numbers. Use format like 'skip 2,5'.")
                continue
            return [
                item
                for idx, item in enumerate(plan, start=1)
                if idx not in skip_indices
            ]

        print("Please enter 'y', 'n', or 'skip 2,5'.")


def resolve_collision(dest: Path) -> Path:
    """Never overwrite an existing file; append _2, _3, etc. if needed."""
    dest_path = Path(dest)
    if not dest_path.exists() and not dest_path.is_symlink():
        return dest_path

    counter = 2
    while True:
        candidate = dest_path.parent / f"{dest_path.stem}_{counter}{dest_path.suffix}"
        if not candidate.exists() and not candidate.is_symlink():
            return candidate
        counter += 1


def execute_plan(target_dir: Path, approved_plan: list[PlanItem]) -> list[dict[str, str]]:
    """Move/rename approved files inside `target_dir` and write `.organizer_undo.json`."""
    root = Path(target_dir).resolve()
    executed: list[dict[str, str]] = []

    for item in approved_plan:
        src = resolve_safe_path(root, item.source)
        dest = resolve_safe_path(root, item.destination)

        if src == dest or not src.exists():
            continue

        dest.parent.mkdir(parents=True, exist_ok=True)
        final_dest = resolve_collision(dest)
        shutil.move(str(src), str(final_dest))

        executed.append(
            {
                "source": str(src.relative_to(root)),
                "destination": str(final_dest.relative_to(root)),
            }
        )

    if executed:
        undo_path = root / UNDO_LOG_NAME
        undo_path.write_text(json.dumps(executed, indent=2), encoding="utf-8")

    return executed


def undo_last_run(target_dir: Path) -> None:
    """Revert the most recent run using `.organizer_undo.json`."""
    root = Path(target_dir).resolve()
    undo_path = root / UNDO_LOG_NAME
    if not undo_path.exists():
        print("No undo log found; nothing to revert.")
        return

    records = json.loads(undo_path.read_text(encoding="utf-8"))
    for record in reversed(records):
        orig_src = resolve_safe_path(root, record["source"])
        moved_dest = resolve_safe_path(root, record["destination"])

        if not moved_dest.exists():
            continue

        orig_src.parent.mkdir(parents=True, exist_ok=True)
        restore_path = resolve_collision(orig_src)
        shutil.move(str(moved_dest), str(restore_path))

        # Remove newly-emptied intermediate subdirectories up to root.
        parent = moved_dest.parent
        while parent != root and parent.is_relative_to(root):
            try:
                parent.rmdir()
            except OSError:
                break
            parent = parent.parent

    undo_path.unlink(missing_ok=True)
