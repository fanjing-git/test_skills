#!/usr/bin/env python3
"""Step 06: validate report.md heading tree against report-template.md."""

from __future__ import annotations

import argparse
import sys
from dataclasses import replace
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
if str(SKILL_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILL_ROOT))

from scripts.lib.config import ConfigError, LoadAppConfig
from scripts.lib.logger import SetupLogger
from scripts.lib.validate_service import RunValidate, ValidateReportError

LOGGER = SetupLogger("store_voice_qc.06_validate")


def BuildArgumentParser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Validate rendered report Markdown heading structure",
    )
    parser.add_argument(
        "report_md",
        type=Path,
        help="Path to rendered report Markdown",
    )
    parser.add_argument(
        "--template-path",
        type=Path,
        default=None,
        help="Override report-template.md path",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Override output directory for validate_result.json",
    )
    parser.add_argument(
        "--result-path",
        type=Path,
        default=None,
        help="Override validate_result.json path",
    )
    parser.add_argument(
        "--baseline",
        type=Path,
        default=None,
        help="Baseline report.md for Phase5-3 heading stability comparison",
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

    try:
        result = RunValidate(
            config=config,
            report_markdown_path=args.report_md.resolve(),
            template_path=args.template_path.resolve() if args.template_path else None,
            result_path=args.result_path.resolve() if args.result_path else None,
            baseline_report_path=args.baseline.resolve() if args.baseline else None,
        )
    except ValidateReportError as exc:
        LOGGER.error("%s", exc)
        return 1
    except OSError as exc:
        LOGGER.error("File system error: %s", exc)
        return 1

    return 0 if result.valid else 1


if __name__ == "__main__":
    sys.exit(Main())
