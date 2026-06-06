#!/usr/bin/env python3
"""Step 07: export output/report.md to PDF via weasyprint (optional bonus step)."""

from __future__ import annotations

import argparse
import sys
from dataclasses import replace
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
if str(SKILL_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILL_ROOT))

from scripts.lib.config import ConfigError, LoadAppConfig
from scripts.lib.export_pdf_service import (
    ExportPdfValidationError,
    RunExportPdf,
)
from scripts.lib.logger import SetupLogger

LOGGER = SetupLogger("store_voice_qc.07_export_pdf")


def BuildArgumentParser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Export rendered report Markdown to PDF (failure does not modify report.md)",
    )
    parser.add_argument(
        "report_md",
        type=Path,
        nargs="?",
        default=None,
        help="Path to report Markdown (default: output/report.md)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Override output directory for report.pdf / pdf_error.log",
    )
    parser.add_argument(
        "--pdf-path",
        type=Path,
        default=None,
        help="Override output PDF path",
    )
    parser.add_argument(
        "--error-log-path",
        type=Path,
        default=None,
        help="Override pdf_error.log path",
    )
    return parser


def Main(argv: list[str] | None = None) -> int:
    parser = BuildArgumentParser()
    args = parser.parse_args(argv)

    try:
        config = LoadAppConfig()
    except ConfigError as exc:
        LOGGER.error("Configuration error: %s", exc)
        return 2

    if args.output_dir is not None:
        config = replace(
            config,
            pipeline=replace(config.pipeline, output_dir=args.output_dir.resolve()),
        )

    report_md = (
        args.report_md.resolve()
        if args.report_md is not None
        else (config.pipeline.output_dir / "report.md")
    )

    try:
        result = RunExportPdf(
            config=config,
            report_markdown_path=report_md,
            pdf_path=args.pdf_path.resolve() if args.pdf_path else None,
            error_log_path=args.error_log_path.resolve() if args.error_log_path else None,
        )
    except ExportPdfValidationError as exc:
        LOGGER.error("%s", exc)
        return 1
    except OSError as exc:
        LOGGER.error("File system error: %s", exc)
        return 1

    if result.success:
        LOGGER.info("PDF export completed successfully")
        return 0

    LOGGER.error("PDF export failed; see %s", result.error_log_path)
    return 1


if __name__ == "__main__":
    sys.exit(Main())
