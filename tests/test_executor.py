"""Unit tests for organizer.executor."""

from contextlib import redirect_stdout
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from organizer.agent import PlanItem
from organizer.executor import (
    UNDO_LOG_NAME,
    execute_plan,
    preview_plan,
    prompt_user_selection,
    resolve_collision,
    undo_last_run,
)

HAS_RICH = importlib.util.find_spec("rich") is not None


class TestUndoLogName(unittest.TestCase):
    def test_undo_log_name_constant(self) -> None:
        self.assertEqual(UNDO_LOG_NAME, ".organizer_undo.json")


class TestResolveCollision(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_returns_unchanged_path_when_no_collision(self) -> None:
        dest = self.root / "Finance" / "invoice.pdf"
        self.assertEqual(resolve_collision(dest), dest)

    def test_appends_suffix_2_when_destination_exists(self) -> None:
        existing = self.root / "invoice.pdf"
        existing.write_text("existing", encoding="utf-8")

        resolved = resolve_collision(existing)
        self.assertEqual(resolved, self.root / "invoice_2.pdf")
        self.assertFalse(resolved.exists())

    def test_increments_suffix_until_unique(self) -> None:
        (self.root / "invoice.pdf").write_text("1", encoding="utf-8")
        (self.root / "invoice_2.pdf").write_text("2", encoding="utf-8")
        (self.root / "invoice_3.pdf").write_text("3", encoding="utf-8")

        resolved = resolve_collision(self.root / "invoice.pdf")
        self.assertEqual(resolved, self.root / "invoice_4.pdf")

    def test_handles_filename_without_extension(self) -> None:
        existing = self.root / "README"
        existing.write_text("readme", encoding="utf-8")

        resolved = resolve_collision(existing)
        self.assertEqual(resolved, self.root / "README_2")


class TestPreviewPlan(unittest.TestCase):
    @unittest.skipUnless(HAS_RICH, "rich is not installed")
    def test_renders_plan_items_to_stdout(self) -> None:
        plan = [
            PlanItem("inv_882.pdf", "Finance/2026-invoice.pdf", "Acme invoice"),
            PlanItem("shot.png", "Images/shot.png", "Screenshot"),
        ]
        buf = io.StringIO()
        with redirect_stdout(buf):
            preview_plan(plan)

        output = buf.getvalue()
        self.assertIn("inv_882.pdf", output)
        self.assertIn("Finance/2026-invoice.pdf", output)
        self.assertIn("Acme invoice", output)

    @unittest.skipUnless(HAS_RICH, "rich is not installed")
    def test_handles_empty_plan(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            preview_plan([])


class TestPromptUserSelection(unittest.TestCase):
    def setUp(self) -> None:
        self.plan = [
            PlanItem("a.pdf", "Finance/a.pdf", "Invoice"),
            PlanItem("b.png", "Images/b.png", "Screenshot"),
            PlanItem("c.txt", "Documents/c.txt", "Meeting notes"),
        ]

    def test_yes_approves_all_items(self) -> None:
        with patch("builtins.input", return_value="y"):
            approved = prompt_user_selection(self.plan)
        self.assertEqual(approved, self.plan)

    def test_no_rejects_all_items(self) -> None:
        with patch("builtins.input", return_value="n"):
            approved = prompt_user_selection(self.plan)
        self.assertEqual(approved, [])

    def test_skip_single_row_returns_remaining_items(self) -> None:
        # Provide a trailing "y" in case the implementation asks to confirm after skip
        with patch("builtins.input", side_effect=["skip 2", "y"]):
            approved = prompt_user_selection(self.plan)
        self.assertEqual(approved, [self.plan[0], self.plan[2]])

    def test_skip_multiple_rows_with_commas_and_spaces(self) -> None:
        with patch("builtins.input", side_effect=["skip 1, 3", "y"]):
            approved = prompt_user_selection(self.plan)
        self.assertEqual(approved, [self.plan[1]])

    def test_reprompts_on_invalid_input(self) -> None:
        with patch("builtins.input", side_effect=["maybe", "y"]):
            approved = prompt_user_selection(self.plan)
        self.assertEqual(approved, self.plan)

    def test_empty_plan_returns_empty_list(self) -> None:
        with patch("builtins.input", return_value="n"):
            approved = prompt_user_selection([])
        self.assertEqual(approved, [])


class TestExecutePlanAndUndo(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.root = self.base / "downloads"
        self.root.mkdir()
        self.outside = self.base / "outside.txt"
        self.outside.write_text("do not touch", encoding="utf-8")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_executes_moves_creates_dirs_and_writes_undo_log(self) -> None:
        (self.root / "inv.pdf").write_text("invoice data", encoding="utf-8")
        (self.root / "notes.txt").write_text("standup notes", encoding="utf-8")

        plan = [
            PlanItem("inv.pdf", "Finance/2026/acme-invoice.pdf", "Invoice"),
            PlanItem("notes.txt", "Documents/standup.txt", "Notes"),
        ]

        records = execute_plan(self.root, plan)

        self.assertEqual(len(records), 2)
        self.assertFalse((self.root / "inv.pdf").exists())
        self.assertFalse((self.root / "notes.txt").exists())
        self.assertEqual(
            (self.root / "Finance/2026/acme-invoice.pdf").read_text(encoding="utf-8"),
            "invoice data",
        )
        self.assertEqual(
            (self.root / "Documents/standup.txt").read_text(encoding="utf-8"),
            "standup notes",
        )

        undo_log = self.root / UNDO_LOG_NAME
        self.assertTrue(undo_log.exists())
        parsed = json.loads(undo_log.read_text(encoding="utf-8"))
        self.assertTrue(parsed)

    def test_never_overwrites_existing_destination_file(self) -> None:
        finance = self.root / "Finance"
        finance.mkdir()
        (finance / "report.txt").write_text("original report", encoding="utf-8")
        (self.root / "new_report.txt").write_text("incoming report", encoding="utf-8")

        plan = [PlanItem("new_report.txt", "Finance/report.txt", "Duplicate name")]
        execute_plan(self.root, plan)

        self.assertEqual(
            (finance / "report.txt").read_text(encoding="utf-8"),
            "original report",
        )
        self.assertEqual(
            (finance / "report_2.txt").read_text(encoding="utf-8"),
            "incoming report",
        )
        self.assertFalse((self.root / "new_report.txt").exists())

    def test_rejects_paths_escaping_target_dir(self) -> None:
        (self.root / "ok.txt").write_text("safe", encoding="utf-8")

        with self.assertRaises((ValueError, PermissionError)):
            execute_plan(
                self.root,
                [PlanItem("ok.txt", "../escaped.txt", "Traversal attempt")],
            )
        self.assertTrue((self.root / "ok.txt").exists())
        self.assertFalse((self.base / "escaped.txt").exists())

        with self.assertRaises((ValueError, PermissionError)):
            execute_plan(
                self.root,
                [PlanItem("../outside.txt", "Documents/stolen.txt", "Escape read")],
            )
        self.assertEqual(self.outside.read_text(encoding="utf-8"), "do not touch")

    def test_empty_approved_plan_returns_empty_list(self) -> None:
        records = execute_plan(self.root, [])
        self.assertEqual(records, [])

    def test_undo_last_run_restores_all_files_and_cleans_up_log(self) -> None:
        finance = self.root / "Finance"
        finance.mkdir()
        (finance / "report.txt").write_text("preexisting", encoding="utf-8")
        (self.root / "a.txt").write_text("file a", encoding="utf-8")
        (self.root / "b.txt").write_text("file b", encoding="utf-8")

        plan = [
            PlanItem("a.txt", "Finance/report.txt", "Collides -> _2"),
            PlanItem("b.txt", "Documents/notes_b.txt", "Move and rename"),
        ]
        execute_plan(self.root, plan)
        undo_last_run(self.root)

        self.assertEqual((self.root / "a.txt").read_text(encoding="utf-8"), "file a")
        self.assertEqual((self.root / "b.txt").read_text(encoding="utf-8"), "file b")
        self.assertEqual(
            (finance / "report.txt").read_text(encoding="utf-8"),
            "preexisting",
        )
        self.assertFalse((finance / "report_2.txt").exists())
        self.assertFalse((self.root / "Documents/notes_b.txt").exists())
        self.assertFalse((self.root / UNDO_LOG_NAME).exists())

    def test_undo_replays_in_reverse_order_for_chained_renames(self) -> None:
        (self.root / "first.txt").write_text("content-1", encoding="utf-8")
        (self.root / "second.txt").write_text("content-2", encoding="utf-8")

        plan = [
            PlanItem("first.txt", "Archive/first.txt", "Move first out"),
            PlanItem("second.txt", "first.txt", "Rename second to first"),
        ]
        execute_plan(self.root, plan)
        undo_last_run(self.root)

        self.assertEqual(
            (self.root / "first.txt").read_text(encoding="utf-8"), "content-1"
        )
        self.assertEqual(
            (self.root / "second.txt").read_text(encoding="utf-8"), "content-2"
        )
        self.assertFalse((self.root / "Archive/first.txt").exists())

    def test_undo_when_no_log_exists_does_not_crash_unexpectedly(self) -> None:
        (self.root / "keep.txt").write_text("untouched", encoding="utf-8")
        try:
            undo_last_run(self.root)
        except FileNotFoundError:
            pass
        self.assertEqual(
            (self.root / "keep.txt").read_text(encoding="utf-8"), "untouched"
        )


if __name__ == "__main__":
    unittest.main()
