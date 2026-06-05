#!/usr/bin/env python3
"""Step 03: merge chunk transcripts into workspace/transcripts/merged.jsonl."""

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
from scripts.lib.merge_service import MergeValidationError, RunMerge

LOGGER = SetupLogger("store_voice_qc.03_merge")


def BuildArgumentParser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Merge transcript chunk JSON files into merged.jsonl",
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

    try:
        stats = RunMerge(config)
    except MergeValidationError as exc:
        LOGGER.error("%s", exc)
        return 1

    LOGGER.info(
        "Merge completed: chunks=%s segments=%s dedup_removed=%s",
        stats.chunks_loaded,
        stats.segments_merged,
        stats.dedup_removed,
    )
    return 0


if __name__ == "__main__":
    sys.exit(Main())
