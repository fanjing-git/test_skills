"""Jinja2 report rendering from report.json + report-template.md."""

from __future__ import annotations

import json
from pathlib import Path

from jinja2 import Environment, TemplateError

from scripts.lib.config import AppConfig
from scripts.lib.logger import SetupLogger
from scripts.lib.models import ParseReportDict, ReportDocument

LOGGER = SetupLogger("store_voice_qc.render")


class RenderValidationError(Exception):
    """Raised when report or template inputs are missing or invalid."""


def BuildJinjaEnvironment() -> Environment:
    """Create a Jinja2 environment for Markdown rendering."""
    return Environment(
        autoescape=False,
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
    )


def LoadReportDocument(report_path: Path) -> ReportDocument:
    """Load and validate report.json."""
    if not report_path.is_file():
        raise RenderValidationError(f"Report JSON not found: {report_path}")
    try:
        payload = json.loads(report_path.read_text(encoding="utf-8"))
        return ParseReportDict(payload)
    except (json.JSONDecodeError, ValueError) as exc:
        raise RenderValidationError(f"Invalid report JSON: {report_path}") from exc


def RenderReportMarkdown(report: ReportDocument, template_path: Path) -> str:
    """Render report-template.md with report data."""
    if not template_path.is_file():
        raise RenderValidationError(f"Report template not found: {template_path}")
    environment = BuildJinjaEnvironment()
    template_source = template_path.read_text(encoding="utf-8")
    try:
        template = environment.from_string(template_source)
        rendered = template.render(report=report.model_dump())
    except TemplateError as exc:
        raise RenderValidationError(f"Template render failed: {exc}") from exc
    if not rendered.strip():
        raise RenderValidationError("Rendered report is empty.")
    return rendered


def WriteReportMarkdown(output_path: Path, content: str) -> None:
    """Write rendered Markdown report."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(content, encoding="utf-8")


def ExtractH2Headings(markdown: str) -> list[str]:
    """Extract level-2 heading titles from Markdown."""
    headings: list[str] = []
    for line in markdown.splitlines():
        if line.startswith("## "):
            headings.append(line[3:].strip())
    return headings


def RunRender(
    config: AppConfig,
    report_path: Path | None = None,
    template_path: Path | None = None,
    output_path: Path | None = None,
) -> Path:
    """Render report.json to output/report.md."""
    resolved_report = report_path or (
        config.pipeline.workspace_dir / "analysis" / "report.json"
    )
    resolved_template = template_path or config.pipeline.template_file
    resolved_output = output_path or (config.pipeline.output_dir / "report.md")

    report = LoadReportDocument(resolved_report)
    markdown = RenderReportMarkdown(report, resolved_template)
    WriteReportMarkdown(resolved_output, markdown)
    LOGGER.info("Rendered report -> %s", resolved_output)
    return resolved_output
