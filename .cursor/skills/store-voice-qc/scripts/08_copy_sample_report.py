#!/usr/bin/env python3
"""Step 08: copy output/report.md to examples/sample_report.md with desensitization."""

from __future__ import annotations

import argparse
import sys
from dataclasses import replace
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
if str(SKILL_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILL_ROOT))

from scripts.lib.config import ConfigError, LoadAppConfig
from scripts.lib.copy_sample_service import CopySampleValidationError, RunCopySampleReport
from scripts.lib.logger import SetupLogger

LOGGER = SetupLogger("store_voice_qc.08_copy_sample")


def BuildArgumentParser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Copy rendered report to examples/sample_report.md with desensitization",
    )
    parser.add_argument(
        "report_md",
        type=Path,
        nargs="?",
        default=None,
        help="Source report markdown (default: output/report.md)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Override output directory when resolving default report.md",
    )
    parser.add_argument(
        "--sample-path",
        type=Path,
        default=None,
        help="Override examples/sample_report.md destination",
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
    sample_path = args.sample_path.resolve() if args.sample_path else None

    try:
        RunCopySampleReport(
            config=config,
            report_markdown_path=report_md,
            sample_output_path=sample_path,
        )
    except CopySampleValidationError as exc:
        LOGGER.error("%s", exc)
        return 1
    except OSError as exc:
        LOGGER.error("File system error: %s", exc)
        return 1

    LOGGER.info("Sample report copy completed successfully")
    return 0


if __name__ == "__main__":
    sys.exit(Main())
