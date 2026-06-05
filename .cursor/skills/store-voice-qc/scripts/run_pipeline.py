#!/usr/bin/env python3
"""Orchestrate pipeline steps 01～06 with resume and from-step support."""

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
from scripts.lib.pipeline_service import (
    MapPipelineException,
    PipelineError,
    PipelineOptions,
    RunPipelineSteps,
)

LOGGER = SetupLogger("store_voice_qc.run_pipeline")


def BuildArgumentParser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run store-voice-qc pipeline steps 01 (ingest) through 06 (validate)",
    )
    parser.add_argument(
        "--input-dir",
        required=True,
        type=Path,
        help="Directory containing the required MP3 recordings",
    )
    parser.add_argument(
        "--workspace-dir",
        type=Path,
        default=None,
        help="Override workspace directory (default: config/settings.yaml)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Override output directory for report.md / validate_result.json",
    )
    parser.add_argument(
        "--from-step",
        default="01",
        help="Start from a pipeline step: 01, 02, 03, 04, 05, or 06",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Skip transcript chunks that already have status=done",
    )
    parser.add_argument(
        "--mock",
        action="store_true",
        help="Use mock ASR (step 02) and mock LLM (step 04); no API billing",
    )
    parser.add_argument(
        "--max-chunks",
        type=int,
        default=None,
        help="Limit chunks per recording during steps 02 and 04",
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

    if args.workspace_dir is not None:
        config = replace(
            config,
            pipeline=replace(config.pipeline, workspace_dir=args.workspace_dir.resolve()),
        )
    if args.output_dir is not None:
        config = replace(
            config,
            pipeline=replace(config.pipeline, output_dir=args.output_dir.resolve()),
        )

    options = PipelineOptions(
        from_step=args.from_step,
        resume=args.resume,
        use_mock=args.mock,
        max_chunks=args.max_chunks,
    )

    try:
        result = RunPipelineSteps(
            input_dir=args.input_dir.resolve(),
            config=config,
            options=options,
        )
    except Exception as exc:
        exit_code = MapPipelineException(exc)
        LOGGER.error("%s", exc)
        return exit_code

    LOGGER.info(
        "Pipeline finished with exit=%s; completed steps=%s",
        result.exit_code,
        ",".join(result.completed_steps),
    )
    return result.exit_code


if __name__ == "__main__":
    try:
        sys.exit(Main())
    except PipelineError as exc:
        LOGGER.error("%s", exc)
        sys.exit(1)
