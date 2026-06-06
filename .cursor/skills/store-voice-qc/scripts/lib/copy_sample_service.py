"""Copy and desensitize rendered reports for delivery examples."""

from __future__ import annotations

import re
from pathlib import Path

from scripts.lib.config import AppConfig
from scripts.lib.logger import SetupLogger

LOGGER = SetupLogger("store_voice_qc.copy_sample")

PHONE_PATTERN = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
EMAIL_PATTERN = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
ID_CARD_PATTERN = re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)")


class CopySampleValidationError(Exception):
    """Raised when source report markdown is missing or invalid."""


def LoadReportMarkdown(report_markdown_path: Path) -> str:
    """Load rendered report markdown."""
    if not report_markdown_path.is_file():
        raise CopySampleValidationError(
            f"Source report not found: {report_markdown_path}",
        )
    content = report_markdown_path.read_text(encoding="utf-8").strip()
    if not content:
        raise CopySampleValidationError(
            f"Source report is empty: {report_markdown_path}",
        )
    return content


def DesensitizeReportMarkdown(content: str) -> str:
    """Apply lightweight desensitization for sample delivery."""
    redacted = PHONE_PATTERN.sub("[手机号已脱敏]", content)
    redacted = EMAIL_PATTERN.sub("[邮箱已脱敏]", redacted)
    redacted = ID_CARD_PATTERN.sub("[证件号已脱敏]", redacted)
    return redacted


def WriteSampleReport(output_path: Path, content: str) -> None:
    """Write sample report markdown."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(content + "\n", encoding="utf-8")


def RunCopySampleReport(
    config: AppConfig,
    report_markdown_path: Path | None = None,
    sample_output_path: Path | None = None,
) -> Path:
    """Copy output/report.md to examples/sample_report.md with desensitization."""
    resolved_source = report_markdown_path or (config.pipeline.output_dir / "report.md")
    resolved_target = sample_output_path or (config.skill_root / "examples" / "sample_report.md")
    markdown = LoadReportMarkdown(resolved_source)
    sanitized = DesensitizeReportMarkdown(markdown)
    WriteSampleReport(resolved_target, sanitized)
    LOGGER.info("Copied sample report -> %s", resolved_target)
    return resolved_target
