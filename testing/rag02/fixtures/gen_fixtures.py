#!/usr/bin/env python3
"""Deterministic synthetic binary fixtures (PDF, DOCX) for HAAI RAG tests.

Standard library only, so any host with Python can regenerate the committed
artifacts byte-identically:

    python3 testing/rag02/fixtures/gen_fixtures.py

All content is fictional (invented cluster names) and safe to publish.
"""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

FIXTURES_DIR = Path(__file__).resolve().parent
_RAG04_FIXTURES = FIXTURES_DIR.parent.parent / "rag04" / "fixtures"

_DOCX_DATE = (2026, 1, 1, 0, 0, 0)


def _escape_pdf_text(text: str) -> str:
    return (
        text.replace("\\", r"\\")
        .replace("(", r"\(")
        .replace(")", r"\)")
    )


def make_pdf(lines_by_page: list[list[str]]) -> bytes:
    """Build a small but valid multi-page PDF whose pages contain the given
    text lines (Helvetica, one line below the other).

    Object numbering: 1 = catalog, 2 = pages, 3 = font, then per page
    (4 + 2i) = page object and (5 + 2i) = content stream.
    """

    n_pages = len(lines_by_page)
    objects: list[bytes] = [b""]  # index 0 unused; objects are 1-based

    def add(body: bytes) -> int:
        objects.append(body)
        return len(objects) - 1

    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(n_pages))
    catalog = add(b"<< /Type /Catalog /Pages 2 0 R >>")
    pages = add(f"<< /Type /Pages /Kids [{kids}] /Count {n_pages} >>".encode())
    font = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    assert (catalog, pages, font) == (1, 2, 3)

    for page_index, lines in enumerate(lines_by_page):
        parts = [b"BT", b"/F1 11 Tf", b"72 720 Td", b"14 TL"]
        for line in lines:
            parts.append(f"({_escape_pdf_text(line)}) Tj".encode())
            parts.append(b"T*")
        parts.append(b"ET")
        stream = b"\n".join(parts)
        page_obj = add(
            (
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                f"/Resources << /Font << /F1 3 0 R >> >> "
                f"/Contents {5 + 2 * page_index} 0 R >>"
            ).encode()
        )
        content_obj = add(
            b"<< /Length "
            + str(len(stream)).encode()
            + b" >>\nstream\n"
            + stream
            + b"\nendstream"
        )
        assert page_obj == 4 + 2 * page_index
        assert content_obj == 5 + 2 * page_index
        _ = content_obj

    out = bytearray(b"%PDF-1.4\n")
    offsets = [0] * len(objects)
    for number, body in enumerate(objects[1:], start=1):
        offsets[number] = len(out)
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref_offset = len(out)
    out += f"xref\n0 {len(objects)}\n".encode()
    out += b"0000000000 65535 f \n"
    for number in range(1, len(objects)):
        out += f"{offsets[number]:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objects)} /Root 1 0 R >>\nstartxref\n"
        f"{xref_offset}\n%%EOF\n"
    ).encode()
    return bytes(out)


def make_docx(paragraphs: list[str]) -> bytes:
    """Build a minimal valid .docx with one paragraph per string."""

    body = []
    for paragraph in paragraphs:
        escaped = (
            paragraph.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
        )
        body.append(f"<w:p><w:r><w:t xml:space=\"preserve\">{escaped}</w:t></w:r></w:p>")
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<w:document '
        'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f'<w:body>{"".join(body)}</w:body></w:document>'
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        "</Types>"
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="word/document.xml"/>'
        "</Relationships>"
    )

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        _writestr(archive, "[Content_Types].xml", content_types)
        _writestr(archive, "_rels/.rels", rels)
        _writestr(archive, "word/document.xml", document)
    return buffer.getvalue()


def _writestr(archive: zipfile.ZipFile, name: str, text: str) -> None:
    info = zipfile.ZipInfo(name, date_time=_DOCX_DATE)
    archive.writestr(info, text, compress_type=zipfile.ZIP_DEFLATED)


ALPHA_GPU_GUIDE_PDF = make_pdf(
    [
        [
            "Cirrus GPU Guide (page 1)",
            "",
            "The Cirrus cluster provides twelve GPU nodes with four accelerators each.",
            "To request GPU resources in a batch job, add --gres=gpu:2 to sbatch.",
            "GPU jobs must set a walltime with -t, for example -t 02:00:00.",
            "Each GPU node offers 256 gigabytes of host memory.",
        ],
        [
            "Cirrus GPU Guide (page 2)",
            "",
            "GPU accounting is recorded per accelerator-hour.",
            "Use sacct -o JobID,AllocTRES,Elapsed to inspect GPU usage of finished jobs.",
            "Applications must be built with the matching CUDA toolkit module.",
        ],
    ]
)

ALPHA_ONBOARDING_DOCX = make_docx(
    [
        "Cirrus Onboarding Guide",
        "Welcome to the Cirrus cluster. This guide summarizes first steps for new users.",
        "Your account becomes active after the administrator approves your project request.",
        "Two-factor authentication is required for all logins.",
        "For support, write to helpdesk@cirrus.example.org and include your project ID.",
        "Monthly maintenance windows are announced on the user portal one week ahead.",
    ]
)

RAG04_GPU_PDF = make_pdf(
    [
        [
            "Vertex GPU Scheduling Reference (page 1)",
            "",
            "GPU partitions on Vertex require exclusive node access by default.",
            "Request accelerators with #SBATCH --gres=gpu:4 in your submission script.",
        ],
    ]
)

RAG04_STORAGE_PDF = make_pdf(
    [
        [
            "Stratus Data Transfer Guide (page 1)",
            "",
            "Use rsync over SSH to move datasets to the Stratus scratch filesystem.",
            "Globus endpoints are available for transfers larger than one terabyte.",
        ],
    ]
)


def write_binary_fixtures() -> list[Path]:
    written: list[Path] = []

    targets = [
        (FIXTURES_DIR / "bundle_alpha" / "docs" / "gpu_guide.pdf", ALPHA_GPU_GUIDE_PDF),
        (FIXTURES_DIR / "bundle_alpha" / "docs" / "onboarding.docx", ALPHA_ONBOARDING_DOCX),
        (FIXTURES_DIR / "broken_files" / "broken.pdf", b"%PDF-1.4\nnot a real object graph\n%%EOF\n"),
        (_RAG04_FIXTURES / "bundle_gpu" / "docs" / "gpu_scheduling.pdf", RAG04_GPU_PDF),
        (_RAG04_FIXTURES / "bundle_storage" / "docs" / "data_transfer.pdf", RAG04_STORAGE_PDF),
    ]
    for path, payload in targets:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)
        written.append(path)
    return written


def main() -> int:
    for path in write_binary_fixtures():
        print(f"wrote {path.relative_to(FIXTURES_DIR.parent.parent.parent)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
