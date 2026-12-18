#!/usr/bin/env python3
"""Deterministic synthetic PDF fixtures for the HAAI RAG-05 tests.

Standard library only, mirroring the RAG-02 fixture generator (which adapted
the same minimal PDF builder), so any host with Python can regenerate the
committed artifacts byte-identically:

    python3 testing/rag05/fixtures/gen_fixtures.py

All content is fictional (invented cluster names) and safe to publish.
"""

from __future__ import annotations

from pathlib import Path

FIXTURES_DIR = Path(__file__).resolve().parent


def _escape_pdf_text(text: str) -> str:
    return (
        text.replace("\\", r"\\")
        .replace("(", r"\(")
        .replace(")", r"\)")
    )


def make_pdf(lines_by_page: list[list[str]]) -> bytes:
    """Build a small but valid multi-page PDF whose pages contain the given
    text lines (Helvetica, one line below the other)."""

    n_pages = len(lines_by_page)
    objects: list[bytes] = [b""]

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


ALPHA_MAINTENANCE_PDF = make_pdf(
    [
        [
            "AlphaGrid Maintenance Calendar (page 1)",
            "",
            "AlphaGrid is taken offline for maintenance on the first Tuesday of",
            "each month between 07:00 and 11:00. During the window the scheduler",
            "drains all partitions and no new jobs are started. Running jobs are",
            "checkpointed by the operator when they support it.",
            "",
            "Emergency maintenance is announced at least 12 hours in advance on",
            "the message-of-the-day and by mail to all project owners. Storage",
            "services stay available during emergency windows unless the work",
            "concerns the storage fabric itself.",
        ],
        [
            "AlphaGrid Maintenance Calendar (page 2)",
            "",
            "Software stack updates happen inside the maintenance window. Modules",
            "are never removed without one release of deprecation notice.",
            "Long-term support releases of the compiler collection are kept for",
            "three years after their introduction.",
        ],
    ]
)

BETA_NETWORK_PDF = make_pdf(
    [
        [
            "BetaFlow Network Topology (page 1)",
            "",
            "BetaFlow compute nodes are connected by a 200 gigabit per second",
            "dragonfly network with adaptive routing. The login nodes and the",
            "workflow service sit in a separate administrative network that is",
            "reachable from the campus VPN only.",
            "",
            "Data transfer nodes dt1 and dt2 expose Globus collection endpoints",
            "for staging large datasets in and out of BetaFlow scratch. The",
            "transfer nodes share the scratch filesystem namespace, so no copy",
            "step is needed between transfer and compute.",
        ],
    ]
)


def write_binary_fixtures() -> list[Path]:
    written: list[Path] = []
    targets = [
        (
            FIXTURES_DIR / "cluster_alpha" / "docs" / "maintenance.pdf",
            ALPHA_MAINTENANCE_PDF,
        ),
        (
            FIXTURES_DIR / "cluster_beta" / "docs" / "network.pdf",
            BETA_NETWORK_PDF,
        ),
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
