#!/usr/bin/env python3
"""Step 04: Map-Reduce QC analysis -> workspace/analysis/report.json."""

from __future__ import annotations

import argparse
import sys
from dataclasses import replace
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
if str(SKILL_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILL_ROOT))

from scripts.lib.analyze_service import (
    AnalyzeOptions,
    AnalyzeValidationError,
    RunAnalyze,
    ValidateLlmEnvironment,
)
from scripts.lib.config import ConfigError, LoadAppConfig
from scripts.lib.logger import SetupLogger

LOGGER = SetupLogger("store_voice_qc.04_analyze")


def BuildArgumentParser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run Map-Reduce QC analysis on merged transcripts",
    )
    parser.add_argument(
        "--workspace-dir",
        type=Path,
        default=None,
        help="Override workspace directory (default: config/settings.yaml)",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Skip existing partial JSON files",
    )
    parser.add_argument(
        "--mock",
        action="store_true",
        help="Use mock LLM client (no API billing)",
    )
    parser.add_argument(
        "--max-chunks",
        type=int,
        default=None,
        help="Limit number of transcript chunk groups to analyze",
    )
    return parser


def Main(argv: list[str] | None = None) -> int:
    parser = BuildArgumentParser()
    args = parser.parse_args(argv)

    try:
        config = LoadAppConfig()
        ValidateLlmEnvironment(config, use_mock=args.mock)
    except ConfigError as exc:
        LOGGER.error("Environment error: %s", exc)
        return 2

    if args.workspace_dir is not None:
        config = replace(
            config,
            pipeline=replace(config.pipeline, workspace_dir=args.workspace_dir.resolve()),
        )

    options = AnalyzeOptions(
        resume=args.resume,
        use_mock=args.mock,
        max_chunks=args.max_chunks,
    )

    try:
        report = RunAnalyze(config=config, options=options)
    except AnalyzeValidationError as exc:
        LOGGER.error("%s", exc)
        return 1

    LOGGER.info(
        "Analysis completed: customer_issues=%s staff_issues=%s needs=%s",
        len(report.section_2_customer_negative.issues),
        len(report.section_3_staff_negative.issues),
        len(report.section_4_customer_needs.needs),
    )
    return 0


if __name__ == "__main__":
    sys.exit(Main())
