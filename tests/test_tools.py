"""Unit tests for organizer.tools."""

from datetime import datetime
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest

from organizer.tools import (
    DEFAULT_CATEGORIES,
    get_tool_schemas,
    list_existing_folders,
    list_files,
    peek_file,
    resolve_safe_path,
)

HAS_PYPDF = importlib.util.find_spec("pypdf") is not None


def _build_minimal_pdf(pages: list[str]) -> bytes:
    """Build a minimal valid PDF 1.4 document with one text line per page."""
    objects: list[bytes] = []

    # Reserve indices: 1=Catalog, 2=Pages, 3=Font, then pairs of (Page, Content)
    page_obj_nums = [4 + 2 * i for i in range(len(pages))]
    kids = " ".join(f"{num} 0 R" for num in page_obj_nums)

    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objects.append(
        f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode("ascii")
    )
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")

    for i, text in enumerate(pages):
        escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode("ascii")
        content_num = 5 + 2 * i
        page_dict = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Contents {content_num} 0 R /Resources << /Font << /F1 3 0 R >> >> >>"
        ).encode("ascii")
        content_obj = (
            f"<< /Length {len(stream)} >>\nstream\n".encode("ascii")
            + stream
            + b"\nendstream"
        )
        objects.append(page_dict)
        objects.append(content_obj)

    out = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = [0]
    for obj_num, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out.extend(f"{obj_num} 0 obj\n".encode("ascii"))
        out.extend(body)
        out.extend(b"\nendobj\n")

    xref_offset = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        out.extend(f"{offset:010d} 00000 n \n".encode("ascii"))

    out.extend(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref_offset}\n%%EOF\n"
        ).encode("ascii")
    )
    return bytes(out)


class TestDefaultCategories(unittest.TestCase):
    def test_default_categories_contains_expected_entries(self) -> None:
        self.assertIsInstance(DEFAULT_CATEGORIES, list)
        self.assertGreater(len(DEFAULT_CATEGORIES), 0)
        for expected in (
            "Documents",
            "Images",
            "Archives",
            "Installers",
            "Code",
            "Finance",
            "Misc",
        ):
            self.assertIn(expected, DEFAULT_CATEGORIES)


class TestResolveSafePath(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.root = self.base / "downloads"
        self.root.mkdir()
        self.outside = self.base / "outside.txt"
        self.outside.write_text("secret", encoding="utf-8")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_allows_simple_relative_file(self) -> None:
        resolved = resolve_safe_path(self.root, "notes.txt")
        self.assertEqual(resolved, (self.root / "notes.txt").resolve())

    def test_allows_nested_relative_path(self) -> None:
        resolved = resolve_safe_path(self.root, "Finance/2026/tax.pdf")
        self.assertEqual(resolved, (self.root / "Finance/2026/tax.pdf").resolve())

    def test_allows_normalized_path_staying_inside_root(self) -> None:
        resolved = resolve_safe_path(self.root, "sub/../notes.txt")
        self.assertEqual(resolved, (self.root / "notes.txt").resolve())

    def test_rejects_parent_directory_traversal(self) -> None:
        with self.assertRaises((ValueError, PermissionError)):
            resolve_safe_path(self.root, "../outside.txt")

    def test_rejects_nested_parent_directory_traversal(self) -> None:
        with self.assertRaises((ValueError, PermissionError)):
            resolve_safe_path(self.root, "a/b/../../../outside.txt")

    def test_rejects_absolute_path_outside_root(self) -> None:
        with self.assertRaises((ValueError, PermissionError)):
            resolve_safe_path(self.root, str(self.outside.resolve()))

    def test_rejects_sibling_prefix_bypass(self) -> None:
        sibling = self.base / "downloads_evil"
        sibling.mkdir()
        with self.assertRaises((ValueError, PermissionError)):
            resolve_safe_path(self.root, "../downloads_evil/payload.txt")

    def test_rejects_symlink_escaping_root(self) -> None:
        escape_link = self.root / "escape.txt"
        escape_link.symlink_to(self.outside)
        with self.assertRaises((ValueError, PermissionError)):
            resolve_safe_path(self.root, "escape.txt")

    def test_allows_symlink_staying_inside_root(self) -> None:
        target = self.root / "real.txt"
        target.write_text("hello", encoding="utf-8")
        internal_link = self.root / "link.txt"
        internal_link.symlink_to(target)

        resolved = resolve_safe_path(self.root, "link.txt")
        self.assertEqual(resolved, target.resolve())


class TestListFiles(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _create_file(self, name: str, content: bytes, mtime: float) -> Path:
        path = self.root / name
        path.write_bytes(content)
        os.utime(path, (mtime, mtime))
        return path

    def test_empty_directory_returns_empty_list(self) -> None:
        self.assertEqual(list_files(self.root), [])

    def test_returns_required_metadata_fields(self) -> None:
        content = b"hello world"
        self._create_file("report.txt", content, mtime=1_700_000_000)

        files = list_files(self.root)
        self.assertEqual(len(files), 1)

        entry = files[0]
        self.assertEqual(entry["filename"], "report.txt")
        self.assertEqual(entry["extension"].lower().lstrip("."), "txt")
        self.assertEqual(entry["size_bytes"], len(content))
        # modified_iso should be a valid ISO-8601 timestamp string
        self.assertIsInstance(entry["modified_iso"], str)
        datetime.fromisoformat(entry["modified_iso"])

    def test_excludes_hidden_files_and_directories(self) -> None:
        self._create_file("visible.txt", b"ok", mtime=1_700_000_100)
        self._create_file(".DS_Store", b"hidden", mtime=1_700_000_200)
        self._create_file(".organizer_undo.json", b"{}", mtime=1_700_000_300)
        sub = self.root / "Documents"
        sub.mkdir()
        (sub / "nested.txt").write_text("nested", encoding="utf-8")

        files = list_files(self.root)
        self.assertEqual([f["filename"] for f in files], ["visible.txt"])

    def test_orders_newest_first_and_respects_limit(self) -> None:
        self._create_file("oldest.txt", b"1", mtime=1_700_000_100)
        self._create_file("middle.txt", b"2", mtime=1_700_000_200)
        self._create_file("newest.txt", b"3", mtime=1_700_000_300)
        self._create_file("second_newest.txt", b"4", mtime=1_700_000_250)

        files = list_files(self.root, limit=3)
        self.assertEqual(
            [f["filename"] for f in files],
            ["newest.txt", "second_newest.txt", "middle.txt"],
        )

    def test_default_limit_caps_at_25(self) -> None:
        for i in range(30):
            self._create_file(f"file_{i:02d}.txt", b"x", mtime=1_700_000_000 + i)

        files = list_files(self.root)
        self.assertEqual(len(files), 25)
        self.assertEqual(files[0]["filename"], "file_29.txt")
        self.assertEqual(files[-1]["filename"], "file_05.txt")


class TestListExistingFolders(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_empty_directory_returns_empty_list(self) -> None:
        self.assertEqual(list_existing_folders(self.root), [])

    def test_returns_only_non_hidden_top_level_subdirectories(self) -> None:
        (self.root / "Finance").mkdir()
        (self.root / "Finance" / "2026").mkdir()
        (self.root / "Images").mkdir()
        (self.root / ".hidden_dir").mkdir()
        (self.root / "notes.txt").write_text("not a folder", encoding="utf-8")

        folders = list_existing_folders(self.root)
        self.assertEqual(set(folders), {"Finance", "Images"})
        self.assertEqual(len(folders), 2)


class TestPeekFile(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.root = self.base / "downloads"
        self.root.mkdir()
        self.outside = self.base / "secret.txt"
        self.outside.write_text("top secret", encoding="utf-8")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_reads_plain_text_file(self) -> None:
        (self.root / "note.txt").write_text("Quarterly budget review", encoding="utf-8")
        preview = peek_file(self.root, "note.txt")
        self.assertIn("Quarterly budget review", preview)

    def test_reads_code_csv_and_json_files(self) -> None:
        (self.root / "script.py").write_text("def greet():\n    return 'hi'\n", encoding="utf-8")
        (self.root / "data.csv").write_text("item,amount\nCoffee,4.50\n", encoding="utf-8")
        (self.root / "config.json").write_text(
            json.dumps({"project": "organize-me"}), encoding="utf-8"
        )

        self.assertIn("def greet", peek_file(self.root, "script.py"))
        self.assertIn("Coffee,4.50", peek_file(self.root, "data.csv"))
        self.assertIn("organize-me", peek_file(self.root, "config.json"))

    def test_truncates_output_to_max_chars(self) -> None:
        long_text = "A" * 1000
        (self.root / "long.txt").write_text(long_text, encoding="utf-8")

        preview = peek_file(self.root, "long.txt", max_chars=120)
        self.assertIsInstance(preview, str)
        self.assertIn("A" * 100, preview)
        self.assertLess(len(preview), len(long_text))
        self.assertLessEqual(len(preview), 200)

    def test_skips_binary_files_without_crashing(self) -> None:
        binary_payload = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\xff\xfe\xfd\x00"
        (self.root / "screenshot.png").write_bytes(binary_payload)

        preview = peek_file(self.root, "screenshot.png")
        self.assertIsInstance(preview, str)
        self.assertNotIn("\x00", preview)

    def test_rejects_path_traversal(self) -> None:
        with self.assertRaises((ValueError, PermissionError)):
            peek_file(self.root, "../secret.txt")

    def test_rejects_symlink_escaping_root(self) -> None:
        link = self.root / "leak.txt"
        link.symlink_to(self.outside)
        with self.assertRaises((ValueError, PermissionError)):
            peek_file(self.root, "leak.txt")

    @unittest.skipUnless(HAS_PYPDF, "pypdf is not installed")
    def test_reads_first_page_of_pdf(self) -> None:
        pdf_bytes = _build_minimal_pdf(
            ["Invoice 2026 Page One", "Second Page Content"]
        )
        (self.root / "invoice.pdf").write_bytes(pdf_bytes)

        preview = peek_file(self.root, "invoice.pdf")
        self.assertIn("Invoice 2026 Page One", preview)
        self.assertNotIn("Second Page Content", preview)


class TestGetToolSchemas(unittest.TestCase):
    def test_returns_ollama_compatible_schemas_for_all_four_tools(self) -> None:
        schemas = get_tool_schemas()
        self.assertIsInstance(schemas, list)

        by_name: dict[str, dict] = {}
        for schema in schemas:
            self.assertEqual(schema.get("type"), "function")
            fn = schema.get("function")
            self.assertIsInstance(fn, dict)
            name = fn.get("name")
            self.assertIsInstance(name, str)
            self.assertIsInstance(fn.get("description"), str)
            self.assertTrue(fn["description"].strip())

            params = fn.get("parameters")
            self.assertIsInstance(params, dict)
            self.assertEqual(params.get("type"), "object")
            self.assertIsInstance(params.get("properties"), dict)
            by_name[name] = fn

        expected_names = {
            "list_files",
            "list_existing_folders",
            "peek_file",
            "submit_plan",
        }
        self.assertEqual(set(by_name.keys()), expected_names)

        # peek_file must require a filename parameter
        peek_params = by_name["peek_file"]["parameters"]
        self.assertIn("filename", peek_params["properties"])
        self.assertIn("filename", peek_params.get("required", []))

        # submit_plan must accept an array of plan items
        submit_params = by_name["submit_plan"]["parameters"]
        array_props = [
            prop
            for prop in submit_params["properties"].values()
            if isinstance(prop, dict) and prop.get("type") == "array"
        ]
        self.assertGreaterEqual(len(array_props), 1)


if __name__ == "__main__":
    unittest.main()
