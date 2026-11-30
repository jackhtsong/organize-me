"""Interactive plan preview, safe file execution, and --undo rollback."""

from pathlib import Path

from organizer.agent import PlanItem

UNDO_LOG_NAME = ".organizer_undo.json"


def preview_plan(plan: list[PlanItem]) -> None:
    """Render a numbered Rich table of proposed moves/renames and reasons."""
    # TODO: display table with #, Source, Destination, Reason
    raise NotImplementedError


def prompt_user_selection(plan: list[PlanItem]) -> list[PlanItem]:
    """Prompt for [y]es / [n]o / skip 2,5 and return the approved subset."""
    # TODO: parse confirmation or row-skip indices
    raise NotImplementedError


def resolve_collision(dest: Path) -> Path:
    """Never overwrite an existing file; append _2, _3, etc. if needed."""
    # TODO: check dest.exists() and generate a unique sibling filename
    raise NotImplementedError


def execute_plan(target_dir: Path, approved_plan: list[PlanItem]) -> list[dict[str, str]]:
    """Move/rename approved files inside `target_dir` and write `.organizer_undo.json`."""
    # TODO: validate paths, mkdir parents, shutil.move, persist undo log
    raise NotImplementedError


def undo_last_run(target_dir: Path) -> None:
    """Revert the most recent run using `.organizer_undo.json`."""
    # TODO: read undo log in reverse order, restore original paths, clean up log
    raise NotImplementedError
