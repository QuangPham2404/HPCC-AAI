"""Document loading for the supported bundle formats.

Formats and loaders (RAG-DESIGN.md §2, §5.1; RAG-02 task):

- ``txt``  — LangChain ``TextLoader`` (UTF-8, strict; decode failures are
  explicit errors rather than silent mojibake)
- ``md``   — HAAI ``MarkdownTextLoader``: renders Markdown to HTML with the
  canonical ``markdown`` package, then extracts plain text
- ``rst``  — HAAI ``RSTTextLoader``: renders reStructuredText to HTML with
  ``docutils`` (errors halt loading), then extracts plain text
- ``pdf``  — LangChain ``PyPDFLoader`` (pypdf); provides per-chunk ``page``
  and ``total_pages`` metadata
- ``docx`` — LangChain ``Docx2txtLoader`` (docx2txt)

The Markdown and reStructuredText loaders follow the LangChain loader
interface (``langchain_core.document_loaders.BaseLoader``) but use small,
pure-Python canonical parsers instead of ``unstructured``: the ``unstructured``
distribution required by ``UnstructuredMarkdownLoader``/
``UnstructuredRSTLoader`` currently pulls in several hundred megabytes of
transitive dependencies (spaCy, numba, llvmlite, pypandoc-binary), which is
disproportionate for the PoC baseline. The loader registry is the single
point where additional parsers can be introduced later.
"""

from __future__ import annotations

from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import markdown as _markdown
from docutils.core import publish_string
from langchain_community.document_loaders import Docx2txtLoader, PyPDFLoader, TextLoader
from langchain_core.documents import Document
from langchain_core.document_loaders import BaseLoader

from .errors import DocumentLoadError

_BLOCK_TAGS = {
    "address", "article", "aside", "blockquote", "br", "caption", "dd", "div",
    "dl", "dt", "fieldset", "figcaption", "figure", "footer", "h1", "h2", "h3",
    "h4", "h5", "h6", "header", "hr", "li", "main", "nav", "ol", "p", "pre",
    "section", "table", "tbody", "td", "tfoot", "th", "thead", "tr", "ul",
}
_SKIPPED_TAGS = {"script", "style", "head", "title"}


class _HTMLTextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._pieces: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _SKIPPED_TAGS:
            self._skip_depth += 1
        elif tag in _BLOCK_TAGS:
            self._pieces.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIPPED_TAGS:
            self._skip_depth = max(0, self._skip_depth - 1)
        elif tag in _BLOCK_TAGS:
            self._pieces.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            self._pieces.append(data)

    def text(self) -> str:
        raw = "".join(self._pieces)
        lines = [line.strip() for line in raw.splitlines()]
        return "\n".join(line for line in lines if line)


def html_to_text(html: str) -> str:
    extractor = _HTMLTextExtractor()
    extractor.feed(html)
    extractor.close()
    return extractor.text()


def _read_utf8(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise DocumentLoadError(
            f"{path}: not valid UTF-8 text ({exc}); convert the file or remove it "
            f"from the bundle"
        ) from exc
    except OSError as exc:
        raise DocumentLoadError(f"{path}: cannot read file: {exc}") from exc


class MarkdownTextLoader(BaseLoader):
    """Load a Markdown file as plain text via HTML rendering."""

    def __init__(self, file_path: str | Path):
        self.file_path = str(file_path)

    def load(self) -> list[Document]:
        path = Path(self.file_path)
        text = _read_utf8(path)
        rendered = _markdown.markdown(text)
        return [
            Document(
                page_content=html_to_text(rendered),
                metadata={"source": self.file_path},
            )
        ]


class RSTTextLoader(BaseLoader):
    """Load a reStructuredText file as plain text via docutils."""

    def __init__(self, file_path: str | Path):
        self.file_path = str(file_path)

    def load(self) -> list[Document]:
        path = Path(self.file_path)
        text = _read_utf8(path)
        try:
            rendered = publish_string(
                text,
                writer_name="html5",
                settings_overrides={"halt_level": 3, "report_level": 5},
            )
        except Exception as exc:
            raise DocumentLoadError(
                f"{path}: reStructuredText parsing failed: {exc}"
            ) from exc
        if isinstance(rendered, bytes):
            rendered = rendered.decode("utf-8")
        return [
            Document(
                page_content=html_to_text(rendered),
                metadata={"source": self.file_path},
            )
        ]


def _wrap_loader_errors(path: Path, load: Any) -> list[Document]:
    try:
        return load()
    except DocumentLoadError:
        raise
    except Exception as exc:
        raise DocumentLoadError(
            f"{path}: loading failed ({type(exc).__name__}: {exc})"
        ) from exc


def load_document(path: str | Path, fmt: str) -> list[Document]:
    """Load one document file with the loader registered for ``fmt``.

    Raises DocumentLoadError with the file path for any unreadable or
    unparseable file; unsupported formats are rejected because they never
    reach this function (see ingest.discover_documents).
    """

    file_path = Path(path)
    if fmt == "txt":
        return _wrap_loader_errors(
            file_path, lambda: TextLoader(str(file_path)).load()
        )
    if fmt == "md":
        return _wrap_loader_errors(
            file_path, lambda: MarkdownTextLoader(file_path).load()
        )
    if fmt == "rst":
        return _wrap_loader_errors(
            file_path, lambda: RSTTextLoader(file_path).load()
        )
    if fmt == "pdf":
        return _wrap_loader_errors(
            file_path, lambda: PyPDFLoader(str(file_path)).load()
        )
    if fmt == "docx":
        return _wrap_loader_errors(
            file_path, lambda: Docx2txtLoader(str(file_path)).load()
        )
    raise DocumentLoadError(f"{file_path}: unsupported format {fmt!r}")
