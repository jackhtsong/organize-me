"""Read-only inspection and planning tools for the organizer agent."""

from pathlib import Path
from typing import Any

DEFAULT_CATEGORIES = [
    "Documents",
    "Images",
    "Archives",
    "Installers",
    "Code",
    "Finance",
    "Misc",
]


def resolve_safe_path(root: Path, relative_path: str) -> Path:
    """Resolve a path and guarantee it stays strictly inside `root`."""
    # TODO: prevent path traversal (e.g. "../") and symlinks escaping root
    raise NotImplementedError


def list_files(root: Path, limit: int = 25) -> list[dict[str, Any]]:
    """Return metadata for up to `limit` newest non-hidden files in `root`."""
    # TODO: return filename, extension, size_bytes, modified_iso
    raise NotImplementedError


def list_existing_folders(root: Path) -> list[str]:
    """Return existing non-hidden top-level subdirectories in `root`."""
    # TODO: list existing folders so the model reuses them
    raise NotImplementedError


def peek_file(root: Path, filename: str, max_chars: int = 600) -> str:
    """Safely read a short preview of text/code/CSV/JSON or first page of a PDF."""
    # TODO: use resolve_safe_path, handle text files and PDFs via pypdf, skip binaries
    raise NotImplementedError


def get_tool_schemas() -> list[dict[str, Any]]:
    """Return Ollama-compatible tool definitions for the ReAct loop."""
    # TODO: define schemas for list_files, list_existing_folders, peek_file, submit_plan
    raise NotImplementedError
