"""Convert rendered report Markdown to PDF via weasyprint."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Callable

import markdown

from scripts.lib.config import AppConfig
from scripts.lib.logger import SetupLogger

LOGGER = SetupLogger("store_voice_qc.export_pdf")

DEFAULT_MSYS2_DLL_DIR = Path(r"C:\msys64\mingw64\bin")
GOBJECT_DLL_CANDIDATES: tuple[str, ...] = (
    "gobject-2.0-0.dll",
    "libgobject-2.0-0.dll",
)

PDF_STYLESHEET = """
@page {
    size: A4;
    margin: 2cm;
}
body {
    font-family: "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", sans-serif;
    font-size: 11pt;
    line-height: 1.5;
    color: #222;
}
h1 { font-size: 20pt; margin-top: 0; }
h2 {
    font-size: 14pt;
    margin-top: 1.4em;
    border-bottom: 1px solid #ccc;
    padding-bottom: 0.2em;
}
h3 { font-size: 12pt; margin-top: 1em; }
table {
    border-collapse: collapse;
    width: 100%;
    margin: 0.8em 0;
    font-size: 10pt;
}
th, td {
    border: 1px solid #bbb;
    padding: 0.35em 0.5em;
    vertical-align: top;
}
th { background: #f5f5f5; }
code, pre {
    font-family: Consolas, "Courier New", monospace;
    font-size: 9pt;
}
blockquote {
    border-left: 3px solid #ddd;
    margin-left: 0;
    padding-left: 1em;
    color: #555;
}
"""


class ExportPdfValidationError(Exception):
    """Raised when report Markdown input is missing or invalid."""


class ExportPdfDependencyError(Exception):
    """Raised when weasyprint or native dependencies are unavailable."""


@dataclass(frozen=True)
class ExportPdfResult:
    success: bool
    report_markdown_path: Path
    pdf_path: Path
    error_log_path: Path
    error_message: str | None = None


def LoadReportMarkdown(report_markdown_path: Path) -> str:
    """Load report Markdown content."""
    if not report_markdown_path.is_file():
        raise ExportPdfValidationError(
            f"Report Markdown not found: {report_markdown_path}",
        )
    content = report_markdown_path.read_text(encoding="utf-8").strip()
    if not content:
        raise ExportPdfValidationError(
            f"Report Markdown is empty: {report_markdown_path}",
        )
    return content


def ConvertMarkdownToHtml(markdown_text: str) -> str:
    """Convert Markdown body HTML fragment."""
    return markdown.markdown(
        markdown_text,
        extensions=["tables", "fenced_code", "sane_lists"],
    )


def ExtractDocumentTitle(markdown_text: str) -> str:
    """Extract the first level-1 heading as document title."""
    for line in markdown_text.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return "门店质检报告"


def BuildPdfHtmlDocument(markdown_text: str) -> str:
    """Wrap Markdown HTML in a printable document."""
    body_html = ConvertMarkdownToHtml(markdown_text)
    title = ExtractDocumentTitle(markdown_text)
    return (
        "<!DOCTYPE html>\n"
        '<html lang="zh-CN">\n'
        "<head>\n"
        f'  <meta charset="utf-8" />\n'
        f"  <title>{title}</title>\n"
        f"  <style>{PDF_STYLESHEET}</style>\n"
        "</head>\n"
        "<body>\n"
        f"{body_html}\n"
        "</body>\n"
        "</html>\n"
    )


def DirectoryHasGobjectDll(directory: Path) -> bool:
    """Return True when a directory contains a GObject runtime DLL."""
    return any((directory / candidate).is_file() for candidate in GOBJECT_DLL_CANDIDATES)


def GetCondaLibraryBinDir() -> Path | None:
    """Return the active conda env Library/bin path when available."""
    conda_prefix = os.getenv("CONDA_PREFIX", "").strip()
    if conda_prefix:
        candidate = Path(conda_prefix) / "Library" / "bin"
        if candidate.is_dir():
            return candidate
    prefix_bin = Path(sys.prefix) / "Library" / "bin"
    if prefix_bin.is_dir():
        return prefix_bin
    return None


def ResolveWeasyprintDllDirectories() -> str | None:
    """Resolve DLL search paths for weasyprint on Windows."""
    configured = os.getenv("WEASYPRINT_DLL_DIRECTORIES", "").strip()
    if configured:
        return configured

    conda_bin = GetCondaLibraryBinDir()
    if conda_bin is not None and DirectoryHasGobjectDll(conda_bin):
        return str(conda_bin)

    if DEFAULT_MSYS2_DLL_DIR.is_dir() and DirectoryHasGobjectDll(DEFAULT_MSYS2_DLL_DIR):
        return str(DEFAULT_MSYS2_DLL_DIR)
    return None


def EnsureWeasyprintDllDirectories() -> None:
    """Set WEASYPRINT_DLL_DIRECTORIES from conda env or MSYS2 fallback."""
    resolved = ResolveWeasyprintDllDirectories()
    if resolved and not os.getenv("WEASYPRINT_DLL_DIRECTORIES"):
        os.environ["WEASYPRINT_DLL_DIRECTORIES"] = resolved
        LOGGER.info("Using WeasyPrint DLL directory: %s", resolved)


def GetWeasyprintHtmlClass() -> Callable[..., object]:
    """Import weasyprint.HTML lazily so Markdown flow is not blocked at import time."""
    EnsureWeasyprintDllDirectories()
    try:
        from weasyprint import HTML
    except (ImportError, OSError) as exc:
        raise ExportPdfDependencyError(
            "weasyprint is unavailable. In conda env langchain-learn run: "
            "conda install -c conda-forge pango cairo && pip install -r requirements.txt. "
            "Optional fallback: MSYS2 mingw-w64-x86_64-pango with "
            "WEASYPRINT_DLL_DIRECTORIES=C:\\msys64\\mingw64\\bin. "
            "See https://doc.courtbouillon.org/weasyprint/stable/first_steps.html",
        ) from exc
    return HTML


def RenderPdfFromHtml(html_document: str, pdf_path: Path) -> None:
    """Render HTML document to PDF using weasyprint."""
    html_class = GetWeasyprintHtmlClass()
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    html_instance = html_class(string=html_document)
    html_instance.write_pdf(target=str(pdf_path))


def WritePdfErrorLog(error_log_path: Path, report_path: Path, error_message: str) -> None:
    """Persist PDF export failure details without blocking Markdown output."""
    error_log_path.parent.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    payload = (
        f"[{timestamp}] PDF export failed\n"
        f"report_md: {report_path}\n"
        f"error: {error_message}\n"
    )
    error_log_path.write_text(payload, encoding="utf-8")


def RunExportPdf(
    config: AppConfig,
    report_markdown_path: Path | None = None,
    pdf_path: Path | None = None,
    error_log_path: Path | None = None,
) -> ExportPdfResult:
    """Export report Markdown to PDF; failures are logged and do not modify report.md."""
    resolved_report = report_markdown_path or (config.pipeline.output_dir / "report.md")
    resolved_pdf = pdf_path or (config.pipeline.output_dir / "report.pdf")
    resolved_error_log = error_log_path or (config.pipeline.output_dir / "pdf_error.log")

    try:
        markdown_text = LoadReportMarkdown(resolved_report)
        html_document = BuildPdfHtmlDocument(markdown_text)
        RenderPdfFromHtml(html_document, resolved_pdf)
    except ExportPdfValidationError:
        raise
    except ExportPdfDependencyError as exc:
        message = str(exc)
        WritePdfErrorLog(resolved_error_log, resolved_report, message)
        LOGGER.error("PDF dependency error: %s", message)
        return ExportPdfResult(
            success=False,
            report_markdown_path=resolved_report,
            pdf_path=resolved_pdf,
            error_log_path=resolved_error_log,
            error_message=message,
        )
    except Exception as exc:
        message = f"{type(exc).__name__}: {exc}"
        WritePdfErrorLog(resolved_error_log, resolved_report, message)
        LOGGER.error("PDF export failed: %s", message)
        return ExportPdfResult(
            success=False,
            report_markdown_path=resolved_report,
            pdf_path=resolved_pdf,
            error_log_path=resolved_error_log,
            error_message=message,
        )

    if resolved_error_log.is_file():
        resolved_error_log.unlink()

    LOGGER.info("Exported PDF -> %s", resolved_pdf)
    return ExportPdfResult(
        success=True,
        report_markdown_path=resolved_report,
        pdf_path=resolved_pdf,
        error_log_path=resolved_error_log,
        error_message=None,
    )
