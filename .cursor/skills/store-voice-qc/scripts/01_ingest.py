#!/usr/bin/env python3
"""Step 01: validate MP3 recordings and write workspace/meta/*.json."""

from __future__ import annotations

import argparse
import sys
from dataclasses import replace
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
if str(SKILL_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILL_ROOT))

from scripts.lib.config import ConfigError, LoadAppConfig
from scripts.lib.ingest_service import IngestValidationError, RunIngest
from scripts.lib.logger import SetupLogger
from scripts.lib.audio_utils import AudioToolError

LOGGER = SetupLogger("store_voice_qc.01_ingest")


def BuildArgumentParser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Validate required MP3 recordings and emit workspace/meta/*.json",
    )
    parser.add_argument(
        "--input-dir",
        required=True,
        type=Path,
        help="Directory containing the two required MP3 files",
    )
    parser.add_argument(
        "--workspace-dir",
        type=Path,
        default=None,
        help="Override workspace directory (default: config/settings.yaml)",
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

    input_dir = args.input_dir.resolve()
    try:
        RunIngest(input_dir=input_dir, config=config)
    except IngestValidationError as exc:
        LOGGER.error("%s", exc)
        return 1
    except AudioToolError as exc:
        LOGGER.error("Audio tool error: %s", exc)
        return 2
    except OSError as exc:
        LOGGER.error("File system error: %s", exc)
        return 1

    LOGGER.info("Ingest completed successfully for %s", input_dir)
    return 0


if __name__ == "__main__":
    sys.exit(Main())
