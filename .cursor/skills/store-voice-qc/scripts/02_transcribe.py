#!/usr/bin/env python3
"""Step 02: chunk recordings, transcribe via ASR, write workspace/chunks/*.json."""

from __future__ import annotations

import argparse
import sys
from dataclasses import replace
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
if str(SKILL_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILL_ROOT))

from scripts.lib.audio_utils import AudioToolError, EnsureFfmpegAvailable
from scripts.lib.config import ConfigError, LoadAppConfig
from scripts.lib.logger import SetupLogger
from scripts.lib.transcribe_service import (
    RunTranscribe,
    TranscribeOptions,
    TranscribeValidationError,
    ValidateAsrEnvironment,
)

LOGGER = SetupLogger("store_voice_qc.02_transcribe")


def BuildArgumentParser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Chunk MP3 recordings and transcribe them with ASR",
    )
    parser.add_argument(
        "--input-dir",
        required=True,
        type=Path,
        help="Directory containing the required MP3 files",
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
        help="Skip chunks whose JSON already has status=done",
    )
    parser.add_argument(
        "--mock",
        action="store_true",
        help="Use mock ASR client (no API billing)",
    )
    parser.add_argument(
        "--max-chunks",
        type=int,
        default=None,
        help="Limit number of chunks per run (useful for smoke tests)",
    )
    return parser


def Main(argv: list[str] | None = None) -> int:
    parser = BuildArgumentParser()
    args = parser.parse_args(argv)

    try:
        config = LoadAppConfig()
        ValidateAsrEnvironment(config, use_mock=args.mock)
        EnsureFfmpegAvailable()
    except (ConfigError, AudioToolError) as exc:
        LOGGER.error("Environment error: %s", exc)
        return 2

    if args.workspace_dir is not None:
        config = replace(
            config,
            pipeline=replace(config.pipeline, workspace_dir=args.workspace_dir.resolve()),
        )

    options = TranscribeOptions(
        resume=args.resume,
        use_mock=args.mock,
        max_chunks=args.max_chunks,
    )

    try:
        summary = RunTranscribe(
            input_dir=args.input_dir.resolve(),
            config=config,
            options=options,
        )
    except TranscribeValidationError as exc:
        LOGGER.error("%s", exc)
        return 1

    LOGGER.info(
        "Transcribe finished: total=%s transcribed=%s skipped=%s failed=%s",
        summary.total_chunks,
        summary.transcribed,
        summary.skipped,
        summary.failed,
    )
    if summary.failed > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(Main())
