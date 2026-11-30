"""Read-only inspection and planning tools for the organizer agent."""

from datetime import datetime, timezone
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

BINARY_EXTENSIONS = frozenset(
    {
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".webp",
        ".bmp",
        ".ico",
        ".tiff",
        ".tif",
        ".heic",
        ".heif",
        ".mp3",
        ".wav",
        ".flac",
        ".aac",
        ".ogg",
        ".m4a",
        ".mp4",
        ".mov",
        ".avi",
        ".mkv",
        ".webm",
        ".zip",
        ".tar",
        ".gz",
        ".bz2",
        ".xz",
        ".7z",
        ".rar",
        ".dmg",
        ".pkg",
        ".exe",
        ".msi",
        ".deb",
        ".rpm",
        ".appimage",
        ".iso",
        ".bin",
        ".dll",
        ".so",
        ".dylib",
        ".o",
        ".pyc",
        ".whl",
        ".class",
        ".jar",
        ".woff",
        ".woff2",
        ".ttf",
        ".otf",
        ".eot",
        ".sqlite",
        ".db",
        ".docx",
        ".xlsx",
        ".pptx",
    }
)


def resolve_safe_path(root: Path, relative_path: str) -> Path:
    """Resolve a path and guarantee it stays strictly inside `root`."""
    if not relative_path or "\x00" in relative_path:
        raise ValueError(f"Invalid relative path: {relative_path!r}")
    if Path(relative_path).is_absolute():
        raise ValueError(f"Absolute paths are not allowed: {relative_path!r}")

    root_resolved = Path(root).resolve()
    resolved = (root_resolved / relative_path).resolve()

    if resolved == root_resolved or not resolved.is_relative_to(root_resolved):
        raise ValueError(f"Path escapes target directory: {relative_path!r}")

    return resolved


def list_files(root: Path, limit: int = 25) -> list[dict[str, Any]]:
    """Return metadata for up to `limit` newest non-hidden files in `root`."""
    if limit <= 0:
        return []

    root_path = Path(root)
    entries: list[tuple[float, str, dict[str, Any]]] = []

    for entry in root_path.iterdir():
        if entry.name.startswith("."):
            continue
        try:
            resolved = resolve_safe_path(root_path, entry.name)
            if not resolved.is_file():
                continue
            stat = resolved.stat()
        except (ValueError, OSError):
            continue

        modified_iso = datetime.fromtimestamp(
            stat.st_mtime, tz=timezone.utc
        ).isoformat(timespec="seconds")

        entries.append(
            (
                stat.st_mtime,
                entry.name,
                {
                    "filename": entry.name,
                    "extension": entry.suffix.lower(),
                    "size_bytes": stat.st_size,
                    "modified_iso": modified_iso,
                },
            )
        )

    entries.sort(key=lambda item: (-item[0], item[1]))
    return [item[2] for item in entries[:limit]]


def list_existing_folders(root: Path) -> list[str]:
    """Return existing non-hidden top-level subdirectories in `root`."""
    root_path = Path(root)
    folders: list[str] = []

    for entry in root_path.iterdir():
        if entry.name.startswith("."):
            continue
        try:
            resolved = resolve_safe_path(root_path, entry.name)
            if resolved.is_dir():
                folders.append(entry.name)
        except (ValueError, OSError):
            continue

    folders.sort()
    return folders


def _truncate(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    if max_chars <= 3:
        return text[:max_chars]
    return text[: max_chars - 3].rstrip() + "..."


def _decode_text_sample(raw: bytes) -> str | None:
    """Decode raw bytes as UTF-8 text, returning None if the sample looks binary."""
    if b"\x00" in raw:
        return None

    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        # Handle a multi-byte UTF-8 character split at the read buffer boundary.
        if exc.start >= len(raw) - 3 and exc.start > 0:
            try:
                text = raw[: exc.start].decode("utf-8")
            except UnicodeDecodeError:
                return None
        else:
            return None

    if text:
        control_chars = sum(
            1 for ch in text if ord(ch) < 32 and ch not in ("\t", "\n", "\r", "\f", "\b")
        )
        if control_chars / len(text) > 0.3:
            return None

    return text


def peek_file(root: Path, filename: str, max_chars: int = 600) -> str:
    """Safely read a short preview of text/code/CSV/JSON or first page of a PDF."""
    path = resolve_safe_path(root, filename)

    if not path.exists():
        raise FileNotFoundError(f"File not found: {filename}")
    if path.is_dir():
        raise IsADirectoryError(f"Cannot peek directory: {filename}")
    if max_chars <= 0:
        return ""

    ext = path.suffix.lower()

    if ext == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError:
            return "[PDF preview unavailable: pypdf is not installed]"

        try:
            reader = PdfReader(str(path))
            if not reader.pages:
                return "[Empty PDF]"
            text = (reader.pages[0].extract_text() or "").strip()
        except Exception as exc:
            return f"[Unable to extract PDF preview: {exc}]"

        if not text:
            return "[PDF has no extractable text on the first page]"
        return _truncate(text, max_chars)

    if ext in BINARY_EXTENSIONS:
        return f"[Binary file ({ext}); preview skipped]"

    read_bytes = min(max(max_chars * 4, 2048), 65536)
    with path.open("rb") as fh:
        raw = fh.read(read_bytes)

    if not raw:
        return "[Empty file]"

    text = _decode_text_sample(raw)
    if text is None:
        label = ext or "no extension"
        return f"[Binary file ({label}); preview skipped]"

    if not text.strip():
        return "[Empty file]"

    return _truncate(text, max_chars)


def get_tool_schemas() -> list[dict[str, Any]]:
    """Return Ollama-compatible tool definitions for the ReAct loop."""
    categories = ", ".join(DEFAULT_CATEGORIES)
    return [
        {
            "type": "function",
            "function": {
                "name": "list_files",
                "description": (
                    "List metadata (filename, extension, size_bytes, modified_iso) "
                    "for up to `limit` newest non-hidden files in the target folder."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "limit": {
                            "type": "integer",
                            "description": "Maximum number of newest files to return (default: 25).",
                        }
                    },
                    "required": [],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "list_existing_folders",
                "description": (
                    "List existing non-hidden top-level subdirectories in the target "
                    "folder so they can be reused when organizing files."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {},
                    "required": [],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "peek_file",
                "description": (
                    "Read a short preview of a text, code, CSV, JSON, or PDF (first page) "
                    "file inside the target folder. Binary files are skipped."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "filename": {
                            "type": "string",
                            "description": "Relative filename inside the target folder to preview.",
                        },
                        "max_chars": {
                            "type": "integer",
                            "description": "Maximum number of characters to return (default: 600).",
                        },
                    },
                    "required": ["filename"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "submit_plan",
                "description": (
                    "Submit the final organization plan of proposed file moves and renames. "
                    f"Prefer existing folders or default categories ({categories})."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "items": {
                            "type": "array",
                            "description": "List of proposed file move/rename actions.",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "source": {
                                        "type": "string",
                                        "description": "Current relative path of the file inside the target folder.",
                                    },
                                    "destination": {
                                        "type": "string",
                                        "description": "Proposed relative destination path inside the target folder.",
                                    },
                                    "reason": {
                                        "type": "string",
                                        "description": "Brief reason for the proposed move or rename.",
                                    },
                                },
                                "required": ["source", "destination", "reason"],
                            },
                        }
                    },
                    "required": ["items"],
                },
            },
        },
    ]
