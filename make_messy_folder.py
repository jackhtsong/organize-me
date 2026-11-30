#!/usr/bin/env python3
"""Generate a realistic fake Downloads folder for safe local testing."""

import os
import sys
import time
from pathlib import Path

DEFAULT_TEST_DIR = Path("test_downloads")


def _make_minimal_pdf(text: str) -> bytes:
    """Build a tiny, valid single-page PDF 1.4 containing `text`."""
    safe_text = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 72 720 Td ({safe_text}) Tj ET".encode("latin-1", errors="replace")

    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        (
            b"3 0 obj\n"
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\n"
            b"endobj\n"
        ),
        (
            f"4 0 obj\n<< /Length {len(stream)} >>\nstream\n".encode("ascii")
            + stream
            + b"\nendstream\nendobj\n"
        ),
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
    ]

    header = b"%PDF-1.4\n"
    offsets: list[int] = []
    body = bytearray(header)
    for obj in objects:
        offsets.append(len(body))
        body.extend(obj)

    xref_pos = len(body)
    body.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    body.extend(b"0000000000 65535 f \n")
    for offset in offsets:
        body.extend(f"{offset:010d} 00000 n \n".encode("ascii"))

    body.extend(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF\n"
        ).encode("ascii")
    )
    return bytes(body)


def create_messy_folder(target: Path = DEFAULT_TEST_DIR) -> None:
    """Populate `target` with sample invoices, notes, CSVs, screenshots, and installers."""
    target = Path(target)
    target.mkdir(parents=True, exist_ok=True)

    # Pre-create a couple of existing folders so the agent can demonstrate reuse.
    (target / "Documents").mkdir(exist_ok=True)
    (target / "Images").mkdir(exist_ok=True)

    text_files: dict[str, str] = {
        "notes.txt": (
            "Q4 Product Planning Notes\n"
            "- Finalize organizer agent tool schemas\n"
            "- Test undo workflow on sample downloads\n"
        ),
        "meeting_todo.md": (
            "# Weekly Sync\n"
            "- [ ] Review budget spreadsheet\n"
            "- [ ] Share release notes with team\n"
        ),
        "expenses_nov.csv": (
            "date,vendor,category,amount\n"
            "2026-11-02,CloudHost,Infrastructure,49.00\n"
            "2026-11-08,Coffee Roasters,Meals,14.50\n"
            "2026-11-15,Acme Electric,Utilities,128.45\n"
        ),
        "bank_export.json": (
            '{"account": "checking", "month": "2026-11", '
            '"transactions": [{"vendor": "Acme Electric", "amount": -128.45}]}\n'
        ),
        "quick_script.py": (
            "def greet(name: str) -> str:\n"
            "    return f'Hello, {name}!'\n"
        ),
        "deploy.sh": "#!/usr/bin/env bash\necho 'Deploying release...'\n",
        "random_thoughts.txt": "Remember to water the plants and renew library books.\n",
    }

    pdf_files: dict[str, str] = {
        "scan_001.pdf": "Acme Electric Co. Monthly Utility Invoice #4821 Amount Due: $128.45 Due: 2026-11-15",
        "doc_final_v2.pdf": "2026 W-2 Wage and Tax Statement - Federal Income Tax Withheld",
        "boarding_pass.pdf": "Flight Confirmation UA 419 - Denver DEN to San Francisco SFO",
    }

    binary_files: dict[str, bytes] = {
        "Screenshot 2026-11-10 at 2.14.09 PM.png": b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDRfake",
        "IMG_4829.jpg": b"\xff\xd8\xff\xe0\x00\x10JFIF\x00fakejpeg",
        "logo_transparent.png": b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDRlogo",
        "project_backup_2026.zip": b"PK\x03\x04\x14\x00\x00\x00fakezip",
        "dataset_v3.tar.gz": b"\x1f\x8b\x08\x00fakegzip",
        "VisualStudioCode-darwin-arm64.dmg": b"\x00\x01\x02\x03fakedmginstaller",
        "ollama-installer.pkg": b"xar!\x00\x1cfakepkginstaller",
        ".DS_Store": b"\x00\x00\x00\x01Bud1hidden",
    }

    now = time.time()
    step = 0

    for name, content in text_files.items():
        path = target / name
        path.write_text(content, encoding="utf-8")
        ts = now - step * 3600
        os.utime(path, (ts, ts))
        step += 1

    for name, pdf_text in pdf_files.items():
        path = target / name
        path.write_bytes(_make_minimal_pdf(pdf_text))
        ts = now - step * 3600
        os.utime(path, (ts, ts))
        step += 1

    for name, raw in binary_files.items():
        path = target / name
        path.write_bytes(raw)
        ts = now - step * 3600
        os.utime(path, (ts, ts))
        step += 1

    total = len(text_files) + len(pdf_files) + len(binary_files) - 1
    print(f"Created {total} sample files (plus 2 existing folders) in {target.resolve()}")


if __name__ == "__main__":
    dest = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_TEST_DIR
    create_messy_folder(dest)
