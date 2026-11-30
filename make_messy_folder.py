#!/usr/bin/env python3
"""Generate a realistic fake Downloads folder for safe local testing."""

from pathlib import Path

DEFAULT_TEST_DIR = Path("test_downloads")


def create_messy_folder(target: Path = DEFAULT_TEST_DIR) -> None:
    """Populate `target` with sample invoices, notes, CSVs, screenshots, and installers."""
    # TODO: create ~15-20 realistic sample files (including simple PDFs and text files)
    raise NotImplementedError


if __name__ == "__main__":
    create_messy_folder()
